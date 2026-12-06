"""SRV-GOAL FR-GOAL-3, FR-GOAL-5: starting an intake and its step routes, over HTTP with consent off (I1). [api]

@trace FR-GOAL-3 FR-GOAL-5
"""

from __future__ import annotations

from pathlib import Path

import pytest

from .conftest import (
    FakeJobs,
    Pg,
    bounds,
    client,
    execute,
    fixture,
    i1_to_summary,
    need,
    scalar,
    snapshot,
    start_intake,
    step,
    world,
)

pytestmark = pytest.mark.anyio
SCRIPT = fixture("intake.yaml")


async def test_start_by_course_and_by_material(pg: Pg, tmp_path: Path) -> None:
    need("reader.goal.routes")
    async with world(pg, tmp_path) as w, client(w) as c:
        v = await start_intake(c, w)
        assert (v["phase"], v["slot"], v["probe"], v["by"], v["step"]) == ("ask", "Q1", 0, "script", 1)
        assert v["consent_intake"] is False
        row = (await scalar(w.engine, "SELECT row_to_json(g)::text FROM learner_goals g WHERE owner_id = :o",
                            o=w.users["ivan"]))
        assert '"consent_tutor":false' in row and '"consent_compile":false' in row and '"state":"draft"' in row
        assert await scalar(w.engine, "SELECT course_title FROM goal_intakes") == "Course ivan"  # the course's title
        again = await start_intake(c, w)
        assert again["intake_id"] == v["intake_id"]
        m = await start_intake(c, w, material="up-123", language="en")
        assert m["intake_id"] != v["intake_id"]
        assert m["text"] == SCRIPT["slots"][1]["question"]["en"]


async def test_start_shows_the_frame_and_consent_texts(pg: Pg, tmp_path: Path) -> None:
    need("reader.goal.routes")
    async with world(pg, tmp_path) as w, client(w) as c:
        r = await c.post("/api/goal/intakes", json={"material_id": "m", "course_title": "Т", "language": "ru",
                                                     "consent_intake": False})
        assert r.status_code == 201
        body = r.json()
        assert body["frame"] == SCRIPT["slots"][0]["text"]["ru"]
        assert body["consent_texts"] == {k: v["ru"] for k, v in SCRIPT["consent_texts"].items()}


async def test_start_refusals(pg: Pg, tmp_path: Path) -> None:
    need("reader.goal.routes")
    async with world(pg, tmp_path) as w, client(w) as c:
        base = {"course_title": "Т", "language": "ru", "consent_intake": False}
        cases = [
            ({**base}, 400, "goal_invalid"),
            ({**base, "material_id": "m", "course_id": str(w.courses["ivan"])}, 400, "goal_invalid"),
            ({**base, "material_id": "a\x07b"}, 400, "goal_invalid"),
            ({**base, "material_id": "m", "course_title": "x\x01"}, 400, "goal_invalid"),
            ({**base, "material_id": "m", "extra": 1}, 400, "goal_invalid"),
            ({**base, "course_id": str(w.courses["anna"])}, 404, "course_unknown"),
        ]
        for body, status, code in cases:
            r = await c.post("/api/goal/intakes", json=body)
            assert (r.status_code, r.json().get("error")) == (status, code), body
        await execute(w.engine, "UPDATE courses SET deleted_at = now(), position = NULL WHERE id = :c",
                      c=w.courses["ivan"])
        r = await c.post("/api/goal/intakes", json={**base, "course_id": str(w.courses["ivan"])})
        assert (r.status_code, r.json()["error"]) == (404, "course_unknown")


async def test_too_many_material_drafts(pg: Pg, tmp_path: Path) -> None:
    need("reader.goal.routes")
    async with world(pg, tmp_path) as w, client(w) as c:
        for n in range(bounds()["open_material_drafts_max"]):
            await start_intake(c, w, material=f"m-{n}")
        r = await c.post("/api/goal/intakes", json={"material_id": "m-last", "course_title": "Т", "language": "ru",
                                                     "consent_intake": False})
        assert (r.status_code, r.json()["error"]) == (429, "too_many_drafts")
        course = await start_intake(c, w)  # a course start is exempt from the material-draft bound
        assert course["slot"] == "Q1"


async def test_a_start_on_a_material_draft_of_a_tombstoned_course(pg: Pg, tmp_path: Path) -> None:
    need("reader.goal.routes")
    async with world(pg, tmp_path) as w, client(w) as c:
        await start_intake(c, w, material="up-9")
        r = await c.post("/api/goal/attach", json={"material_id": "up-9", "course_id": str(w.courses["ivan"])})
        assert (r.status_code, r.json()["attached"]) == (200, True)
        await execute(w.engine, "UPDATE courses SET deleted_at = now(), position = NULL WHERE id = :c",
                      c=w.courses["ivan"])
        r = await c.post("/api/goal/intakes", json={"material_id": "up-9", "course_title": "Т", "language": "ru",
                                                     "consent_intake": False})
        assert (r.status_code, r.json()["error"]) == (404, "course_unknown")


async def test_a_whole_i1_intake_ends_in_the_template(pg: Pg, tmp_path: Path) -> None:
    need("reader.goal.routes")
    jobs = FakeJobs()
    async with world(pg, tmp_path) as w, client(w, jobs=jobs) as c:
        v = await i1_to_summary(c, w)
        assert v["by"] == "template"
        assert v["statement_draft"].startswith("Цель: Ответ Q1.0.")
        assert v["fields"]["outcome"] == "Ответ Q1.0"
        assert v["fields"]["why"] == "Ответ Q1.1\nОтвет Q1.2"
        assert jobs.enqueued == []  # no model call without consent
        assert await scalar(w.engine, "SELECT count(*) FROM goal_calls") == 0


async def test_answer_validation_and_actions(pg: Pg, tmp_path: Path) -> None:
    need("reader.goal.routes")
    async with world(pg, tmp_path) as w, client(w) as c:
        v = await start_intake(c, w)
        url = f"/api/goal/intakes/{v['intake_id']}/steps"
        for body in (
            {"step": v["step"], "answer": "   "},
            {"step": v["step"], "answer": "я" * 501},
            {"step": v["step"], "answer": "a\x00b"},
            {"step": v["step"], "answer": "a\x1bb"},
            {"step": v["step"], "answer": "a", "skip": True},
            {"step": v["step"], "answer": "a", "self_level": "new"},  # Q1 has no chip
            {"step": v["step"]},
        ):
            r = await c.post(url, json=body)
            assert (r.status_code, r.json()["error"]) == (400, "goal_invalid"), body
        surrogate = ('{"step": ' + str(v["step"]) + ', "answer": "a\\ud800b"}').encode()  # a lone surrogate
        r = await c.post(url, content=surrogate, headers={"Content-Type": "application/json"})
        assert (r.status_code, r.json()["error"]) == (400, "goal_invalid")
        r = await c.post(url, json={"step": v["step"], "skip": True})
        assert (r.status_code, r.json()["error"]) == (409, "not_skippable")
        ok = await step(c, v, answer="  Хочу понимать подписи\tсам.  ")
        assert ok["probe"] == 1
        assert await scalar(w.engine, "SELECT answer FROM goal_turns WHERE answer IS NOT NULL") == (
            "Хочу понимать подписи\tсам."
        )


async def test_retried_and_stale_steps(pg: Pg, tmp_path: Path) -> None:
    need("reader.goal.routes")
    async with world(pg, tmp_path) as w, client(w) as c:
        v = await start_intake(c, w)
        url = f"/api/goal/intakes/{v['intake_id']}/steps"
        body = {"step": v["step"], "answer": "Ответ"}
        first = await c.post(url, json=body)
        assert first.status_code == 200
        retry = await c.post(url, json=body)
        assert retry.status_code == 200 and retry.json() == first.json()
        assert await scalar(w.engine, "SELECT count(*) FROM goal_turns WHERE answer IS NOT NULL") == 1
        other = await c.post(url, json={"step": v["step"], "answer": "Другой"})
        assert (other.status_code, other.json()["error"]) == (409, "step_stale")


async def test_chips_and_picks(pg: Pg, tmp_path: Path) -> None:
    need("reader.goal.routes")
    async with world(pg, tmp_path) as w, client(w) as c:
        v = await start_intake(c, w)
        v = await step(c, v, answer="a")
        v = await step(c, v, skip=True)  # Q1's probe
        r = await c.post(f"/api/goal/intakes/{v['intake_id']}/steps",
                         json={"step": v["step"], "answer": "b", "goal_kind": "hobby"})
        assert (r.status_code, r.json()["error"]) == (400, "goal_invalid")
        v = await step(c, v, answer="b", goal_kind="apply_at_work")
        assert await scalar(w.engine, "SELECT goal_kind FROM learner_goals") == "apply_at_work"
        v = await step(c, v, skip=True)  # Q2 probe
        v = await step(c, v, answer="c")
        v = await step(c, v, skip=True)  # Q3 probe
        v = await step(c, v, skip=True, self_level="some")  # Q4 skipped with its chip
        assert await scalar(w.engine, "SELECT self_level FROM learner_goals") == "some"
        r = await c.post(f"/api/goal/intakes/{v['intake_id']}/steps", json={"step": v["step"], "skip": True})
        assert (r.status_code, r.json()["error"]) == (400, "goal_invalid")  # in the form phase only `form`
        v = await step(c, v, form=True)
        assert v["slot"] == "Q6" and [x["ordinal"] for x in v["lessons"]] == [1, 2, 3, 4]
        ivan, anna = w.lessons["ivan"], w.lessons["anna"]
        url = f"/api/goal/intakes/{v['intake_id']}/steps"
        for picks, code in (
            ({"focus_lessons": [str(anna[0])], "skip_lessons": []}, "lesson_unknown"),
            ({"focus_lessons": [str(ivan[0])], "skip_lessons": [str(ivan[0])]}, "lesson_unknown"),
            ({"focus_lessons": [str(ivan[0]), str(ivan[0])], "skip_lessons": []}, "goal_invalid"),
            ({"focus_lessons": [str(x) for x in ivan] + [str(anna[1]), str(anna[2])], "skip_lessons": []}, "goal_invalid"),
        ):
            r = await c.post(url, json={"step": v["step"], **picks})
            assert (r.status_code, r.json()["error"]) == (400, code), picks
        await execute(w.engine, "UPDATE lessons SET deleted_at = now() WHERE id = :l", l=ivan[2])
        r = await c.post(url, json={"step": v["step"], "focus_lessons": [str(ivan[2])], "skip_lessons": []})
        assert (r.status_code, r.json()["error"]) == (400, "lesson_unknown")
        v = await step(c, v, focus_lessons=[str(ivan[0]), str(ivan[1])], skip_lessons=[str(ivan[3])])
        assert v["slot"] == "Q7"


async def test_redo_supersedes_turns_and_keeps_or_replaces_picks(pg: Pg, tmp_path: Path) -> None:
    need("reader.goal.routes")
    async with world(pg, tmp_path) as w, client(w) as c:
        v = await i1_to_summary(c, w)
        r = await c.post(f"/api/goal/intakes/{v['intake_id']}/redo", json={"slot": "Q2"})
        v = r.json()
        assert (v["phase"], v["slot"], v["probe"]) == ("ask", "Q2", 0)
        assert await scalar(w.engine, "SELECT count(*) FROM goal_turns WHERE slot = 'Q2' AND superseded") == 2
        v = await step(c, v, answer="Новый ответ Q2")
        v = await step(c, v, skip=True)
        assert v["phase"] == "summary"
        assert v["fields"]["use_contexts"] == [{"where": "", "how": "Новый ответ Q2"}]
        assert "Новый ответ Q2" in v["statement_draft"] and "Ответ Q2.0" not in v["statement_draft"]
        v = (await c.post(f"/api/goal/intakes/{v['intake_id']}/redo", json={"slot": "Q6"})).json()
        v = await step(c, v, skip=True)  # a skipped redo keeps the picks
        assert await scalar(w.engine, "SELECT focus_lessons::text FROM learner_goals") == f"{{{w.lessons['ivan'][0]}}}"
        v = (await c.post(f"/api/goal/intakes/{v['intake_id']}/redo", json={"slot": "Q6"})).json()
        v = await step(c, v, focus_lessons=[str(w.lessons["ivan"][2])], skip_lessons=[])
        assert await scalar(w.engine, "SELECT focus_lessons::text FROM learner_goals") == f"{{{w.lessons['ivan'][2]}}}"
        r = await c.post(f"/api/goal/intakes/{v['intake_id']}/redo", json={"slot": "Q1"})
        assert (r.status_code, r.json()["error"]) == (409, "redo_limit")


async def test_a_tombstoned_course_hides_its_intake(pg: Pg, tmp_path: Path) -> None:
    need("reader.goal.routes")
    async with world(pg, tmp_path) as w, client(w) as c:
        v = await start_intake(c, w)
        await execute(w.engine, "UPDATE courses SET deleted_at = now(), position = NULL WHERE id = :c",
                      c=w.courses["ivan"])
        for method, path, body in (
            ("GET", f"/api/goal/intakes/{v['intake_id']}", None),
            ("POST", f"/api/goal/intakes/{v['intake_id']}/steps", {"step": v["step"], "answer": "a"}),
            ("POST", f"/api/goal/intakes/{v['intake_id']}/done", {}),
        ):
            r = await c.request(method, path, json=body)
            assert (r.status_code, r.json()["error"]) == (404, "course_unknown"), path
        r = await c.delete(f"/api/goal/intakes/{v['intake_id']}")
        assert r.status_code == 204


async def test_another_learners_intake_and_discard(pg: Pg, tmp_path: Path) -> None:
    need("reader.goal.routes")
    async with world(pg, tmp_path) as w:
        async with client(w) as c:
            v = await start_intake(c, w)
            v = await step(c, v, answer="a")
        async with client(w, "anna") as other:
            for method, path in (
                ("GET", f"/api/goal/intakes/{v['intake_id']}"),
                ("POST", f"/api/goal/intakes/{v['intake_id']}/done"),
                ("DELETE", f"/api/goal/intakes/{v['intake_id']}"),
            ):
                r = await other.request(method, path, json={} if method == "POST" else None)
                assert (r.status_code, r.json()["error"]) == (404, "intake_unknown"), path
        async with client(w) as c:
            r = await c.delete(f"/api/goal/intakes/{v['intake_id']}")
            assert r.status_code == 204
        empty = await snapshot(w.engine)
        assert all(not v for v in empty.values())
