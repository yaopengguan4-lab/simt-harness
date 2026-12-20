#!/usr/bin/env python3
"""Experiment 4 (revised): confidence-gated selective escalation.

Modes: breakeven (offline), probe (stage-1 only, old 320, 2 repeats),
gen (480-case holdout), mock, main (D vs G x3 + paired ablations).
Preregistration: docs/experiment-4-preregistration.md. Hard budget stop.
"""
import argparse, asyncio, hashlib, json, os, random, statistics, sys, time
from collections import Counter
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from run_pilot import Budget, build_request, call, parse_json
from run_v3 import SCEN, DISTRACT, UNIFORM, run_mutation, case_text, strict_score, bootstrap_ci

TOOL_LATENCY = 0.25
T0 = time.monotonic()

# ---------- break-even (offline) ----------
def breakeven():
    logical, physical, llm = 192, 62, 0.26183  # exp3 D per-repeat means
    delta = logical - physical
    rows = []
    for p in [0, 0.0001, 0.0002, 0.0005, 0.001, 0.002, 0.005, 0.01, 0.035]:
        imp = delta * p / (llm + logical * p) if p else 0.0
        rows.append(dict(tool_price_rmb=p, rel_improvement=round(imp, 4)))
    def be(target):
        # delta*p = target*(llm+logical*p) -> p = target*llm/(delta-target*logical)
        return round(target * llm / (delta - target * logical), 6)
    return dict(logical=logical, physical=physical, delta=delta,
                llm_cost_per_repeat=llm, curve=rows,
                breakeven_price_5pct=be(0.05), breakeven_price_10pct=be(0.10),
                anchors=dict(local_read_file=0, github_api=0,
                             web_search_approx=0.035))

# ---------- dataset generation (480 holdout) ----------
def make_holdout(n=480, seed=20261222):
    rng = random.Random(seed); cases = []
    plan = ([("mutation", True)] * 72 + [("mutation", False)] * 216 +
            [("adversarial", True)] * 96 +
            [("negative_control", True)] * 24 + [("negative_control", False)] * 72)
    assert len(plan) == n
    for i, (layer, need_ev) in enumerate(plan):
        scen = SCEN[(i * 7 + 3) % len(SCEN)]  # different rotation than exp3
        a, b = rng.randint(40, 900), rng.randint(5, 60)
        err = run_mutation(scen, a, b) or "AssertionError: mutated behavior"
        f, sym, cat, code, _, note, symptom = scen
        if layer == "negative_control":
            f = f"src/unique4/module_{i}.py"; symptom = f"src/unique4/caller_{i}.py"
            sym = f"handler_{i}"
        cand = sorted({f, symptom})
        if layer == "adversarial":
            trace = f"tests/test_case.py -> {symptom}:dispatch -> (internal)"
            log = f"recent changes in both {cand[0]} and {cand[1]}; symptom surfaces in {symptom}"
        elif need_ev:
            trace = f"tests/test_case.py -> {symptom}:dispatch -> (internal)"
            log = f"both {cand[0]} and {cand[1]} changed this week; unclear which broke it"
        else:
            trace = f"tests/test_case.py -> {f}:{sym}"
            log = f"failure isolated to {f}; no other recent changes"
        hist = "; ".join(rng.sample(DISTRACT, 2))
        cases.append(dict(
            id=1000 + i, layer=layer, evidence_needed=need_ev,
            test=f"tests/test_case_{1000+i}.py::test_variant_{rng.randint(100,999)}",
            error=err, trace=trace, candidates=cand,
            history=f"{log}. {hist}. passed {rng.randint(8,14)}/14 before.",
            truth_cat=cat, truth_file=f, truth_symbol=sym,
            evidence={f: f"# {f}\n{code}\n# recent change: {note}\n",
                      symptom: f"# {symptom}\ndef dispatch(...):\n    # thin wrapper, no logic change\n    ...\n"}))
    rng.shuffle(cases)
    cases.sort(key=lambda c: (hash(c["truth_file"]) % 5))
    for j, c in enumerate(cases):
        c["warp"], c["lane"] = j // 32, j % 32
    return cases

# ---------- shared packed arm ----------
def conf_of(o):
    try:
        v = float(o.get("confidence"))
        return v if 0.0 <= v <= 1.0 else None
    except Exception:
        return None

def strict1(c, o):
    return bool(o.get("category") == c["truth_cat"] and
                o.get("culprit_file") == c["truth_file"] and
                (o.get("culprit_symbol") or "").split(".")[-1] ==
                c["truth_symbol"].split(".")[-1])

async def packed_classify(lanes, arm, sem, budget, traces, mock, repeat):
    items = "\n\n".join(f"[item {c['id']}]\n{case_text(c)}" for c in lanes)
    prompt = (UNIFORM + f"\n\nClassify all {len(lanes)} items. Output ONLY "
              '{"results": [{"id": 0, ...same fields...}, ...]} '
              "one entry per item, id matching item number.\n\n" + items)
    text = await call(build_request([{"role": "user", "content": prompt}], max_tokens=6000),
                      sem, budget, traces, arm,
                      {"stage": 1, "repeat": repeat, "warp": lanes[0]["warp"],
                       "case_ids": [c["id"] for c in lanes],
                       "t_start_rel": round(time.monotonic() - T0, 3)}, mock, True)
    return {r.get("id"): r for r in parse_json(text).get("results", [])
            if isinstance(r, dict)}

async def tool_read(c, path, cache, events, warp):
    if cache is not None and path in cache:
        events.append(dict(warp=warp, path=path, physical=False, cache="warp_hit"))
        return cache[path], 0
    await asyncio.sleep(TOOL_LATENCY)
    ev = c["evidence"].get(path, f"# {path}\n(no such file)\n")
    ev += "\n# context\n" + "\n".join(f"# line {k}: guard/logging" for k in range(10))
    if cache is not None:
        cache[path] = ev
    events.append(dict(warp=warp, path=path, physical=True, cache="miss"))
    return ev, 1

async def arm_packed(cases, sem, budget, traces, mock, label, repeat=0,
                     mask_rule="needs", tau=None, coalesce=True):
    """mask_rule: needs (D) | gated (G) | all (no-mask ablation)."""
    t0 = time.monotonic(); results = [None] * len(cases)
    idx = {c["id"]: i for i, c in enumerate(cases)}
    logical = physical = masked = conf_missing = 0
    lane_records, tool_events = [], []
    for w in sorted(set(c["warp"] for c in cases)):
        lanes = [c for c in cases if c["warp"] == w]
        by_id = await packed_classify(lanes, label, sem, budget, traces, mock, repeat)
        active = []
        for c in lanes:
            o = by_id.get(c["id"], {})
            conf = conf_of(o)
            if conf is None:
                conf_missing += 1
            needs = bool(o.get("needs_evidence") and o.get("tool_path"))
            if mask_rule == "all":
                act = True
                o = dict(o, tool_path=o.get("tool_path") or c["candidates"][0])
            elif mask_rule == "gated":
                act = needs and (conf is None or conf < tau)
            else:
                act = needs
            lane_records.append(dict(case_id=c["id"], warp=w, repeat=repeat,
                confidence=conf, needs_evidence=bool(o.get("needs_evidence")),
                tool_path=o.get("tool_path"), active=act,
                stage1=dict(category=o.get("category"),
                            culprit_file=o.get("culprit_file"),
                            culprit_symbol=o.get("culprit_symbol")),
                stage1_strict=strict1(c, o)))
            if act:
                active.append((c, o))
        masked += len(lanes) - len(active); logical += len(active)
        cache = {} if coalesce else None  # warp-local cache
        ev_by = {}
        if coalesce:
            paths = sorted({o["tool_path"] for _, o in active})
            async def read_one(p):
                c0 = next(c for c, o in active if o["tool_path"] == p)
                return p, await tool_read(c0, p, cache, tool_events, w)
            for p, (ev, phys) in await asyncio.gather(*[read_one(p) for p in paths]):
                ev_by[p] = ev; physical += phys
        else:
            async def read_lane(c, o):
                ev, phys = await tool_read(c, o["tool_path"], None, tool_events, w)
                return c["id"], ev, phys
            for cid, ev, phys in await asyncio.gather(*[read_lane(c, o) for c, o in active]):
                ev_by[cid] = ev; physical += phys
        rev = {}
        if active:
            items = "\n\n".join(
                f"[item {c['id']}]\n{case_text(c)}\nEvidence:\n"
                f"{ev_by[o['tool_path']] if coalesce else ev_by[c['id']]}"
                for c, o in active)
            prompt = (UNIFORM + "\n\nRevise these items using evidence. Output ONLY "
                      '{"results": [{"id": 0, ...same fields..., '
                      '"needs_evidence": false}, ...]}\n\n' + items)
            text = await call(build_request([{"role": "user", "content": prompt}],
                                            max_tokens=6000),
                              sem, budget, traces, label,
                              {"stage": 2, "repeat": repeat, "warp": w,
                               "case_ids": [c["id"] for c, _ in active],
                               "t_start_rel": round(time.monotonic() - T0, 3)},
                              mock, True)
            rev = {r.get("id"): r for r in parse_json(text).get("results", [])
                   if isinstance(r, dict)}
        for c in lanes:
            final = rev.get(c["id"], by_id.get(c["id"], {}))
            results[idx[c["id"]]] = (final, 1 if c["id"] in rev else 0, 0)
            for rec in lane_records:
                if rec["case_id"] == c["id"] and rec["warp"] == w:
                    rec["final_strict"] = strict1(c, final)
                    rec["revised"] = c["id"] in rev
    extra = dict(logical=logical, physical_warp_local=physical, masked=masked,
                 confidence_missing=conf_missing)
    return results, time.monotonic() - t0, extra, lane_records, tool_events

async def run_arm(label, cases, sem, budget, traces, mock, repeat=0, **kw):
    start = len(traces)
    res, dt, extra, lane_recs, tool_evs = await arm_packed(
        cases, sem, budget, traces, mock, label, repeat=repeat, **kw)
    tr = traces[start:]; cost = sum(t["cost"] for t in tr)
    sc, per = strict_score(cases, res)
    row = dict(makespan_s=round(dt, 2), requests=len(tr),
               input_tokens=sum(t["usage"].get("prompt_tokens", 0) for t in tr),
               cache_hit_tokens=sum(t["usage"].get("prompt_cache_hit_tokens", 0) for t in tr),
               output_tokens=sum(t["usage"].get("completion_tokens", 0) for t in tr),
               cost_rmb=round(cost, 4),
               strict_cost_per_success=round(cost / max(sc["strict_success"], 1), 5),
               **extra, **sc)
    row["slices"] = {}
    for layer in sorted(set(c["layer"] for c in cases)):
        sel = [p for p in per if p["layer"] == layer]
        row["slices"][layer] = dict(n=len(sel), strict_rate=round(
            sum(p["strict"] for p in sel) / len(sel), 4))
    sel = [p for p in per if p["evidence_needed"]]
    row["slices"]["evidence_needed"] = dict(n=len(sel), strict_rate=round(
        sum(p["strict"] for p in sel) / len(sel), 4))
    return row, per, lane_recs, tool_evs

# ---------- probe ----------
def auc(scores, labels):
    pos = [s for s, l in zip(scores, labels) if l]
    neg = [s for s, l in zip(scores, labels) if not l]
    if not pos or not neg:
        return None
    wins = sum(1.0 if p > n else 0.5 if p == n else 0.0 for p in pos for n in neg)
    return wins / (len(pos) * len(neg))

async def probe(cases, sem, budget, traces, mock):
    records = []
    for rep in range(2):
        for w in sorted(set(c["warp"] for c in cases)):
            lanes = [c for c in cases if c["warp"] == w]
            by_id = await packed_classify(lanes, "probe", sem, budget, traces, mock, rep)
            for c in lanes:
                o = by_id.get(c["id"], {})
                records.append(dict(case_id=c["id"], warp=w, repeat=rep,
                    confidence=conf_of(o),
                    needs_evidence=bool(o.get("needs_evidence")),
                    tool_path=o.get("tool_path"),
                    prediction=dict(category=o.get("category"),
                                    culprit_file=o.get("culprit_file"),
                                    culprit_symbol=o.get("culprit_symbol")),
                    stage1_strict=strict1(c, o),
                    layer=c["layer"], evidence_needed=c["evidence_needed"]))
    active = [r for r in records if r["needs_evidence"] and r["tool_path"]
              and r["confidence"] is not None]
    a = auc([r["confidence"] for r in active], [r["stage1_strict"] for r in active])
    active_rate = (sum(r["stage1_strict"] for r in active) / len(active)) if active else 0
    best = None
    for tau in sorted({r["confidence"] for r in active}):
        skipped = [r for r in active if r["confidence"] >= tau]
        if not skipped:
            continue
        frac = len(skipped) / len(active)
        srate = sum(r["stage1_strict"] for r in skipped) / len(skipped)
        if frac >= 0.25 and srate >= active_rate:
            cand = dict(tau=tau, skipped_frac=round(frac, 4),
                        skipped_strict_rate=round(srate, 4))
            if best is None or frac > best["skipped_frac"] or (
                    frac == best["skipped_frac"] and tau > best["tau"]):
                best = cand
    passed = bool(a is not None and a >= 0.60 and best)
    return dict(records=records, n_active=len(active),
                auc_active=round(a, 4) if a is not None else None,
                active_stage1_strict_rate=round(active_rate, 4),
                tau_choice=best, probe_pass=passed,
                confidence_missing=sum(1 for r in records if r["confidence"] is None))

async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["breakeven", "probe", "gen", "mock", "main"], required=True)
    ap.add_argument("--budget-rmb", type=float, default=4.2)
    ap.add_argument("--spent-offset", type=float, default=0.0,
                    help="already-spent experiment-4 cost (probe) counted against cap")
    ap.add_argument("--tau", type=float, default=None)
    ap.add_argument("--concurrency", type=int, default=16)
    ap.add_argument("--dataset", default="experiments/api/v4_dataset.json")
    ap.add_argument("--out", default="experiments/api/v4_results.json")
    args = ap.parse_args()

    if args.mode == "breakeven":
        print(json.dumps(breakeven(), indent=1)); return
    if args.mode == "gen":
        cases = make_holdout()
        with open(args.dataset, "w") as f:
            json.dump(cases, f, indent=1, ensure_ascii=False)
        h = hashlib.sha256(open(args.dataset, "rb").read()).hexdigest()
        print("cases", len(cases), "sha256", h)
        print("layers", Counter(c["layer"] for c in cases))
        print("evidence_needed", sum(c["evidence_needed"] for c in cases),
              sum(c["evidence_needed"] for c in cases) / len(cases))
        return

    mock = args.mode == "mock"
    budget, traces = Budget(args.budget_rmb - args.spent_offset), []
    sem = asyncio.Semaphore(args.concurrency)
    t_start = time.monotonic()

    if args.mode in ("probe", "mock"):
        cases = json.load(open("experiments/api/v3_dataset.json"))
        if mock:
            cases = cases[:64]
        res = await probe(cases, sem, budget, traces, mock)
        out = dict(probe={k: v for k, v in res.items() if k != "records"},
                   probe_records=res["records"], breakeven=breakeven(),
                   meta=dict(probe_cost_rmb=round(budget.spent, 4),
                             budget_cap_rmb=args.budget_rmb, mock=mock,
                             wall_s=round(time.monotonic() - t_start, 1)),
                   traces=traces)
        with open(args.out, "w") as f:
            json.dump(out, f, indent=1)
        print(json.dumps(out["probe"], indent=1))
        print("probe cost", round(budget.spent, 4), "wall", out["meta"]["wall_s"])
        return

    # main
    assert args.tau is not None, "tau required (frozen from probe)"
    cases = json.load(open(args.dataset))
    rng = random.Random(777); per_repeat = []; per_case = {}
    all_lane, all_tool = [], []
    for rep in range(3):
        arms = [("D", dict(mask_rule="needs")),
                ("G", dict(mask_rule="gated", tau=args.tau))]
        rng.shuffle(arms)
        row = {"repeat": rep, "order": [a for a, _ in arms]}
        for label, kw in arms:
            r, per, lr, te = await run_arm(label, cases, sem, budget, traces,
                                           False, repeat=rep, **kw)
            row[label] = r; per_case[f"{label}@{rep}"] = per
            all_lane += [dict(arm=label, **x) for x in lr]
            all_tool += [dict(arm=label, repeat=rep, **x) for x in te]
            print(f"rep{rep} {label}: strict {r['strict_rate']:.3f} cost {r['cost_rmb']} "
                  f"cps {r['strict_cost_per_success']} makespan {r['makespan_s']}s "
                  f"logical {r['logical']} physical {r['physical_warp_local']} "
                  f"spent {budget.spent:.3f}", flush=True)
        per_repeat.append(row)
    # paired ablations: 240-case stratified subset, 1 repeat
    abl = []
    for layer in ["mutation", "adversarial", "negative_control"]:
        pool = [c for c in cases if c["layer"] == layer]
        abl += pool[::2]
    abl = [dict(c) for c in abl]
    for j, c in enumerate(abl):
        c["warp"], c["lane"] = j // 32, j % 32
    ablations = {}
    for label, kw in [("G_nomask", dict(mask_rule="all", tau=args.tau)),
                      ("G_nocoalesce", dict(mask_rule="gated", tau=args.tau,
                                            coalesce=False))]:
        r, per, lr, te = await run_arm(label, abl, sem, budget, traces,
                                       False, repeat=0, **kw)
        ablations[label] = r; per_case[label] = per
        all_lane += [dict(arm=label, **x) for x in lr]
        all_tool += [dict(arm=label, repeat=0, **x) for x in te]
        print(f"ablation {label}: strict {r['strict_rate']:.3f} cost {r['cost_rmb']} "
              f"cps {r['strict_cost_per_success']} spent {budget.spent:.3f}", flush=True)
    agg = {}
    for arm in ["D", "G"]:
        agg[arm] = {k: round(statistics.mean(r[arm][k] for r in per_repeat), 5)
                    for k in ["makespan_s", "cost_rmb", "strict_cost_per_success",
                              "strict_rate", "category_acc", "file_acc",
                              "symbol_acc", "requests", "logical",
                              "physical_warp_local", "masked"]}
    def pooled(arm):
        out = []
        for rep in range(3):
            for p in per_case[f"{arm}@{rep}"]:
                q = dict(p); q["warp"] = rep * 100 + p["warp"]; out.append(q)
        return out
    comp = bootstrap_ci(pooled("G"), pooled("D"),
                        agg["G"]["cost_rmb"] * 3, agg["D"]["cost_rmb"] * 3)
    ratio = agg["G"]["strict_cost_per_success"] / agg["D"]["strict_cost_per_success"]
    diff = agg["G"]["strict_rate"] - agg["D"]["strict_rate"]
    ci = comp["cost_per_success_ratio_ci95"]
    quality_ok = comp["strict_rate_diff_ci95"][0] > -0.05 or (
        diff >= -0.02 and ci[1] < 0.90)
    success = bool(ratio <= 0.90 and ci[1] < 1.0 and quality_ok)
    out = dict(aggregate=agg, per_repeat=per_repeat, ablations=ablations,
               comparison_G_vs_D=dict(cost_ratio_point=round(ratio, 4),
                                      strict_rate_diff_point=round(diff, 4),
                                      quality_guard_ok=quality_ok,
                                      success=success, **comp),
               breakeven=breakeven(), per_case=per_case,
               lane_records=all_lane, tool_events=all_tool,
               meta=dict(cases=len(cases), repeats=3, tau=args.tau,
                         evidence_needed_share=round(
                             sum(c["evidence_needed"] for c in cases) / len(cases), 4),
                         layers=dict(Counter(c["layer"] for c in cases)),
                         main_cost_rmb=round(budget.spent, 4),
                         spent_offset_rmb=args.spent_offset,
                         total_exp4_cost_rmb=round(budget.spent + args.spent_offset, 4),
                         budget_cap_rmb=args.budget_rmb,
                         wall_s=round(time.monotonic() - t_start, 1),
                         dataset_sha256=hashlib.sha256(
                             open(args.dataset, "rb").read()).hexdigest()),
               traces=traces)
    with open(args.out, "w") as f:
        json.dump(out, f, indent=1)
    print(json.dumps(agg, indent=1))
    print(json.dumps(out["comparison_G_vs_D"], indent=1))
    print("main cost", round(budget.spent, 4), "total exp4",
          out["meta"]["total_exp4_cost_rmb"], "wall", out["meta"]["wall_s"])

if __name__ == "__main__":
    asyncio.run(main())
