#!/usr/bin/env python3
"""Experiment 6: de-oracle shuffle. Prereg: docs/experiment-6-preregistration.md"""
import argparse, asyncio, copy, hashlib, json, math, os, random, re, sys
from collections import Counter, defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from run_pilot import Budget
from run_v3 import SCEN, DISTRACT, run_mutation
from run_v5 import arm_shuffle, summarize, packed_call

WRAP = ["FAILED ", "Error in CI: ", "test failure: ", "[ci] ", "FAIL: ", ""]
SUFFIX = [" (retry 1)", " [shard 3]", " (seed 42)", " [worker-7]", "", " (rerun)"]

def make_dataset(n=480, seed=20261224):
    rng = random.Random(seed)
    all_files = sorted({s[0] for s in SCEN} | {s[6] for s in SCEN})
    # candidate templates: 28 sets of 4-6 files
    templates = []
    for _ in range(14):
        templates.append(sorted(rng.sample(all_files, rng.randint(5, 7))))
    plan = ([("adversarial", True)] * 160 + [("mutation", True)] * 160 +
            [("mutation", False)] * 80 + [("negative_control", True)] * 40 +
            [("negative_control", False)] * 40)
    cases = []
    for i, (layer, need_ev) in enumerate(plan):
        scen = SCEN[(i * 7 + 3) % len(SCEN)]
        a, b = rng.randint(40, 900), rng.randint(5, 60)
        err = run_mutation(scen, a, b) or "AssertionError: mutated behavior"
        err = rng.choice(WRAP) + err + rng.choice(SUFFIX)
        f, sym, cat, code, _, note, symptom = scen
        if layer == "negative_control":
            f = f"src/unique6/module_{i}.py"; symptom = f"src/unique6/caller_{i}.py"
            sym = f"handler_{i}"
            cand = sorted({f, symptom} | set(rng.sample(all_files, rng.randint(2, 4))))
        else:
            containing = [t for t in templates if f in t]
            if not containing:
                t = sorted({f, symptom} | set(rng.sample(all_files, 3)))
                templates.append(t); containing = [t]
            cand = list(rng.choice(containing))
        trace = f"tests/test_case.py -> {symptom}:dispatch -> (internal)"
        hist = "; ".join(rng.sample(DISTRACT, 2))
        history = (f"recent changes across {len(cand)} candidate modules; "
                   f"symptom surfaces via {symptom}. {hist}. "
                   f"passed {rng.randint(8,14)}/14 before.")
        evidence = {}
        for p in cand:
            if p == f:
                evidence[p] = f"# {p}\n{code}\n# recent change: {note}\n"
            elif p == symptom:
                evidence[p] = f"# {p}\ndef dispatch(...):\n    # thin wrapper\n    ...\n"
            else:
                evidence[p] = f"# {p}\n# module unchanged recently\ndef helper(...):\n    ...\n"
        cases.append(dict(id=3000 + i, layer=layer, evidence_needed=need_ev,
            test=f"tests/test_case_{3000+i}.py::test_variant_{rng.randint(100,999)}",
            error=err, trace=trace, candidates=cand, history=history,
            truth_cat=cat, truth_file=f, truth_symbol=sym, evidence=evidence,
            warp=0, lane=0))
    rng.shuffle(cases)
    return cases

def leak_audit(cases):
    by_set = defaultdict(Counter); by_err = defaultdict(Counter)
    for c in cases:
        if c["layer"] == "negative_control": continue
        by_set[tuple(c["candidates"])][c["truth_file"]] += 1
        norm = re.sub(r"\d+", "#", c["error"].lower())
        norm = re.sub(r"[^a-z# ]", " ", norm)
        by_err[" ".join(norm.split()[:6])][c["truth_file"]] += 1
    def stats(d):
        shares = [max(v.values()) / sum(v.values()) for v in d.values() if sum(v.values()) >= 3]
        return dict(groups=len(d),
                    mean_truths_per_group=round(sum(len(v) for v in d.values()) / max(len(d),1), 2),
                    mean_majority_share=round(sum(shares)/max(len(shares),1), 3))
    return dict(candidate_sets=stats(by_set), error_templates=stats(by_err))

# ---- TF-IDF greedy clustering (whitelist features only) ----
def tokens(c):
    text = c["error"] + " " + c["trace"] + " " + c["history"]
    text = re.sub(r"\d+", "#", text.lower())
    toks = re.findall(r"[a-z_#]+", text)
    toks += [t for p in c["candidates"] for t in re.split(r"[/_.]", p) if t]
    return toks + [toks[i] + " " + toks[i+1] for i in range(len(toks)-1)]

def cluster_warps(cases, seed=99):
    docs = [Counter(tokens(c)) for c in cases]
    df = Counter()
    for d in docs:
        for t in d: df[t] += 1
    N = len(cases)
    vecs = []
    for d in docs:
        v = {t: (1 + math.log(n)) * math.log(N / df[t]) for t, n in d.items()}
        norm = math.sqrt(sum(x*x for x in v.values())) or 1
        vecs.append({t: x / norm for t, x in v.items()})
    def cos(i, j):
        a, b = vecs[i], vecs[j]
        if len(a) > len(b): a, b = b, a
        return sum(x * b.get(t, 0) for t, x in a.items())
    rng = random.Random(seed)
    remaining = set(range(N)); warps = []
    while remaining:
        seed_i = rng.choice(sorted(remaining))
        ranked = sorted(remaining, key=lambda j: -cos(seed_i, j))
        warp = ranked[:32]
        warps.append(warp); remaining -= set(warp)
    return warps

def assign(cases, warps):
    out = copy.deepcopy(cases)
    for wi, warp in enumerate(warps):
        for lane, idx in enumerate(warp):
            out[idx]["warp"] = wi; out[idx]["lane"] = lane
    return out

def purity(cases):
    warps = defaultdict(list)
    for c in cases: warps[c["warp"]].append(c["truth_file"])
    purs, pairs = [], []
    for files in warps.values():
        purs.append(Counter(files).most_common(1)[0][1] / len(files))
        same = sum(n*(n-1)//2 for n in Counter(files).values())
        pairs.append(same / (len(files)*(len(files)-1)//2))
    return dict(purity=round(sum(purs)/len(purs), 3),
                pair_rate=round(sum(pairs)/len(pairs), 3), n_warps=len(warps))

def boot_delta(per_s, per_ns, seed=7, B=4000):
    # per_*: list of per-case dicts pooled across repeats, warp = input warp
    rng = random.Random(seed)
    ws = sorted(set(p["warp"] for p in per_s))
    by_s = defaultdict(list); by_ns = defaultdict(list)
    for p in per_s: by_s[p["warp"]].append(p["strict"])
    for p in per_ns: by_ns[p["warp"]].append(p["strict"])
    deltas = []
    for _ in range(B):
        sampled = [rng.choice(ws) for _ in ws]
        s = [x for w in sampled for x in by_s[w]]
        ns = [x for w in sampled for x in by_ns[w]]
        deltas.append(sum(s)/len(s) - sum(ns)/len(ns))
    deltas.sort()
    return [round(deltas[int(.025*B)]*100, 2), round(deltas[int(.975*B)]*100, 2)]

async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["gen", "mock", "run"], required=True)
    ap.add_argument("--budget-rmb", type=float, default=4.2)
    ap.add_argument("--dataset", default="experiments/api/v6_dataset.json")
    ap.add_argument("--out", default="experiments/api/v6_results.json")
    args = ap.parse_args()
    if args.mode == "gen":
        cases = make_dataset()
        with open(args.dataset, "w") as fh:
            json.dump(cases, fh, indent=1, ensure_ascii=False)
        print("cases", len(cases), "sha256",
              hashlib.sha256(open(args.dataset, "rb").read()).hexdigest())
        print("audit", json.dumps(leak_audit(cases)))
        for name, warps in formations(cases).items():
            print(name, purity(assign(cases, warps)))
        return
    mock = args.mode == "mock"
    cases = json.load(open(args.dataset))
    audit = leak_audit(cases)
    print("audit", json.dumps(audit), flush=True)
    cs = audit["candidate_sets"]
    if cs["mean_truths_per_group"] < 2 or cs["mean_majority_share"] > 0.8:
        print("LEAK AUDIT FAIL - abort"); return
    forms = formations(cases)
    budget, traces = Budget(args.budget_rmb), []
    sem = asyncio.Semaphore(16)
    out = dict(meta=dict(mock=mock, budget_cap=args.budget_rmb,
        dataset_sha256=hashlib.sha256(open(args.dataset,"rb").read()).hexdigest(),
        layers=dict(Counter(c["layer"] for c in cases))),
        audit=audit, purity={k: purity(assign(cases, v)) for k, v in forms.items()},
        arms={}, per_case={})
    def checkpoint():
        out["spent_conservative"] = round(budget.spent, 4)
        with open(args.out, "w") as fh: json.dump(out, fh, indent=1)
    async def run_arm(label, form, mode, rep):
        cs_ = assign(cases, forms[form])
        if mock: cs_ = [c for c in cs_ if c["warp"] < 2]
        start = len(traces)
        res, dt, extra, lr = await arm_shuffle(cs_, mode, sem, budget, traces,
                                               mock, repeat=rep, label=label)
        row, per = summarize(label, cs_, res, dt, traces, start, extra)
        out["arms"][f"{label}@{rep}"] = row
        out["per_case"][f"{label}@{rep}"] = per
        checkpoint()
        print(label, rep, "strict", row["strict_rate"], "cost", row["cost_rmb"],
              "spent", round(budget.spent, 3), flush=True)
        return row
    rng = random.Random(666)
    for rep in range(2):
        arms = [("S-in", "input", "real"), ("NS-in", "input", "none")]
        rng.shuffle(arms)
        for label, form, mode in arms:
            await run_arm(label, form, mode, rep)
    await run_arm("S-rand", "random", "real", 0)
    if budget.spent < 3.4:
        await run_arm("NS-rand", "random", "none", 0)
    if budget.spent < 3.4:
        await run_arm("S-truth", "truth", "real", 0)
    # copyable control subset
    if not mock and budget.spent < 3.5:
        cs_ = assign(cases, forms["input"])
        subset = [c for c in cs_ if c["warp"] < 8]
        start = len(traces); by_all = {}
        for w in range(8):
            lanes = [c for c in subset if c["warp"] == w]
            for i in range(0, len(lanes), 8):
                by_all.update(await packed_call(lanes[i:i+8], "Classify all items.",
                    "copyable", {"stage": 1, "warp": w}, sem, budget, traces, mock))
        groups = defaultdict(list)
        for c in subset: groups[by_all.get(c["id"], {}).get("culprit_file")].append(c)
        results = []
        for c in subset:
            o = dict(by_all.get(c["id"], {}))
            g = groups[o.get("culprit_file")]
            if len(g) >= 3:
                o["culprit_symbol"] = Counter(
                    by_all.get(x["id"], {}).get("culprit_symbol") for x in g).most_common(1)[0][0]
            results.append((o, 0, 0))
        import time as _t
        row, per = summarize("copyable", subset, results, 0, traces, start, {})
        out["arms"]["copyable@0"] = row; out["per_case"]["copyable@0"] = per
        checkpoint(); print("copyable strict", row["strict_rate"], "spent",
                            round(budget.spent, 3), flush=True)
    # primary delta
    per_s = out["per_case"]["S-in@0"] + out["per_case"]["S-in@1"]
    per_ns = out["per_case"]["NS-in@0"] + out["per_case"]["NS-in@1"]
    d = (sum(p["strict"] for p in per_s)/len(per_s) -
         sum(p["strict"] for p in per_ns)/len(per_ns)) * 100
    out["primary"] = dict(delta_pp=round(d, 2), ci_pp=boot_delta(per_s, per_ns),
        cost_ratio=round((out["arms"]["S-in@0"]["cost_rmb"]+out["arms"]["S-in@1"]["cost_rmb"]) /
                         (out["arms"]["NS-in@0"]["cost_rmb"]+out["arms"]["NS-in@1"]["cost_rmb"] or 1), 3))
    out["traces"] = traces
    checkpoint()
    print("PRIMARY", out["primary"], "spent", round(budget.spent, 3))

def formations(cases):
    rng = random.Random(1234)
    idx = list(range(len(cases))); rng.shuffle(idx)
    random_warps = [idx[i:i+32] for i in range(0, len(idx), 32)]
    truth_idx = sorted(range(len(cases)), key=lambda i: cases[i]["truth_file"])
    truth_warps = [truth_idx[i:i+32] for i in range(0, len(truth_idx), 32)]
    return dict(input=cluster_warps(cases), random=random_warps, truth=truth_warps)

if __name__ == "__main__":
    asyncio.run(main())
