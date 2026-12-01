"""Spike mcp-judge driver (ADR-0039 B10 follow-up; docs/progress.yaml V.spike.mcp-judge). Runs INSIDE the stack's
`worker` container. run.sh sends spikes/judge-gate/driver.py (with JG_AS_LIBRARY=1, so its main does not run) and
then this file as ONE program: `python -c "<judge-gate driver>\n<this file>"`. Everything not defined here (Run,
TimedWaiter, Degrade, one_find, phase, grade, variant, emit, log, BUDGETS, find_mod, card_shape, judges, policy_mod,
...) is judge-gate's, unchanged. No `from __future__` here: judge-gate's line at the top covers the whole program.

The MCP question only: every find is on the internal owner channel (ADR-0039 decision 23; card_context true, as on
mcp, so context prefixes count in the budget) at the budget of its variant. Variants are data (VARIANTS):
  V0      never_judge at 2,000 (baseline, with the active prefixes overlay)
  V2b*    never_judge at 4,000 and 6,000 (a larger MCP budget, no judge)
  V1k*    judge BEFORE the selection: the top K (10, 20) of the preselection by score, each card cut to a snippet so
          the whole rendered input fits judge.input_cap_tokens (3,000, the lane's own cap), through the shipped Waiter
          and the deployed worker-judge lane (timeout 8.0 s, so the judge's own latency is measured); then find's
          step 7: the kept cards first under the budget, the rest of the preselection by score
  V3k*b4000  V1 at 4,000: the same judge inputs, so the lane's recorded outputs are replayed ($0); analyze.py takes
          the live judge time from the V1 row of the same question
  X<budget> the response a judged query gets when its judge misses the timeout (expanded, unjudged; no call)
Every distinct card set per question is graded once by judge-gate's Haiku grader. Spend and its cap as judge-gate.
Output: "JG " lines (ids, enums, counts, seconds, USD; no question, fact, card or model text).
"""

VARIANTS: tuple[dict[str, Any], ...] = (
    {"id": "V0", "budget": 2000, "k": None},
    {"id": "V2b4000", "budget": 4000, "k": None},
    {"id": "V2b6000", "budget": 6000, "k": None},
    {"id": "V1k10", "budget": 2000, "k": 10},
    {"id": "V1k20", "budget": 2000, "k": 20},
    {"id": "V3k10b4000", "budget": 4000, "k": 10, "live_from": "V1k10"},
    {"id": "V3k20b4000", "budget": 4000, "k": 20, "live_from": "V1k20"},
)
FRAME_CHARS_PER_CARD = 8  # "\n\n[nn] " around each card in judges.render_find_input, plus the context's "\n"

SNIP: contextvars.ContextVar[tuple[int, int] | None] = contextvars.ContextVar("snip", default=None)  # (K, chars)
TOPK: dict[str, int] = {}
for v in VARIANTS:
    BUDGETS[v["id"]] = v["budget"]
    if v["k"]:
        BUDGETS["X" + str(v["budget"])] = v["budget"]
        TOPK[v["id"]] = v["k"]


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
              "variants": VARIANTS, "concurrency": concurrency, "input_cap_tokens":
              base.data["judge"]["input_cap_tokens"], "policy_version_shipped": policy_mod.policy_version(base),
              "judge_model": config.tasks[judges.FIND].model, "run_id": str(run.run_id)})

        async def waiter() -> Any:
            return TimedWaiter(Waiter(engine=engine, enqueue=jobs.enqueue, policy=before_p,
                                      daily_budget_usd=await run.daily()))

        rows: dict[str, dict[str, dict[str, Any]]] = {}
        for v in VARIANTS:  # unjudged first, then the live judged phases, then the replays
            if v["k"] is None:
                rows[v["id"]] = await phase(run, "score", v["id"], questions, score_p, lambda: None, concurrency)
                continue
            x = "X" + str(v["budget"])
            if x not in rows:
                rows[x] = await phase(run, "expand", x, questions, before_p, Degrade, concurrency)
            waiters = [await waiter() for _ in questions]
            rows[v["id"]] = await phase(run, "judged", v["id"], questions, before_p, waiters.pop, concurrency)

        graded: set[tuple[str, tuple[str, ...]]] = set()
        by_id = {q["id"]: q for q in questions}
        gate = asyncio.Semaphore(concurrency)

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
            emit({"kind": "grade", "phase": "grade", "channel": name, "qid": qid, "type": by_id[qid]["type"],
                  "cards": list(key[1]), **verdict})

        await asyncio.gather(*(go(n, qid, r) for n, found in rows.items() for qid, r in found.items()))
        emit({"kind": "end", "spent_usd": str(await run.spend()), "stopped_at_cap": run.stop})
    finally:
        with contextlib.suppress(Exception):
            from reader.search.judge_wait import stop

            await stop(engine)
        await queue.close_async()
        await engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(mcp_main()))
