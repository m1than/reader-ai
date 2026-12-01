"""Spike mcp-judge driver (ADR-0039 B10 follow-up; docs/progress.yaml V.spike.mcp-judge). Runs INSIDE the stack's
`worker` container. run.sh sends spikes/judge-gate/driver.py (with JG_AS_LIBRARY=1, so its main does not run) and
then this file as ONE program: `python -c "<judge-gate driver>\n<this file>"`. Everything not defined here (Run,
TimedWaiter, DirectJudge, Degrade, one_find, phase, grade, variant, emit, log, BUDGETS, find_mod, card_shape, judges,
policy_mod, ...) is judge-gate's, unchanged. No `from __future__` here: judge-gate's line at the top covers the whole
program.

The MCP question only: every find is on the internal owner channel (ADR-0039 decision 23; card_context true, as on
mcp, so context prefixes count in the budget) at the budget of its arm. Arms, in run order (RESULT.md):
  V0        never_judge at 2,000 (baseline, with the active prefixes overlay)
  V2b4000   never_judge at 4,000 (a larger MCP budget, no judge)
  X2000, X4000  what a judged query returns when its judge misses the timeout (expanded, unjudged; no call)
  V1k10, V1k20  judge BEFORE the selection: the top K of the preselection, each card a snippet so the whole input
            fits judge.input_cap_tokens (3,000, the lane's own cap), on the deployed lane through the shipped Waiter,
            with today's thinking_off (MAX_THINKING_TOKENS=0, which the bundled CLI does not turn into a disabled
            thinking request for claude-haiku-5-5)
  CALk10    lane calibration: 5 direct calls, today's setting, on V1k10's first 5 inputs (lane overhead = lane wait
            minus direct wall on the same input)
  V-1       the thinking knob probe, at most 5 direct calls on real V1k10 inputs (KNOBS, in order; the first that
            passes is used; none passing skips the V1off arms)
  V1offk10, V1offk20  V1 with the knob, as direct provider calls (the lane's environment is shipped code)
  V3k<K>b4000  the judge of the better V1 arm (off when the knob passed) at 4,000: its outputs are replayed from
            this process's memo, no call; K is the better arm's (more sufficient at T 8.0; a tie goes to 10)
Every distinct card set per question (calibration and probe excluded) is graded once by judge-gate's Haiku grader.
Spend and its cap as judge-gate. Output: "JG " lines (ids, enums, counts, seconds, USD; no question or model text).
"""

import dataclasses

from reader.agent.provider import sdk_cli

FRAME_CHARS_PER_CARD = 8  # "\n\n[nn] " around each card in judges.render_find_input, plus the context's "\n"
CAL_N = 5
# V-1: (name, extra CLI environment, calls, pass rule). `capability` tells the CLI that claude-haiku-5-5 accepts a
# disabled thinking request (the CLI's capability override CLAUDE_CODE_MODEL_CAPABILITIES; with it and
# MAX_THINKING_TOKENS=0 the CLI sends thinking {type: disabled}); `effort_low` keeps thinking but lowers it.
KNOBS: tuple[tuple[str, dict[str, str], int, str], ...] = (
    ("capability", {"CLAUDE_CODE_MODEL_CAPABILITIES": "claude-haiku-5-5*=-rejects_disabled_thinking"}, 3, "off"),
    ("effort_low", {"CLAUDE_CODE_EFFORT_LEVEL": "low"}, 2, "reduced"),
)

SNIP: contextvars.ContextVar[tuple[int, int] | None] = contextvars.ContextVar("snip", default=None)  # (K, chars)
TOPK: dict[str, int] = {}


def arm(arm_id: str, budget: int, k: int | None = None, path: str | None = None, **extra: Any) -> dict[str, Any]:
    BUDGETS[arm_id] = budget
    if k:
        TOPK[arm_id] = k
    spec = {"id": arm_id, "budget": budget, "k": k, "path": path, **extra}
    emit({"kind": "arm", **spec})
    return spec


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
    try:
        return await _jg_one_find(run, policy, judge, channel, q)
    finally:
        SNIP.reset(token)


class Memo:
    """One judge per question over a shared store: a known input replays its outcome and its measured latency
    (t_judge_s) at no call; t_wait_s is what this find actually waited."""

    def __init__(self, store: dict[Any, Any], make: Any, path: str) -> None:
        self.store, self.make, self.path = store, make, path
        self.last: dict[str, Any] = {}

    async def __call__(self, call: Any) -> Any:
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


def knob_passes(rows: dict[str, dict[str, Any]], rule: str, cap_output: int) -> bool:
    if not rows:
        return False
    for row in rows.values():
        usage = row.get("usage") or {}
        if row.get("code") != "ok" or usage.get("output", cap_output + 1) > cap_output:
            return False
        if rule == "off" and (usage.get("thinking") or 0) != 0:
            return False
    return True


async def mcp_main() -> int:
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
        jobs = Jobs(engine, queue, load_kinds(), (target.password.reveal(),))
        base = policy_mod.load()
        score_p = variant(base, "never_judge", JUDGED_TIMEOUT_S)
        before_p = variant(base, "always_judge", JUDGED_TIMEOUT_S, preselect_factor=1e6)  # judge-gate's reference
        emit({"kind": "start", "spike": "mcp-judge", "cap_usd": str(cap), "questions": len(questions),
              "concurrency": concurrency, "input_cap_tokens": base.data["judge"]["input_cap_tokens"],
              "policy_version_shipped": policy_mod.policy_version(base),
              "judge_model": config.tasks[judges.FIND].model, "run_id": str(run.run_id)})
        rows: dict[str, dict[str, dict[str, Any]]] = {}
        graded: set[tuple[str, tuple[str, ...]]] = set()
        by_id = {q["id"]: q for q in questions}
        gate = asyncio.Semaphore(concurrency)
        verdicts: dict[tuple[str, tuple[str, ...]], bool] = {}

        async def grade_all() -> None:
            async def go(name: str, qid: str, row: dict[str, Any]) -> None:
                key = (qid, tuple(row["cards"]))
                if key in graded:
                    return
                graded.add(key)
                async with gate:
                    if run.stop or await run.spend() >= run.cap:
                        run.stop = True
                        return
                    verdict = await grade(run, by_id[qid], row["_cards"])
                verdicts[key] = bool(verdict.get("sufficient"))
                emit({"kind": "grade", "phase": "grade", "channel": name, "qid": qid, "type": by_id[qid]["type"],
                      "cards": list(key[1]), **verdict})

            await asyncio.gather(*(go(n, qid, r) for n, found in rows.items() if not n.startswith(("CAL", "P"))
                                   for qid, r in found.items()))

        async def unjudged(arm_id: str, budget: int) -> None:
            arm(arm_id, budget)
            rows[arm_id] = await phase(run, "score", arm_id, questions, score_p, lambda: None, concurrency)

        async def expand(budget: int) -> None:
            x = arm("X" + str(budget), budget)["id"]
            rows[x] = await phase(run, "expand", x, questions, before_p, Degrade, concurrency)

        async def judged(arm_id: str, budget: int, k: int, path: str, store: dict[Any, Any], make: Any,
                         qs: list[dict[str, Any]], **extra: Any) -> None:
            arm(arm_id, budget, k, path, **extra)
            name = "judged" if path == "lane" else "direct"  # phase() lets late lane calls settle after "judged"
            rows[arm_id] = await phase(run, name, arm_id, qs, before_p, lambda: Memo(store, make, path), concurrency)

        async def make_waiters(n: int) -> Any:
            waiters = [TimedWaiter(Waiter(engine=engine, enqueue=jobs.enqueue, policy=before_p,
                                          daily_budget_usd=await run.daily())) for _ in range(n)]
            return waiters.pop

        def k_of_better(prefix: str) -> int:
            def score(k: int) -> int:
                found = rows.get(f"{prefix}k{k}", {})
                return sum(verdicts.get((qid, tuple(r["cards"])), False) for qid, r in found.items()
                           if r.get("judge_source") in ("live", "recorded"))
            return 20 if score(20) > score(10) else 10

        await unjudged("V0", 2000)
        await unjudged("V2b4000", 4000)
        await expand(2000)
        await expand(4000)
        stores: dict[str, dict[Any, Any]] = {"lane10": {}, "lane20": {}, "off10": {}, "off20": {}}
        for k in (10, 20):
            await judged(f"V1k{k}", 2000, k, "lane", stores[f"lane{k}"], await make_waiters(len(questions)),
                         questions)
        await judged("CALk10", 2000, 10, "direct", {}, lambda: DirectJudge(run), questions[:CAL_N])
        knob = None
        for name, env, calls, rule in KNOBS:
            run_knob = dataclasses.replace(run, provider=AgentProvider(engine, config, HttpProxyClient(),
                                                                       cli=knob_cli(env)))
            probe = f"P{name}"
            await judged(probe, 2000, 10, "direct", {}, lambda r=run_knob: DirectJudge(r), questions[:calls])
            ok = knob_passes(rows[probe], rule, 512)
            emit({"kind": "knob", "knob": name, "rule": rule, "passed": ok, "calls": len(rows[probe])})
            if ok:
                knob = (name, run_knob, rule)
                break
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
              "knob": knob[0] if knob else None})
    finally:
        with contextlib.suppress(Exception):
            from reader.search.judge_wait import stop

            await stop(engine)
        await queue.close_async()
        await engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(mcp_main()))
