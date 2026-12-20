#!/usr/bin/env python3
"""Experiment 5 A+B: shuffle/reduce quality + rate-limited warp scheduling.
Preregistration: docs/experiment-5-preregistration.md. Hard stop in code."""
import argparse, asyncio, hashlib, json, os, random, re, statistics, sys, time
from collections import Counter
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from run_pilot import Budget, build_request, http_call, parse_json
from run_v3 import SCEN, DISTRACT, UNIFORM, run_mutation, case_text, strict_score, bootstrap_ci
from run_v4 import strict1, conf_of, tool_read

T0 = time.monotonic()
def rel(): return round(time.monotonic() - T0, 3)

# ---------- dataset ----------
def make_dataset(n=480, seed=20261223):
    rng = random.Random(seed); cases = []
    plan = ([("adversarial", True)] * 160 + [("mutation", True)] * 160 +
            [("mutation", False)] * 80 + [("negative_control", True)] * 40 +
            [("negative_control", False)] * 40)
    assert len(plan) == n
    for i, (layer, need_ev) in enumerate(plan):
        scen = SCEN[(i * 11 + 5) % len(SCEN)]
        a, b = rng.randint(40, 900), rng.randint(5, 60)
        err = run_mutation(scen, a, b) or "AssertionError: mutated behavior"
        f, sym, cat, code, _, note, symptom = scen
        if layer == "negative_control":
            f = f"src/unique5/module_{i}.py"; symptom = f"src/unique5/caller_{i}.py"
            sym = f"handler_{i}"
        cand = sorted({f, symptom})
        if layer == "adversarial" or need_ev:
            trace = f"tests/test_case.py -> {symptom}:dispatch -> (internal)"
            log = f"recent changes in both {cand[0]} and {cand[1]}; symptom surfaces in {symptom}"
        else:
            trace = f"tests/test_case.py -> {f}:{sym}"
            log = f"failure isolated to {f}; no other recent changes"
        hist = "; ".join(rng.sample(DISTRACT, 2))
        cases.append(dict(id=2000 + i, layer=layer, evidence_needed=need_ev,
            test=f"tests/test_case_{2000+i}.py::test_variant_{rng.randint(100,999)}",
            error=err, trace=trace, candidates=cand,
            history=f"{log}. {hist}. passed {rng.randint(8,14)}/14 before.",
            truth_cat=cat, truth_file=f, truth_symbol=sym,
            evidence={f: f"# {f}\n{code}\n# recent change: {note}\n",
                      symptom: f"# {symptom}\ndef dispatch(...):\n    # thin wrapper, no logic change\n    ...\n"}))
    rng.shuffle(cases)
    cases.sort(key=lambda c: c["truth_file"])  # clustered warps (declared)
    for j, c in enumerate(cases):
        c["warp"], c["lane"] = j // 32, j % 32
    return cases

# ---------- gateway (B) ----------
class Gateway:
    def __init__(self, rpm=120, tpm=60000):
        self.rpm, self.tpm = rpm, tpm
        self.tr, self.tt = float(rpm), float(tpm)
        self.last = time.monotonic(); self.lock = asyncio.Lock()
        self.n429 = 0
    def _refill(self):
        now = time.monotonic(); dt = now - self.last; self.last = now
        self.tr = min(self.rpm, self.tr + dt * self.rpm / 60)
        self.tt = min(self.tpm, self.tt + dt * self.tpm / 60)
    async def acquire(self, est_tokens, shadow):
        waits = 0; t_start = time.monotonic()
        while True:
            async with self.lock:
                self._refill()
                if self.tr >= 1 and self.tt >= est_tokens:
                    self.tr -= 1; self.tt -= est_tokens
                    return waits, round(time.monotonic() - t_start, 3)
                wait = max((1 - self.tr) * 60 / self.rpm if self.tr < 1 else 0,
                           (est_tokens - self.tt) * 60 / self.tpm if self.tt < est_tokens else 0)
                if not shadow:
                    self.n429 += 1; waits += 1
            await asyncio.sleep(wait if shadow else wait * 1.3 + 0.05)

# ---------- API call ----------
async def api(prompt, arm, meta, sem, budget, traces, mock, temp=0.0,
              gateway=None, shadow=False, max_tokens=6000):
    payload = build_request([{"role": "user", "content": prompt}], max_tokens=max_tokens)
    payload["temperature"] = temp
    est = int(len(prompt) / 3.5) + 400
    async with sem:
        n429, gw_wait = (0, 0.0)
        if gateway is not None:
            n429, gw_wait = await gateway.acquire(est, shadow)
        t0 = time.monotonic()
        if mock:
            await asyncio.sleep(0.005)
            ids = [int(x) for x in re.findall(r"\[item (\d+)\]", prompt)]
            if ids:
                content = json.dumps({"results": [
                    dict(id=i, category="regression", culprit_file="src/billing/invoice.py",
                         culprit_symbol="apply_discount", confidence=0.6,
                         needs_evidence=True, tool_path="src/billing/invoice.py")
                    for i in ids]})
            else:
                content = json.dumps(dict(category="regression",
                    culprit_file="src/billing/invoice.py", culprit_symbol="apply_discount",
                    confidence=0.6, needs_evidence=True, tool_path="src/billing/invoice.py"))
            usage = {"prompt_tokens": est, "completion_tokens": 60,
                     "prompt_cache_hit_tokens": 0, "prompt_cache_miss_tokens": est}
            cost = 0.0
        else:
            for attempt in range(3):
                try:
                    resp = await asyncio.to_thread(http_call, payload, True); break
                except Exception:
                    if attempt == 2: raise
                    await asyncio.sleep(2 * (attempt + 1))
            content = resp["choices"][0]["message"]["content"]
            usage = resp.get("usage", {})
            cost = await budget.charge(usage)
        traces.append(dict(arm=arm, latency=round(time.monotonic() - t0, 3), cost=cost,
                           usage=usage, t_start_rel=rel(), n429=n429, gw_wait=gw_wait, **meta))
        return content

def packed_prompt(lanes, instruction):
    items = "\n\n".join(f"[item {c['id']}]\n{case_text(c)}" for c in lanes)
    return (UNIFORM + f"\n\n{instruction} Output ONLY "
            '{"results": [{"id": 0, ...same fields...}, ...]} '
            "one entry per item, id matching item number.\n\n" + items)

async def packed_call(lanes, instruction, arm, meta, sem, budget, traces, mock,
                      temp=0.0, gateway=None, shadow=False):
    text = await api(packed_prompt(lanes, instruction), arm, meta, sem, budget,
                     traces, mock, temp=temp, gateway=gateway, shadow=shadow)
    return {r.get("id"): r for r in parse_json(text).get("results", [])
            if isinstance(r, dict)}

# ---------- digest ----------
def make_digest(lanes, by_id):
    cats, files, hi = Counter(), Counter(), []
    needs = 0
    for c in lanes:
        o = by_id.get(c["id"], {})
        if o.get("category"): cats[o["category"]] += 1
        if o.get("culprit_file"): files[o["culprit_file"]] += 1
        conf = conf_of(o)
        if conf is not None and conf >= 0.8 and o.get("culprit_file"):
            hi.append(f"{o['culprit_file']}:{o.get('culprit_symbol')}")
        needs += bool(o.get("needs_evidence"))
    return (f"Warp digest (anonymized peer conclusions, may be wrong): "
            f"category votes {dict(cats)}; culprit-file votes {dict(files)}; "
            f"high-confidence conclusions {sorted(set(hi))[:12]}; "
            f"peers requesting evidence {needs}/{len(lanes)}.")

# ---------- A arms ----------
async def arm_shuffle(cases, mode, sem, budget, traces, mock, repeat=0, label="S"):
    """mode: real | none | placebo. Chunked stage1 -> digest -> stage2 active."""
    t0 = time.monotonic(); results = [None] * len(cases)
    idx = {c["id"]: i for i, c in enumerate(cases)}
    warps = sorted(set(c["warp"] for c in cases))
    stage1, digests, lane_recs = {}, {}, []
    for w in warps:
        lanes = [c for c in cases if c["warp"] == w]
        chunks = [lanes[i:i+8] for i in range(0, len(lanes), 8)]
        outs = await asyncio.gather(*[
            packed_call(ch, f"Classify all {len(ch)} items.", label,
                        {"stage": 1, "repeat": repeat, "warp": w,
                         "case_ids": [c["id"] for c in ch]},
                        sem, budget, traces, mock) for ch in chunks])
        by_id = {}
        for o in outs: by_id.update(o)
        stage1[w] = by_id; digests[w] = make_digest(lanes, by_id)
    changed = fixed = broken = 0
    for wi, w in enumerate(warps):
        lanes = [c for c in cases if c["warp"] == w]
        by_id = stage1[w]
        active = [(c, by_id.get(c["id"], {})) for c in lanes
                  if by_id.get(c["id"], {}).get("needs_evidence")
                  and by_id.get(c["id"], {}).get("tool_path")]
        cache, events, ev_by = {}, [], {}
        paths = sorted({o["tool_path"] for _, o in active})
        async def read_one(p):
            c0 = next(c for c, o in active if o["tool_path"] == p)
            return p, await tool_read(c0, p, cache, events, w)
        for p, (ev, _) in await asyncio.gather(*[read_one(p) for p in paths]):
            ev_by[p] = ev
        rev = {}
        if active:
            dg = ""
            if mode == "real": dg = "\n" + digests[w] + "\n"
            elif mode == "placebo": dg = "\n" + digests[warps[(wi + 1) % len(warps)]] + "\n"
            items = "\n\n".join(
                f"[item {c['id']}]\n{case_text(c)}\nYour stage-1 guess: "
                f"{o.get('category')}/{o.get('culprit_file')}/{o.get('culprit_symbol')}\n"
                f"Evidence:\n{ev_by[o['tool_path']]}" for c, o in active)
            prompt = (UNIFORM + dg + "\nRevise these items using evidence"
                      + (" and the warp digest (peer conclusions may be wrong; "
                         "trust your own evidence over digest votes)" if dg else "")
                      + '. Output ONLY {"results": [{"id": 0, ...same fields..., '
                        '"needs_evidence": false}, ...]}\n\n' + items)
            text = await api(prompt, label, {"stage": 2, "repeat": repeat, "warp": w,
                             "case_ids": [c["id"] for c, _ in active]},
                             sem, budget, traces, mock)
            rev = {r.get("id"): r for r in parse_json(text).get("results", [])
                   if isinstance(r, dict)}
        for c in lanes:
            s1 = by_id.get(c["id"], {}); final = rev.get(c["id"], s1)
            results[idx[c["id"]]] = (final, 1 if c["id"] in rev else 0, 0)
            ch = c["id"] in rev and (final.get("culprit_file") != s1.get("culprit_file")
                                     or final.get("culprit_symbol") != s1.get("culprit_symbol")
                                     or final.get("category") != s1.get("category"))
            changed += bool(ch)
            if ch and strict1(c, final) and not strict1(c, s1): fixed += 1
            if ch and strict1(c, s1) and not strict1(c, final): broken += 1
            lane_recs.append(dict(case_id=c["id"], warp=w, repeat=repeat, arm=label,
                stage1_strict=strict1(c, s1), final_strict=strict1(c, final),
                revised=c["id"] in rev, changed=bool(ch)))
    extra = dict(changed=changed, fixed=fixed, broken=broken,
                 digest_chars=round(statistics.mean(len(d) for d in digests.values()), 1))
    return results, time.monotonic() - t0, extra, lane_recs

async def arm_sc(cases, sem, budget, traces, mock, repeat=0):
    t0 = time.monotonic(); samples = []
    warps = sorted(set(c["warp"] for c in cases))
    for s in range(3):
        by_all = {}
        for w in warps:
            lanes = [c for c in cases if c["warp"] == w]
            by_all.update(await packed_call(
                lanes, f"Classify all {len(lanes)} items.", "SC",
                {"stage": 1, "repeat": repeat, "sample": s, "warp": w,
                 "case_ids": [c["id"] for c in lanes]},
                sem, budget, traces, mock, temp=0.7))
        samples.append(by_all)
    results = []
    for c in cases:
        outs = [samples[s].get(c["id"], {}) for s in range(3)]
        vote = {}
        for field in ["category", "culprit_file", "culprit_symbol"]:
            vote[field] = Counter(o.get(field) for o in outs).most_common(1)[0][0]
        results.append((vote, 0, 0))
    return results, time.monotonic() - t0, {}, []

def summarize(label, cases, results, dt, traces, start, extra):
    tr = traces[start:]; cost = sum(t["cost"] for t in tr)
    sc, per = strict_score(cases, results)
    row = dict(makespan_s=round(dt, 2), requests=len(tr), cost_rmb=round(cost, 4),
               strict_cost_per_success=round(cost / max(sc["strict_success"], 1), 5),
               n429=sum(t.get("n429", 0) for t in tr), **extra, **sc)
    row["slices"] = {}
    for layer in sorted(set(c["layer"] for c in cases)):
        sel = [p for p in per if p["layer"] == layer]
        row["slices"][layer] = dict(n=len(sel), strict_rate=round(
            sum(p["strict"] for p in sel) / len(sel), 4))
    return row, per

# ---------- B arms ----------
async def arm_sched(cases, sem, budget, traces, mock, repeat=0, label="S_B",
                    resident=6, compaction=True, coalesce=True, shadow=True,
                    gateway=None):
    """Packed stage1 per warp; mask; evidence; packed revise (compacted or per-warp)."""
    t0 = time.monotonic(); results = [None] * len(cases)
    idx = {c["id"]: i for i, c in enumerate(cases)}
    completion = {}
    warps = sorted(set(c["warp"] for c in cases))
    warp_sem = asyncio.Semaphore(resident)
    stage1 = {}
    async def do_warp(w):
        async with warp_sem:
            lanes = [c for c in cases if c["warp"] == w]
            stage1[w] = await packed_call(
                lanes, f"Classify all {len(lanes)} items.", label,
                {"stage": 1, "repeat": repeat, "warp": w,
                 "case_ids": [c["id"] for c in lanes]},
                sem, budget, traces, mock, gateway=gateway, shadow=shadow)
            for c in lanes: completion[c["id"]] = rel()
    if resident == 1:
        for w in warps: await do_warp(w)
    else:
        await asyncio.gather(*[do_warp(w) for w in warps])
    active = []
    for w in warps:
        for c in [x for x in cases if x["warp"] == w]:
            o = stage1[w].get(c["id"], {})
            if o.get("needs_evidence") and o.get("tool_path"):
                active.append((c, o))
    # evidence
    ev_by_id = {}
    if coalesce:
        cache, events = {}, []
        paths = sorted({o["tool_path"] for _, o in active})
        async def read_one(p):
            c0 = next(c for c, o in active if o["tool_path"] == p)
            return p, await tool_read(c0, p, cache, events, 0)
        ev_by_path = {}
        for p, (ev, _) in await asyncio.gather(*[read_one(p) for p in paths]):
            ev_by_path[p] = ev
        for c, o in active: ev_by_id[c["id"]] = ev_by_path[o["tool_path"]]
        logical, physical = len(active), len(paths)
    else:
        async def read_lane(c, o):
            ev, _ = await tool_read(c, o["tool_path"], None, [], c["warp"])
            return c["id"], ev
        for cid, ev in await asyncio.gather(*[read_lane(c, o) for c, o in active]):
            ev_by_id[cid] = ev
        logical = physical = len(active)
    # stage2 groups
    if compaction:
        groups = [active[i:i+32] for i in range(0, len(active), 32)]
    else:
        groups = [[(c, o) for c, o in active if c["warp"] == w] for w in warps]
        groups = [g for g in groups if g]
    rev = {}
    async def do_group(g):
        items = "\n\n".join(f"[item {c['id']}]\n{case_text(c)}\nEvidence:\n{ev_by_id[c['id']]}"
                            for c, o in g)
        prompt = (UNIFORM + '\n\nRevise these items using evidence. Output ONLY '
                  '{"results": [{"id": 0, ...same fields..., "needs_evidence": false}, ...]}\n\n'
                  + items)
        text = await api(prompt, label, {"stage": 2, "repeat": repeat,
                         "case_ids": [c["id"] for c, _ in g]},
                         sem, budget, traces, mock, gateway=gateway, shadow=shadow)
        out = {r.get("id"): r for r in parse_json(text).get("results", [])
               if isinstance(r, dict)}
        rev.update(out)
        for c, _ in g: completion[c["id"]] = rel()
    if resident == 1:
        for g in groups: await do_group(g)
    else:
        await asyncio.gather(*[do_group(g) for g in groups])
    for c in cases:
        final = rev.get(c["id"], stage1[c["warp"]].get(c["id"], {}))
        results[idx[c["id"]]] = (final, 1 if c["id"] in rev else 0, 0)
    extra = dict(logical=logical, physical=physical, active=len(active))
    return results, time.monotonic() - t0, extra, completion

async def arm_C(cases, sem, budget, traces, mock, repeat=0, label="C",
                shadow=False, gateway=None):
    t0 = time.monotonic(); completion = {}
    async def lane(c):
        text = await api(UNIFORM + "\n\n" + case_text(c), label,
                         {"stage": 1, "repeat": repeat, "case": c["id"]},
                         sem, budget, traces, mock, gateway=gateway, shadow=shadow,
                         max_tokens=300)
        o = parse_json(text); completion[c["id"]] = rel()
        if o.get("needs_evidence") and o.get("tool_path"):
            ev, _ = await tool_read(c, o["tool_path"], {}, [], c["warp"])
            text = await api(UNIFORM + "\n\n" + case_text(c) +
                             f"\n\nEvidence:\n{ev}\nRevise. needs_evidence false.",
                             label, {"stage": 2, "repeat": repeat, "case": c["id"]},
                             sem, budget, traces, mock, gateway=gateway,
                             shadow=shadow, max_tokens=300)
            o = parse_json(text); completion[c["id"]] = rel()
        return (o, 0, 0)
    results = await asyncio.gather(*[lane(c) for c in cases])
    return list(results), time.monotonic() - t0, {}, completion

def throughput_ci(per_s, comp_s, mk_s, per_b, comp_b, mk_b, seed=11, B=2000):
    rng = random.Random(seed)
    ws = sorted(set(p["warp"] for p in per_s))
    def thr(per, comp, sampled):
        suc = sum(sampled.count(p["warp"]) for p in per if p["strict"])
        span = max([comp[p["id"]] for p in per if p["warp"] in sampled] + [1])
        return suc / span
    ratios = []
    for _ in range(B):
        sampled = [rng.choice(ws) for _ in ws]
        tb = thr(per_b, comp_b, sampled)
        if tb > 0: ratios.append(thr(per_s, comp_s, sampled) / tb)
    ratios.sort()
    return [round(ratios[int(.025 * len(ratios))], 4),
            round(ratios[int(.975 * len(ratios))], 4)]

async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["gen", "mock", "run"], required=True)
    ap.add_argument("--budget-rmb", type=float, default=8.6)
    ap.add_argument("--dataset", default="experiments/api/v5_dataset.json")
    ap.add_argument("--out", default="experiments/api/v5_results.json")
    args = ap.parse_args()
    if args.mode == "gen":
        cases = make_dataset()
        with open(args.dataset, "w") as f:
            json.dump(cases, f, indent=1, ensure_ascii=False)
        print("cases", len(cases), "sha256",
              hashlib.sha256(open(args.dataset, "rb").read()).hexdigest())
        print(Counter(c["layer"] for c in cases),
              "evidence", sum(c["evidence_needed"] for c in cases))
        return
    mock = args.mode == "mock"
    cases = json.load(open(args.dataset))
    if mock: cases = cases[:64]
    budget, traces = Budget(args.budget_rmb), []
    sem = asyncio.Semaphore(16)
    rng = random.Random(555)
    out = dict(meta=dict(mock=mock, budget_cap=args.budget_rmb,
                         dataset_sha256=hashlib.sha256(
                             open(args.dataset, "rb").read()).hexdigest(),
                         layers=dict(Counter(c["layer"] for c in cases))))
    per_case, lane_recs = {}, []
    # probe (excluded): S on 5 warps
    probe_cases = [c for c in cases if c["warp"] < 5]
    start = len(traces)
    res, dt, extra, _ = await arm_shuffle(probe_cases, "real", sem, budget, traces,
                                          mock, repeat=-1, label="probe")
    prow, _ = summarize("probe", probe_cases, res, dt, traces, start, extra)
    out["probe"] = prow
    print("probe", prow, "spent", round(budget.spent, 4), flush=True)
    # ----- A -----
    A = {"per_repeat": []}
    reps = 2
    for rep in range(reps):
        arms = [("S", "real"), ("S_noshuffle", "none")]
        rng.shuffle(arms)
        row = {"repeat": rep, "order": [a for a, _ in arms]}
        for label, mode in arms:
            start = len(traces)
            res, dt, extra, lr = await arm_shuffle(cases, mode, sem, budget, traces,
                                                   mock, repeat=rep, label=label)
            row[label], per = summarize(label, cases, res, dt, traces, start, extra)
            per_case[f"A_{label}@{rep}"] = per; lane_recs += lr
            print(f"A rep{rep} {label} strict {row[label]['strict_rate']:.3f} "
                  f"cost {row[label]['cost_rmb']} spent {budget.spent:.3f}", flush=True)
        # D anchor via sched arm serial/no-compaction/no gateway = exp4 D shape
        start = len(traces)
        res, dt, extra, _ = await arm_sched(cases, sem, budget, traces, mock,
            repeat=rep, label="D", resident=1, compaction=False, coalesce=True,
            shadow=False, gateway=None)
        row["D"], per = summarize("D", cases, res, dt, traces, start, extra)
        per_case[f"A_D@{rep}"] = per
        print(f"A rep{rep} D strict {row['D']['strict_rate']:.3f} "
              f"cost {row['D']['cost_rmb']} spent {budget.spent:.3f}", flush=True)
        A["per_repeat"].append(row)
    # controls subset 240
    subset = cases[::2]
    for j, c in enumerate(subset): pass  # keep warp ids (cluster bootstrap)
    if budget.spent < 3.0:
        start = len(traces)
        res, dt, extra, lr = await arm_shuffle(subset, "placebo", sem, budget, traces,
                                               mock, repeat=0, label="placebo")
        A["placebo"], per = summarize("placebo", subset, res, dt, traces, start, extra)
        per_case["A_placebo"] = per; lane_recs += lr
        print("A placebo", A["placebo"]["strict_rate"], A["placebo"]["cost_rmb"],
              "spent", round(budget.spent, 3), flush=True)
        start = len(traces)
        res, dt, extra, _ = await arm_sc(subset, sem, budget, traces, mock)
        A["SC"], per = summarize("SC", subset, res, dt, traces, start, extra)
        per_case["A_SC"] = per
        print("A SC", A["SC"]["strict_rate"], A["SC"]["cost_rmb"],
              "spent", round(budget.spent, 3), flush=True)
    # conditional 3rd repeat
    if budget.spent <= 2.7 and not mock:
        rep = 2; row = {"repeat": rep, "order": ["S", "S_noshuffle"]}
        for label, mode in [("S", "real"), ("S_noshuffle", "none")]:
            start = len(traces)
            res, dt, extra, lr = await arm_shuffle(cases, mode, sem, budget, traces,
                                                   mock, repeat=rep, label=label)
            row[label], per = summarize(label, cases, res, dt, traces, start, extra)
            per_case[f"A_{label}@{rep}"] = per; lane_recs += lr
            print(f"A rep2 {label} strict {row[label]['strict_rate']:.3f} "
                  f"spent {budget.spent:.3f}", flush=True)
        A["per_repeat"].append(row); reps = 3
    out["A"] = A; out["A_spent"] = round(budget.spent, 4)
    with open(args.out, "w") as f:
        json.dump({**out, "per_case": per_case, "lane_records": lane_recs,
                   "traces": traces}, f, indent=1)
    print("A done spent", out["A_spent"], flush=True)
    if mock:
        print("mock ok"); return
    # ----- B -----
    B = {"per_repeat": []}
    comp_all = {}
    for rep in range(2):
        row = {"repeat": rep}
        order = [("D_B", dict(resident=1, compaction=False, coalesce=True, shadow=False)),
                 ("S_B", dict(resident=6, compaction=True, coalesce=True, shadow=True))]
        rng.shuffle(order); row["order"] = [a for a, _ in order]
        for label, kw in order:
            gw = Gateway()
            start = len(traces)
            res, dt, extra, comp = await arm_sched(cases, sem, budget, traces, mock,
                repeat=rep, label=label, gateway=gw, **kw)
            row[label], per = summarize(label, cases, res, dt, traces, start, extra)
            row[label]["gateway_429"] = gw.n429
            per_case[f"B_{label}@{rep}"] = per; comp_all[f"B_{label}@{rep}"] = comp
            print(f"B rep{rep} {label} strict {row[label]['strict_rate']:.3f} "
                  f"makespan {row[label]['makespan_s']} cost {row[label]['cost_rmb']} "
                  f"429 {gw.n429} spent {budget.spent:.3f}", flush=True)
        B["per_repeat"].append(row)
    # C 1 repeat
    gw = Gateway(); start = len(traces)
    res, dt, extra, comp = await arm_C(cases, sem, budget, traces, mock, gateway=gw)
    B["C"], per = summarize("C", cases, res, dt, traces, start, extra)
    B["C"]["gateway_429"] = gw.n429
    per_case["B_C@0"] = per; comp_all["B_C@0"] = comp
    print(f"B C strict {B['C']['strict_rate']:.3f} makespan {B['C']['makespan_s']} "
          f"cost {B['C']['cost_rmb']} 429 {gw.n429} spent {budget.spent:.3f}", flush=True)
    # ablations + sensitivities subset
    abl_defs = [("S_nosched", "sched", dict(resident=1, compaction=True, coalesce=True, shadow=True)),
                ("S_nocoal", "sched", dict(resident=6, compaction=True, coalesce=False, shadow=True)),
                ("S_nocomp", "sched", dict(resident=6, compaction=False, coalesce=True, shadow=True)),
                ("Dpar", "sched", dict(resident=6, compaction=False, coalesce=True, shadow=False))]
    B["ablations"] = {}
    for label, kind, kw in abl_defs:
        if budget.spent > 7.6:
            print("cut", label, "budget"); continue
        gw = Gateway(); start = len(traces)
        res, dt, extra, comp = await arm_sched(subset, sem, budget, traces, mock,
            repeat=0, label=label, gateway=gw, **kw)
        B["ablations"][label], per = summarize(label, subset, res, dt, traces, start, extra)
        B["ablations"][label]["gateway_429"] = gw.n429
        per_case[f"B_{label}"] = per; comp_all[f"B_{label}"] = comp
        print(f"B abl {label} strict {B['ablations'][label]['strict_rate']:.3f} "
              f"makespan {B['ablations'][label]['makespan_s']} spent {budget.spent:.3f}",
              flush=True)
    if budget.spent <= 7.6:
        gw = Gateway(); start = len(traces)
        res, dt, extra, comp = await arm_C(subset, sem, budget, traces, mock,
                                           label="Cplus", shadow=True, gateway=gw)
        B["Cplus"], per = summarize("Cplus", subset, res, dt, traces, start, extra)
        per_case["B_Cplus"] = per; comp_all["B_Cplus"] = comp
        print(f"B Cplus strict {B['Cplus']['strict_rate']:.3f} "
              f"makespan {B['Cplus']['makespan_s']} spent {budget.spent:.3f}", flush=True)
    out["B"] = B; out["total_spent"] = round(budget.spent, 4)
    out["completions"] = comp_all
    with open(args.out, "w") as f:
        json.dump({**out, "per_case": per_case, "lane_records": lane_recs,
                   "traces": traces}, f, indent=1)
    print("ALL done spent", out["total_spent"], "wall", rel())

if __name__ == "__main__":
    asyncio.run(main())
