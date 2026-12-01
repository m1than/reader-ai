"""Spike mcp-judge driver (ADR-0039 B10 follow-up; docs/progress.yaml V.spike.mcp-judge). Runs INSIDE the stack's
`worker` container. run.sh sends spikes/judge-gate/driver.py (with JG_AS_LIBRARY=1, so its main does not run) and
then this file as ONE program: `python -c "<judge-gate driver>\n<this file>"`. Everything not defined here (Run,
TimedWaiter, DirectJudge, Degrade, one_find, phase, grade, variant, emit, log, BUDGETS, find_mod, card_shape, judges,
policy_mod, ...) is judge-gate's. Two of its globals are rebound for this program only: `render_cards` (the grader
also sees a card's context prefix) and `GRADE_MAX_OUTPUT` (1,024 unless the knob turns thinking off). judge-gate's
own runs are unchanged. No `from __future__` here: judge-gate's line at the top covers the whole program.

The MCP question only: every find is on the internal owner channel (ADR-0039 decision 23; card_context true, as on
mcp, so context prefixes count in the budget) at the budget of its arm. Arms, in run order (RESULT.md):
  V0        never_judge at 2,000 (baseline); the run refuses unless at least half its L1 cards carry a context
  CALk10    5 direct calls, today's setting, on V1k10's first 5 inputs (lane overhead; thinking reference)
  V-1       the thinking knob probe, at most 5 direct calls on the same inputs (KNOBS, in order, first pass wins)
  V2b4000   never_judge at 4,000
  X2000, X4000  what a judged query returns when its judge misses the timeout (expanded, unjudged; no call)
  V1k10, V1k20  judge BEFORE the selection on the deployed lane, today's thinking_off: the top K of the
            preselection, each card a snippet so the input fits judge.input_cap_tokens 3,000
  V1offk10, V1offk20  V1 with the knob that passed, as direct provider calls (the lane's environment is shipped code)
  V3k<K>b4000  the better V1 arm's outputs replayed at 4,000 (memo, no call)
MODE=e (RESULT.md "Arm E"): V0, then E0 (never_judge at 2,000, cards without context), and with ARMS e3 / e4
V1offk10, E3k10 (its judge sees no context either) and E4k10b4000 (E3 replayed at 4,000); the knob is on for judge and
grader, with no probe and no calibration.
Grades: every distinct card set once (calibration and probe excluded), with the knob when it passed; failed grades
are retried once, at most RETRY_MAX in all. Spend and its cap as judge-gate. "JG " lines: ids, enums, counts,
seconds, USD; no question or model text.
"""

import dataclasses
import statistics

from reader.agent.provider import sdk_cli

FRAME_CHARS_PER_CARD = 8  # "\n\n[nn] " around each card in judges.render_find_input, plus the context's "\n"
CAL_N = 5
RETRY_MAX = 60  # failed grades retried once each, at most this many (estimate.py counts them)
PREFIX_SHARE_MIN = 0.5  # V0's L1 cards with a context; below it the overlay is not active and the run stops
# V-1: (name, extra CLI environment, calls, rule). `capability` tells the CLI that claude-haiku-5-5 accepts a disabled
# thinking request (its override CLAUDE_CODE_MODEL_CAPABILITIES; with MAX_THINKING_TOKENS=0 the CLI then sends
# thinking {type: disabled}); `effort_low` keeps thinking but lowers it.
KNOBS: tuple[tuple[str, dict[str, str], int, str], ...] = (
    ("capability", {"CLAUDE_CODE_MODEL_CAPABILITIES": "claude-haiku-5-5*=-rejects_disabled_thinking"}, 3, "off"),
    ("effort_low", {"CLAUDE_CODE_EFFORT_LEVEL": "low"}, 2, "reduced"),
)
GRADE_MAX_OUTPUT = 1024  # judge-gate's grade() reads this global; 300 again when the knob turns thinking off
# Arm E follow-up (MODE=e; RESULT.md "Arm E"): V0, E0 (cards without context), and with ARMS e3 / e4 V1offk10, E3, E4
MODE = os.environ.get("MODE", "levers")
E_RETRY_MAX = 20


def no_context(policy: Any) -> Any:
    """An in-memory copy whose owner channel serves no context on its cards (FR-SEARCH-35 card_context false), as
    spikes/prefix-find's arm E; the shipped policy.json is never changed."""
    data = json.loads(json.dumps(policy.data))
    data["channels"]["owner"] = {**data["channels"]["owner"], "card_context": False}
    return replace(policy, data=data)

SNIP: contextvars.ContextVar[tuple[int, int] | None] = contextvars.ContextVar("snip", default=None)  # (K, chars)
QID: contextvars.ContextVar[str | None] = contextvars.ContextVar("qid", default=None)
TOPK: dict[str, int] = {}
ARM_CTX: dict[str, bool] = {}  # arm id -> its cards carry context (card_context)


def render_cards(cards: list[dict[str, Any]]) -> str:
    """The grader's view of a response: title, the context prefix when the card carries one, text."""
    def one(n: int, c: dict[str, Any]) -> str:
        context = f"{c['context']}\n" if c.get("context") else ""
        return f"[{n}] {c.get('title') or ''}\n{context}{c.get('text') or ''}"
    return "\n\n".join(one(n, c) for n, c in enumerate(cards, 1))


def arm(arm_id: str, budget: int, k: int | None = None, path: str | None = None, **extra: Any) -> dict[str, Any]:
    BUDGETS[arm_id] = budget
    if k:
        TOPK[arm_id] = k
    spec = {"id": arm_id, "budget": budget, "k": k, "path": path, "card_context": True, **extra}
    ARM_CTX[arm_id] = bool(spec["card_context"])
    emit({"kind": "arm", **spec})
    return spec


def grade_key(arm_id: str, qid: str, row: dict[str, Any]) -> tuple[str, tuple[str, ...], bool]:
    """A graded set is the question, the card ids AND whether the arm serves context: the same ids rendered with and
    without context are different sets for the grader."""
    return (qid, tuple(row["cards"]), ARM_CTX.get(arm_id, True))


def snippet_chars(query: str, k: int, cap_tokens: int) -> int:
    """Characters per card so that query + K snippets render within the cap (estimate = ceil(chars / 2))."""
    frame = len(judges.render_find_input(query, []))
    return max(0, (cap_tokens * 2 - frame) // k - FRAME_CHARS_PER_CARD)


_judged_text = card_shape.judged_text


def _snippet_judged_text(card: Any, body: str) -> str:
    """judge-before-selection only: the context head (at most half the snippet), then the L1 text's head."""
    snip = SNIP.get()
    if snip is None:
        return _judged_text(card, body)
    room = snip[1]
    if card.context is None:
        return card_shape.cut_chars(body, room)
    head = card_shape.cut_chars(card.context, room // 2)
    return head + "\n" + card_shape.cut_chars(body, max(0, room - len(head) - 1))


def _topk_slice(query: str, inputs: Any, limit: float) -> list[str]:
    """The top K of the preselection (score order), still the longest prefix within the cap (shipped rule)."""
    snip = SNIP.get()
    if snip is None:
        return _original_slice(query, inputs, limit)
    return _original_slice(query, list(inputs)[: snip[0]], limit)


card_shape.judged_text = _snippet_judged_text
find_mod.judge_slice = _topk_slice
_jg_one_find = one_find


async def one_find(run: Any, policy: Any, judge: Any, channel: str, q: dict[str, Any]) -> dict[str, Any]:
    k = TOPK.get(channel)
    cap = policy.data["judge"]["input_cap_tokens"]
    token = SNIP.set((k, snippet_chars(q["question"], k, cap)) if k else None)
    qid_token = QID.set(q["id"])
    try:
        return await _jg_one_find(run, policy, judge, channel, q)
    finally:
        QID.reset(qid_token)
        SNIP.reset(token)


class Memo:
    """One judge per question over a shared store: a known input replays its outcome and its measured latency
    (t_judge_s) at no call; t_wait_s is what this find actually waited. `qid` ties `last` to its question."""

    def __init__(self, store: dict[Any, Any], make: Any, path: str) -> None:
        self.store, self.make, self.path = store, make, path
        self.last: dict[str, Any] = {}
        self.qid: str | None = None

    async def __call__(self, call: Any) -> Any:
        self.qid = QID.get()
        key = (call.query, tuple(call.cards))
        started = time.monotonic()
        if key in self.store:
            outcome, last = self.store[key]
            self.last = {**last, "replayed": True, "t_wait_s": round(time.monotonic() - started, 4)}
            return outcome
        inner = self.make()
        outcome = await inner(call)
        last = {**getattr(inner, "last", {}), "path": self.path}  # Degrade has no `last`
        last.setdefault("t_judge_s", last.get("wall_s"))
        last["t_wait_s"] = round(time.monotonic() - started, 4)
        self.store[key] = (outcome, last)
        self.last = {**last, "replayed": False}
        return outcome


def knob_cli(extra_env: dict[str, str]) -> Any:
    """The shipped CLI adapter with extra environment for this process's direct calls (AgentProvider's cli seam)."""
    async def run_cli(request: Any) -> Any:
        async for message in sdk_cli(dataclasses.replace(request, env={**request.env, **extra_env})):
            yield message
    return run_cli


def thinking_of(row: dict[str, Any]) -> int | None:
    """Thinking tokens as the SDK reported them; None when it reported none (never read as 0)."""
    return (row.get("usage") or {}).get("thinking")


def knob_verdict(probe: dict[str, dict[str, Any]], calls: int, rule: str,
                 cal: dict[str, dict[str, Any]], cap_output: int) -> str | None:
    """None: failed. 'off': every call ok, output within the cap, thinking reported and 0. 'reduced': every call
    ok and within the cap, and mean thinking below CALk10's (both reported). 'unverified': ok and within the cap,
    but the drop is not measured."""
    if len(probe) != calls:
        return None
    for row in probe.values():
        if row.get("code") != "ok" or (row.get("usage") or {}).get("output", cap_output + 1) > cap_output:
            return None
    think = [thinking_of(r) for r in probe.values()]
    if rule == "off":
        return "off" if all(t == 0 for t in think) else None
    base = [thinking_of(r) for r in cal.values() if r.get("code") == "ok"]
    if think and base and None not in think and None not in base and statistics.mean(think) < statistics.mean(base):
        return "reduced"
    return "unverified"


async def mcp_main() -> int:
    global GRADE_MAX_OUTPUT, RETRY_MAX
    cap = Decimal(os.environ["CAP_USD"])
    concurrency = int(os.environ.get("CONCURRENCY", "4"))
    assert 1 <= concurrency <= 8 and Decimal(0) < cap <= Decimal("2.50")
    data = YAML(typ="safe").load(io.StringIO(sys.stdin.read()))
    questions = [{"id": q["id"], "type": q["type"], "question": q["question"],
                  "expected_facts": q.get("expected_facts") or []} for q in data["questions"]]
    config = _config()
    owner = next(u for u in config.users if u.role == "owner")
    if config.tasks.get(judges.FIND) is None:
        log("refused: reader.yaml has no tasks.judge.find slot")
        return 3
    target = _target(Env.read(os.environ))
    engine = make_engine(target)
    queue = make_app(target)
    await queue.open_async()
    try:
        async with engine.connect() as conn:
            owner_id = (await conn.execute(text("SELECT id FROM users WHERE handle = :h"),
                                           {"h": owner.handle})).scalar_one()
        run = Run(engine, owner_id, owner.handle, data["source_sha256"], cap,
                  await spent(engine, owner_id=owner_id, line="mcp"), uuid.uuid4(),
                  AgentProvider(engine, config, HttpProxyClient()))
        grader = run  # replaced by the knob's run when a knob passes
        jobs = Jobs(engine, queue, load_kinds(), (target.password.reveal(),))
        base = policy_mod.load()
        score_p = variant(base, "never_judge", JUDGED_TIMEOUT_S)
        before_p = variant(base, "always_judge", JUDGED_TIMEOUT_S, preselect_factor=1e6)  # judge-gate's reference
        emit({"kind": "start", "spike": "mcp-judge", "cap_usd": str(cap), "questions": len(questions),
              "concurrency": concurrency, "input_cap_tokens": base.data["judge"]["input_cap_tokens"],
              "policy_version_shipped": policy_mod.policy_version(base),
              "judge_model": config.tasks[judges.FIND].model, "run_id": str(run.run_id)})
        rows: dict[str, dict[str, dict[str, Any]]] = {}
        by_id = {q["id"]: q for q in questions}
        gate = asyncio.Semaphore(concurrency)
        verdicts: dict[tuple[str, tuple[str, ...], bool], bool] = {}
        tried: set[tuple[str, tuple[str, ...], bool]] = set()
        failed: dict[tuple[str, tuple[str, ...], bool], tuple[str, dict[str, Any]]] = {}
        retries = 0

        async def grade_one(name: str, qid: str, row: dict[str, Any], attempt: int) -> None:
            key = grade_key(name, qid, row)
            async with gate:
                if run.stop or await run.spend() >= run.cap:
                    run.stop = True
                    return
                verdict = await grade(grader, by_id[qid], row["_cards"])
            emit({"kind": "grade", "phase": "grade", "channel": name, "qid": qid, "type": by_id[qid]["type"],
                  "cards": list(key[1]), "ctx": key[2], "attempt": attempt, **verdict})
            if verdict.get("code") == "ok":
                verdicts[key] = bool(verdict.get("sufficient"))
                failed.pop(key, None)
            else:
                failed[key] = (name, row)

        async def grade_all() -> None:
            nonlocal retries
            todo = []
            for name, found in rows.items():
                if name.startswith(("CAL", "P")):
                    continue
                for qid, row in found.items():
                    key = grade_key(name, qid, row)
                    if key not in tried:
                        tried.add(key)
                        todo.append(grade_one(name, qid, row, 1))
            await asyncio.gather(*todo)
            again = list(failed.items())[: max(0, RETRY_MAX - retries)]
            retries += len(again)
            await asyncio.gather(*(grade_one(name, key[0], row, 2) for key, (name, row) in again))

        async def unjudged(arm_id: str, budget: int, policy: Any = None, **extra: Any) -> None:
            arm(arm_id, budget, **extra)
            rows[arm_id] = await phase(run, "score", arm_id, questions, policy or score_p, lambda: None, concurrency)

        async def expand(budget: int) -> None:
            x = arm("X" + str(budget), budget)["id"]
            rows[x] = await phase(run, "expand", x, questions, before_p, Degrade, concurrency)

        async def judged(arm_id: str, budget: int, k: int, path: str, store: dict[Any, Any], make: Any,
                         qs: list[dict[str, Any]], policy: Any = None, **extra: Any) -> None:
            arm(arm_id, budget, k, path, **extra)
            memos: list[Memo] = []

            def judge_for() -> Memo:
                memos.append(Memo(store, make, path))
                return memos[-1]

            name = "judged" if path == "lane" else "direct"  # phase() lets late lane calls settle after "judged"
            rows[arm_id] = await phase(run, name, arm_id, qs, policy or before_p, judge_for, concurrency)
            for memo in memos:  # phase() keeps only find's row; the judge's own fields join it here
                qid = memo.qid
                if qid is not None and qid in rows[arm_id]:
                    rows[arm_id][qid].update(memo.last)

        async def make_waiters(n: int) -> Any:
            waiters = [TimedWaiter(Waiter(engine=engine, enqueue=jobs.enqueue, policy=before_p,
                                          daily_budget_usd=await run.daily())) for _ in range(n)]
            return waiters.pop

        def k_of_better(prefix: str) -> int:
            def share(k: int) -> float:
                found = rows.get(f"{prefix}k{k}", {})
                keys = [grade_key(f"{prefix}k{k}", qid, r) for qid, r in found.items()]
                graded = [verdicts[key] for key in keys if key in verdicts]
                return sum(graded) / len(graded) if graded else 0.0
            return 20 if share(20) > share(10) else 10

        await unjudged("V0", 2000)
        l1 = [c for r in rows["V0"].values() for c in r["_cards"] if c.get("layer") == "L1"]
        prefix_share = sum(bool(c.get("context")) for c in l1) / len(l1) if l1 else 0.0
        emit({"kind": "prefixes", "l1_cards": len(l1), "with_context_share": round(prefix_share, 4)})
        if prefix_share < PREFIX_SHARE_MIN:
            log(f"refused: {prefix_share:.0%} of V0's L1 cards carry a context; the prefixes overlay is not active")
            emit({"kind": "end", "spent_usd": str(await run.spend()), "stopped_at_cap": False,
                  "refused": "prefixes_inactive"})
            return 3
        if MODE == "e":  # arm E follow-up (RESULT.md "Arm E"): the knob is proven, no probe and no calibration
            arms = set(os.environ.get("ARMS", "e0").split(","))
            assert arms <= {"e0", "e3", "e4"} and "e0" in arms and ("e4" not in arms or "e3" in arms)
            RETRY_MAX = E_RETRY_MAX
            name, env, _calls, _rule = KNOBS[0]
            knob_run = dataclasses.replace(run, provider=AgentProvider(engine, config, HttpProxyClient(),
                                                                       cli=knob_cli(env)))
            grader, GRADE_MAX_OUTPUT = knob_run, 300
            emit({"kind": "grader", "knob": name, "max_output": GRADE_MAX_OUTPUT, "arms": sorted(arms)})
            off_score, off_before = no_context(score_p), no_context(before_p)
            async def context_ok(arm_id: str) -> bool:
                """Each arm's cards are what it claims: with context (>= PREFIX_SHARE_MIN of L1 cards) or none."""
                l1_cards = [c for r in rows[arm_id].values() for c in r["_cards"] if c.get("layer") == "L1"]
                share = sum(bool(c.get("context")) for c in l1_cards) / len(l1_cards) if l1_cards else 0.0
                want = ARM_CTX[arm_id]
                ok = share >= PREFIX_SHARE_MIN if want else share == 0.0
                emit({"kind": "e_check", "arm": arm_id, "card_context": want, "l1_cards": len(l1_cards),
                      "with_context_share": round(share, 4), "ok": ok})
                if not ok:
                    log(f"refused: {arm_id}'s cards do not match card_context {want} ({share:.0%} with context)")
                    emit({"kind": "end", "spent_usd": str(await run.spend()), "stopped_at_cap": run.stop,
                          "refused": f"context_{arm_id}"})
                return ok

            await unjudged("E0", 2000, off_score, card_context=False)
            if not await context_ok("E0"):
                return 3
            if "e3" in arms:
                with_store: dict[Any, Any] = {}
                without_store: dict[Any, Any] = {}
                await judged("V1offk10", 2000, 10, "direct", with_store, lambda: DirectJudge(knob_run), questions,
                             knob=name, knob_rule="off")
                await judged("E3k10", 2000, 10, "direct", without_store, lambda: DirectJudge(knob_run), questions,
                             off_before, knob=name, knob_rule="off", card_context=False)
                if "e4" in arms:  # E3's judge inputs again (no context, same top 10): memo replays, no call
                    await judged("E4k10b4000", 4000, 10, "direct", without_store, lambda: Degrade(), questions,
                                 off_before, card_context=False, judge_of="E3k10")
                for arm_id in ("V1offk10", "E3k10", *(("E4k10b4000",) if "e4" in arms else ())):
                    if not await context_ok(arm_id):
                        return 3
            await grade_all()
            emit({"kind": "end", "spent_usd": str(await run.spend()), "stopped_at_cap": run.stop, "knob": name,
                  "knob_verdict": "off", "grade_retries": retries, "grades_failed": len(failed)})
            return 0
        await judged("CALk10", 2000, 10, "direct", {}, lambda: DirectJudge(run), questions[:CAL_N])
        knob = None
        for name, env, calls, rule in KNOBS:
            run_knob = dataclasses.replace(run, provider=AgentProvider(engine, config, HttpProxyClient(),
                                                                       cli=knob_cli(env)))
            probe = f"P{name}"
            await judged(probe, 2000, 10, "direct", {}, lambda r=run_knob: DirectJudge(r), questions[:calls])
            verdict = knob_verdict(rows[probe], calls, rule, rows["CALk10"], 512)
            emit({"kind": "knob", "knob": name, "rule": rule, "verdict": verdict, "calls": len(rows[probe])})
            if verdict is not None:
                knob = (name, run_knob, verdict)
                break
        if knob is not None and knob[2] in ("off", "reduced"):
            grader = knob[1]
            GRADE_MAX_OUTPUT = 300 if knob[2] == "off" else 1024  # judge-gate's 300 when nothing thinks
        emit({"kind": "grader", "knob": knob[0] if grader is not run else None, "max_output": GRADE_MAX_OUTPUT})
        await unjudged("V2b4000", 4000)
        await expand(2000)
        await expand(4000)
        stores: dict[str, dict[Any, Any]] = {"lane10": {}, "lane20": {}, "off10": {}, "off20": {}}
        for k in (10, 20):
            await judged(f"V1k{k}", 2000, k, "lane", stores[f"lane{k}"], await make_waiters(len(questions)),
                         questions)
        if knob is not None:
            for k in (10, 20):
                await judged(f"V1offk{k}", 2000, k, "direct", stores[f"off{k}"],
                             lambda r=knob[1]: DirectJudge(r), questions, knob=knob[0], knob_rule=knob[2])
        await grade_all()
        prefix = "V1off" if knob is not None else "V1"
        k = k_of_better(prefix)
        store = stores[("off" if knob is not None else "lane") + str(k)]
        await judged(f"V3k{k}b4000", 4000, k, "direct" if knob is not None else "lane", store,
                     lambda: Degrade(), questions, judge_of=f"{prefix}k{k}")  # a miss in the memo degrades
        await grade_all()
        emit({"kind": "end", "spent_usd": str(await run.spend()), "stopped_at_cap": run.stop,
              "knob": knob[0] if knob else None, "knob_verdict": knob[2] if knob else None,
              "grade_retries": retries, "grades_failed": len(failed)})
    finally:
        with contextlib.suppress(Exception):
            from reader.search.judge_wait import stop

            await stop(engine)
        await queue.close_async()
        await engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(mcp_main()))
