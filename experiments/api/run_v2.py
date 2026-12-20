#!/usr/bin/env python3
"""API experiment v2: harder cases, randomized arm order, repeats,
packed-with-evidence, and a hybrid packed-classify + SIMT-evidence arm.

Improvements over pilot:
- ambiguous/adversarial cases with distractor context and longer logs
- physical tool calls carry a fixed 0.25s latency (same for every arm;
  dedup/coalescing therefore has a real, fair makespan effect)
- arm order randomized per repeat; 3 repeats; per-repeat + aggregate stats
- D2 packed arm gets an evidence stage (packed revise)
- F hybrid: packed classify -> mask/coalesce evidence -> per-lane revise
- E SIMT v2: cache primer + stage-2 lane compaction grouped by tool path
Budget: conservative peak-price accounting, hard stop at cap.
"""
import argparse, asyncio, json, os, random, statistics, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from run_pilot import (UNIFORM, TEMPLATES, EVIDENCE, Budget, build_request,
                       call, parse_json, score)

TOOL_LATENCY = 0.25
DISTRACTORS = [
    "unrelated warning: DeprecationWarning in src/api/client.py",
    "flaky network retry in tests/test_worker.py earlier today",
    "recent commit touched src/cache/store.py (formatting only)",
    "CI runner disk at 81%, previous job retried once",
    "dependency lockfile regenerated last Friday",
]

def make_cases_v2(n, seed=11):
    rng = random.Random(seed); cases = []
    for i in range(n):
        t = TEMPLATES[i % len(TEMPLATES)]
        hard = (i // len(TEMPLATES)) % 2 == 1  # half the cases are hard
        log = "\n".join(f"  log[{j}] {rng.choice(DISTRACTORS)}" for j in range(6 if hard else 2))
        cases.append(dict(
            id=i, warp=i // 32, lane=i % 32, hard=hard,
            test=f"tests/test_case_{i}.py::test_variant_{rng.randint(100,999)}",
            error=t["err"], trace=t["trace"],
            history=(f"history: passed {rng.randint(3,14)}/14 recent runs; "
                     f"last green {rng.randint(1,9)}d ago\n{log}"),
            truth_cat=t["cat"], truth_file=t["file"]))
    rng.shuffle(cases)
    for j, c in enumerate(cases): c["warp"], c["lane"] = j // 32, j % 32
    return cases

def case_text(c):
    return (f"Failing test: {c['test']}\nError: {c['error']}\n"
            f"Trace: {c['trace']}\n{c['history']}")

async def tool_read(path, cache):
    """Physical tool call: fixed latency; cache hit = dedup/coalesced."""
    if cache is not None and path in cache:
        return cache[path], 0
    await asyncio.sleep(TOOL_LATENCY)
    ev = EVIDENCE.get(path, f"# {path}\n(no such file)\n") + \
        "\n# --- surrounding context ---\n" + "\n".join(
            f"# line {k}: implementation detail, guard clauses, logging" for k in range(12))
    if cache is not None: cache[path] = ev
    return ev, 1

async def lane_two_stage(c, arm, sem, budget, traces, mock, muse, tool_cache):
    msgs = [{"role": "system", "content": UNIFORM},
            {"role": "user", "content": case_text(c)}]
    out = parse_json(await call(build_request(msgs), sem, budget, traces,
                                arm, {"case": c["id"], "stage": 1}, mock, muse))
    logical = physical = 0
    if out.get("needs_evidence") and out.get("tool_path"):
        logical = 1
        ev, physical = await tool_read(out["tool_path"], tool_cache)
        msgs2 = [{"role": "system", "content": UNIFORM},
                 {"role": "user", "content": case_text(c) +
                  f"\n\nEvidence from read_file({out['tool_path']}):\n{ev}\n"
                  "Revise your JSON answer. needs_evidence must be false."}]
        out = parse_json(await call(build_request(msgs2), sem, budget, traces,
                                    arm, {"case": c["id"], "stage": 2}, mock, muse))
    return out, logical, physical

async def arm_strong(cases, sem, budget, traces, mock, muse):
    t0 = time.monotonic(); cache = {}
    await lane_two_stage(cases[0], "C-primer", sem, budget, traces, mock, muse, cache)
    res = await asyncio.gather(*[lane_two_stage(c, "C", sem, budget, traces,
                                                mock, muse, cache) for c in cases])
    return list(res), time.monotonic() - t0

async def packed_classify(lanes, arm, sem, budget, traces, mock, muse):
    items = "\n\n".join(f"[item {c['id']}]\n{case_text(c)}" for c in lanes)
    prompt = (UNIFORM + f"\n\nClassify all {len(lanes)} items. Output ONLY "
              '{"results": [{"id": 0, ...same fields...}, ...]} '
              "one entry per item, id matching item number.\n\n" + items)
    text = await call(build_request([{"role": "user", "content": prompt}],
                                    max_tokens=6000),
                      sem, budget, traces, arm, {"stage": 1}, mock, muse)
    parsed = parse_json(text)
    return {r.get("id"): r for r in parsed.get("results", []) if isinstance(r, dict)}

async def arm_packed2(cases, sem, budget, traces, mock, muse):
    t0 = time.monotonic(); results = [None] * len(cases); cache = {}
    for w in sorted(set(c["warp"] for c in cases)):
        lanes = [c for c in cases if c["warp"] == w]
        by_id = await packed_classify(lanes, "D", sem, budget, traces, mock, muse)
        need = [(c, by_id.get(c["id"], {})) for c in lanes
                if by_id.get(c["id"], {}).get("needs_evidence")
                and by_id.get(c["id"], {}).get("tool_path")]
        logical = len(need); physical = 0; ev_by_path = {}
        for _, o in need:
            if o["tool_path"] not in ev_by_path:
                ev_by_path[o["tool_path"]], p = await tool_read(o["tool_path"], cache)
                physical += p
        if need:
            items = "\n\n".join(
                f"[item {c['id']}]\n{case_text(c)}\nEvidence:\n{ev_by_path[o['tool_path']]}"
                for c, o in need)
            prompt = (UNIFORM + "\n\nRevise these items using evidence. Output ONLY "
                      '{"results": [{"id": 0, ...same fields..., '
                      '"needs_evidence": false}, ...]}\n\n' + items)
            text = await call(build_request([{"role": "user", "content": prompt}],
                                            max_tokens=6000),
                              sem, budget, traces, "D", {"stage": 2}, mock, muse)
            rev = {r.get("id"): r for r in parse_json(text).get("results", [])
                   if isinstance(r, dict)}
        else:
            rev = {}
        for c in lanes:
            results[cases.index(c)] = (rev.get(c["id"], by_id.get(c["id"], {})),
                                       1 if c["id"] in rev else 0, 0)
        results[cases.index(lanes[0])] = (results[cases.index(lanes[0])][0],
                                          results[cases.index(lanes[0])][1], physical)
    return results, time.monotonic() - t0

async def arm_simt2(cases, sem, budget, traces, mock, muse):
    t0 = time.monotonic(); results = [None] * len(cases)
    cache = {}
    await lane_two_stage(cases[0], "E-primer", sem, budget, traces, mock, muse, cache)
    logical = physical = masked = 0
    for w in sorted(set(c["warp"] for c in cases)):
        lanes = [c for c in cases if c["warp"] == w]
        stage1 = await asyncio.gather(*[
            call(build_request([{"role": "system", "content": UNIFORM},
                                {"role": "user", "content": case_text(c)}]),
                 sem, budget, traces, "E", {"case": c["id"], "stage": 1}, mock, muse)
            for c in lanes])
        outs = [parse_json(s) for s in stage1]
        active = [(c, o) for c, o in zip(lanes, outs)
                  if o.get("needs_evidence") and o.get("tool_path")]
        masked += len(lanes) - len(active); logical += len(active)
        # coalesce + compaction: group active lanes by tool path
        paths = sorted({o["tool_path"] for _, o in active})
        ev = {}
        for p in paths:
            ev[p], phys = await tool_read(p, cache); physical += phys
        active.sort(key=lambda co: co[1]["tool_path"])  # compaction
        async def revise(c, o):
            msgs = [{"role": "system", "content": UNIFORM},
                    {"role": "user", "content": case_text(c) +
                     f"\n\nEvidence from read_file({o['tool_path']}):\n{ev[o['tool_path']]}\n"
                     "Revise your JSON answer. needs_evidence must be false."}]
            return parse_json(await call(build_request(msgs), sem, budget,
                              traces, "E", {"case": c["id"], "stage": 2}, mock, muse))
        revised = await asyncio.gather(*[revise(c, o) for c, o in active])
        rev = {c["id"]: r for (c, _), r in zip(active, revised)}
        for c, o in zip(lanes, outs):
            results[cases.index(c)] = (rev.get(c["id"], o),
                                       1 if c["id"] in rev else 0, 0)
    return results, time.monotonic() - t0, dict(logical=logical, physical=physical, masked=masked)

async def arm_hybrid(cases, sem, budget, traces, mock, muse):
    """F: packed classify -> SIMT mask/coalesce evidence -> per-lane revise."""
    t0 = time.monotonic(); results = [None] * len(cases); cache = {}
    logical = physical = masked = 0
    for w in sorted(set(c["warp"] for c in cases)):
        lanes = [c for c in cases if c["warp"] == w]
        by_id = await packed_classify(lanes, "F", sem, budget, traces, mock, muse)
        active = [(c, by_id.get(c["id"], {})) for c in lanes
                  if by_id.get(c["id"], {}).get("needs_evidence")
                  and by_id.get(c["id"], {}).get("tool_path")]
        masked += len(lanes) - len(active); logical += len(active)
        paths = sorted({o["tool_path"] for _, o in active}); ev = {}
        for p in paths:
            ev[p], phys = await tool_read(p, cache); physical += phys
        async def revise(c, o):
            msgs = [{"role": "system", "content": UNIFORM},
                    {"role": "user", "content": case_text(c) +
                     f"\n\nEvidence from read_file({o['tool_path']}):\n{ev[o['tool_path']]}\n"
                     "Revise your JSON answer. needs_evidence must be false."}]
            return parse_json(await call(build_request(msgs), sem, budget,
                              traces, "F", {"case": c["id"], "stage": 2}, mock, muse))
        revised = await asyncio.gather(*[revise(c, o) for c, o in active])
        rev = {c["id"]: r for (c, _), r in zip(active, revised)}
        for c in lanes:
            results[cases.index(c)] = (rev.get(c["id"], by_id.get(c["id"], {})),
                                       1 if c["id"] in rev else 0, 0)
    return results, time.monotonic() - t0, dict(logical=logical, physical=physical, masked=masked)

async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", type=int, default=96)
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--budget-rmb", type=float, default=9.6)
    ap.add_argument("--concurrency", type=int, default=16)
    ap.add_argument("--mock", action="store_true")
    ap.add_argument("--muse-connector", action="store_true")
    ap.add_argument("--out", default="experiments/api/v2_results.json")
    args = ap.parse_args()
    cases = make_cases_v2(args.cases)
    budget, traces = Budget(args.budget_rmb), []
    sem = asyncio.Semaphore(args.concurrency)
    per_repeat = []
    rng = random.Random(99)
    for rep in range(args.repeats):
        arms = ["C", "D", "E", "F"]; rng.shuffle(arms)
        row = {"repeat": rep, "order": arms}
        for arm in arms:
            start = len(traces)
            if arm == "C":
                res, dt = await arm_strong(cases, sem, budget, traces, args.mock, args.muse_connector)
                extra = {}
            elif arm == "D":
                res, dt = await arm_packed2(cases, sem, budget, traces, args.mock, args.muse_connector)
                extra = {}
            elif arm == "E":
                res, dt, extra = await arm_simt2(cases, sem, budget, traces, args.mock, args.muse_connector)
            else:
                res, dt, extra = await arm_hybrid(cases, sem, budget, traces, args.mock, args.muse_connector)
            tr = traces[start:]
            cost = sum(t["cost"] for t in tr); sc = score(cases, res)
            row[arm] = dict(makespan_s=round(dt, 2), requests=len(tr),
                input_tokens=sum(t["usage"].get("prompt_tokens", 0) for t in tr),
                cache_hit_tokens=sum(t["usage"].get("prompt_cache_hit_tokens", 0) for t in tr),
                output_tokens=sum(t["usage"].get("completion_tokens", 0) for t in tr),
                cost_rmb=round(cost, 4),
                cost_per_success_rmb=round(cost / max(sc["success"], 1), 5),
                logical_tools=sum(r[1] for r in res),
                physical_tools=extra.get("physical", sum(r[2] for r in res)),
                **extra, **sc)
            print(f"rep{rep} arm{arm}: {row[arm]}", flush=True)
        per_repeat.append(row)
    agg = {}
    for arm in ["C", "D", "E", "F"]:
        agg[arm] = {k: round(statistics.mean(r[arm][k] for r in per_repeat), 5)
                    for k in ["makespan_s", "cost_rmb", "cost_per_success_rmb",
                              "category_acc", "file_acc", "schema_rate", "requests"]}
        agg[arm]["makespan_sd"] = round(statistics.pstdev(
            [r[arm]["makespan_s"] for r in per_repeat]), 2) if args.repeats > 1 else 0
    out = dict(aggregate=agg, per_repeat=per_repeat,
               meta=dict(cases=len(cases), repeats=args.repeats, mock=args.mock,
                         tool_latency_s=TOOL_LATENCY,
                         total_cost_rmb=round(budget.spent, 4),
                         budget_cap_rmb=args.budget_rmb), traces=traces)
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w") as f: json.dump(out, f, indent=1)
    print(json.dumps(agg, indent=1)); print("total cost RMB", round(budget.spent, 4))

if __name__ == "__main__":
    asyncio.run(main())
