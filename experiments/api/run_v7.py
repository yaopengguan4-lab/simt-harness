#!/usr/bin/env python3
"""Experiment 7: warp discipline (W) vs free debate (F) vs A3 vs R.
Prereg: docs/experiment-7-preregistration.md. Hard stop RMB 7.5 conservative.
Key via custom.deepseek surrogate only; never in files."""
import argparse, asyncio, copy, hashlib, json, math, os, random, re, sys, time
from collections import Counter, defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from run_pilot import Budget, build_request, http_call, parse_json, PRICE
from run_v3 import SCEN, DISTRACT, UNIFORM, run_mutation, case_text
from run_v4 import strict1, conf_of
from run_v6 import leak_audit, cluster_warps

WRAP = ["FAILED ", "Error in CI: ", "test failure: ", "[ci] ", "FAIL: ", ""]
SUFFIX = [" (retry 1)", " [shard 3]", " (seed 42)", " [worker-7]", "", " (rerun)"]
CAP = 900  # peer-info char cap, W digest and F peer list alike

def make_dataset(seed=20261225):
    rng = random.Random(seed)
    all_files = sorted({s[0] for s in SCEN} | {s[6] for s in SCEN})
    templates = [sorted(rng.sample(all_files, rng.randint(6, 8))) for _ in range(14)]
    plan = ([("adversarial", True)] * 176 + [("mutation", True)] * 200 +
            [("mutation", False)] * 72 + [("negative_control", True)] * 32 +
            [("negative_control", False)] * 32)
    cases = []
    for i, (layer, need_ev) in enumerate(plan):
        scen = SCEN[(i * 13 + 7) % len(SCEN)]
        a, b = rng.randint(40, 900), rng.randint(5, 60)
        err = rng.choice(WRAP) + (run_mutation(scen, a, b) or "AssertionError") + rng.choice(SUFFIX)
        f, sym, cat, code, _, note, symptom = scen
        if layer == "negative_control":
            f = f"src/unique7/module_{i}.py"; symptom = f"src/unique7/caller_{i}.py"; sym = f"handler_{i}"
            cand = sorted({f, symptom} | set(rng.sample(all_files, rng.randint(4, 6))))
        else:
            containing = [t for t in templates if f in t]
            if not containing:
                t = sorted({f, symptom} | set(rng.sample(all_files, 5)))
                templates.append(t); containing = [t]
            cand = list(rng.choice(containing))
        hist = "; ".join(rng.sample(DISTRACT, 3))
        history = (f"recent changes across {len(cand)} candidate modules; "
                   f"symptom surfaces via {symptom}; {symptom} changed recently too. "
                   f"{hist}. passed {rng.randint(8,14)}/14 before.")
        evidence = {}
        for p in cand:
            if p == f: evidence[p] = f"# {p}\n{code}\n# recent change: {note}\n"
            elif p == symptom: evidence[p] = f"# {p}\ndef dispatch(...):\n    # thin wrapper\n    ...\n"
            else: evidence[p] = f"# {p}\n# module unchanged recently\ndef helper(...):\n    ...\n"
        cases.append(dict(id=4000 + i, layer=layer, evidence_needed=need_ev,
            test=f"tests/test_case_{4000+i}.py::test_variant_{rng.randint(100,999)}",
            error=err, trace=f"tests/test_case.py -> {symptom}:dispatch -> (internal)",
            candidates=cand, history=history, truth_cat=cat, truth_file=f,
            truth_symbol=sym, evidence=evidence, warp=0, lane=0, sub=0))
    rng.shuffle(cases)
    for j, c in enumerate(cases): c["sub"] = j // 128
    # round-0 warps: input clustering inside each sub-batch
    wid = 0
    for sub in range(4):
        idx = [j for j, c in enumerate(cases) if c["sub"] == sub]
        sub_cases = [cases[j] for j in idx]
        for warp in cluster_warps(sub_cases, seed=99 + sub):
            for lane, k in enumerate(warp):
                cases[idx[k]]["warp"] = wid; cases[idx[k]]["lane"] = lane
            wid += 1
    return cases

# ---- regroup packing (frozen spec) ----
def pack_groups(members):
    """members: list of (case_id, key). Returns list of lists of case_ids, each <=32."""
    by_key = defaultdict(list)
    for cid, key in members: by_key[key].append(cid)
    warps, remainders = [], []
    for key in sorted(by_key, key=lambda k: (-len(by_key[k]), str(k))):
        ids = sorted(by_key[key])
        while len(ids) >= 32:
            warps.append(ids[:32]); ids = ids[32:]
        if len(ids) >= 8: warps.append(ids)
        elif ids: remainders.append(ids)
    cur = []
    for r in sorted(remainders, key=len, reverse=True):
        if len(cur) + len(r) > 32:
            warps.append(cur); cur = []
        cur += r
    if cur: warps.append(cur)
    return warps

def pair_rate(groups, truth):
    rates = []
    for g in groups:
        if len(g) < 2: continue
        files = [truth[i] for i in g]
        same = sum(n * (n - 1) // 2 for n in Counter(files).values())
        rates.append(same / (len(g) * (len(g) - 1) / 2))
    return round(sum(rates) / len(rates), 4) if rates else 0.0

def digest_v2(lanes, preds, exclude_ids):
    cats, files, syms, concl = Counter(), Counter(), Counter(), Counter()
    for c in lanes:
        if c["id"] in exclude_ids: continue
        o = preds.get(c["id"], {})
        if o.get("category"): cats[o["category"]] += 1
        if o.get("culprit_file"): files[o["culprit_file"]] += 1
        if o.get("culprit_symbol"): syms[o["culprit_symbol"]] += 1
        if o.get("culprit_file"):
            concl[f"{o['culprit_file']}:{o.get('culprit_symbol')}"] += 1
    minority = [f"{k}x{v}" for k, v in concl.most_common() if v <= 2][:6]
    s = (f"Warp digest (anonymized peer votes, may be wrong): category {dict(cats)}; "
         f"file {dict(files)}; symbol {dict(syms.most_common(8))}; "
         f"minority conclusions {minority}.")
    return s[:CAP]

def peer_list(lanes, preds, exclude_ids):
    parts = []
    for c in lanes:
        if c["id"] in exclude_ids: continue
        o = preds.get(c["id"], {})
        parts.append(f"peer: {o.get('category')}/{o.get('culprit_file')}/"
                     f"{o.get('culprit_symbol')} conf={o.get('confidence')}")
    return ("Peer conclusions (may be wrong): " + "; ".join(parts))[:CAP]

# ---- API with pre-flight reservation ----
class Runner:
    def __init__(self, budget, traces, mock):
        self.budget, self.traces, self.mock = budget, traces, mock
        self.sem = asyncio.Semaphore(16)
    async def call(self, prompt, arm, meta):
        est = (len(prompt) / 3.5 * PRICE["miss"] + 500 * PRICE["out"]) / 1e6
        if not self.mock and self.budget.spent + est > self.budget.cap:
            raise RuntimeError(f"PREFLIGHT refuse: spent {self.budget.spent:.3f} + est {est:.3f} > cap {self.budget.cap}")
        payload = build_request([{"role": "user", "content": prompt}], max_tokens=6000)
        async with self.sem:
            t0 = time.monotonic()
            if self.mock:
                await asyncio.sleep(0.002)
                ids = [int(x) for x in re.findall(r"\[item (\d+)\]", prompt)]
                cand = re.findall(r"Candidate files: ([^\n]+)", prompt)
                results = []
                for k, i in enumerate(ids):
                    files = [x.strip() for x in cand[k].split(",")] if k < len(cand) else ["src/billing/invoice.py"]
                    h = hashlib.md5(f"{i}-{arm}-{meta.get('round')}".encode()).hexdigest()
                    f = files[int(h[:4], 16) % len(files)]
                    results.append(dict(id=i, category="regression", culprit_file=f,
                        culprit_symbol="apply_discount", confidence=0.6,
                        needs_evidence=True, tool_path=f))
                content = json.dumps({"results": results})
                usage = {"prompt_tokens": int(len(prompt)/3.5), "completion_tokens": 60*len(ids),
                         "prompt_cache_hit_tokens": 0, "prompt_cache_miss_tokens": int(len(prompt)/3.5)}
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
                cost = await self.budget.charge(usage)
            self.traces.append(dict(arm=arm, latency=round(time.monotonic()-t0, 3),
                                    cost=cost, usage=usage, **meta))
            return content
    async def packed(self, lanes, instruction, arm, meta, peer_info=""):
        items = "\n\n".join(
            f"[item {c['id']}]\n{case_text(c)}" +
            (f"\nYour prior guess: {meta['prior'][c['id']].get('category')}/"
             f"{meta['prior'][c['id']].get('culprit_file')}/"
             f"{meta['prior'][c['id']].get('culprit_symbol')}" if meta.get("prior") else "") +
            (f"\nEvidence:\n{meta['evidence'][c['id']]}" if meta.get("evidence", {}).get(c["id"]) else "")
            for c in lanes)
        prompt = (UNIFORM + (f"\n\n{peer_info}\n" if peer_info else "") +
                  f"\n\n{instruction} Output ONLY {{\"results\": [{{\"id\": 0, ...same fields..., "
                  f"\"needs_evidence\": false}}, ...]}} one entry per item.\n\n" + items)
        meta2 = {k: v for k, v in meta.items() if k not in ("prior", "evidence")}
        meta2["case_ids"] = [c["id"] for c in lanes]
        text = await self.call(prompt, arm, meta2)
        return {r.get("id"): r for r in parse_json(text).get("results", []) if isinstance(r, dict)}

def validate(new, prior, lanes):
    """Carry-forward missing/invalid. Returns (preds, n_missing)."""
    out, missing = {}, 0
    for c in lanes:
        o = new.get(c["id"])
        if not o or not o.get("category") or not o.get("culprit_file"):
            missing += 1; out[c["id"]] = prior.get(c["id"], {})
        else:
            out[c["id"]] = o
    return out, missing

async def stage1(cases, runner):
    preds, missing = {}, 0
    warps = defaultdict(list)
    for c in cases: warps[c["warp"]].append(c)
    async def do_chunk(ch, w):
        return await runner.packed(ch, f"Classify all {len(ch)} items.", "stage1",
                                   {"round": 0, "warp": w})
    tasks, meta = [], []
    for w, lanes in sorted(warps.items()):
        for i in range(0, len(lanes), 8):
            tasks.append(do_chunk(lanes[i:i+8], w)); meta.append(lanes[i:i+8])
    for ch, o in zip(meta, await asyncio.gather(*tasks)):
        p, m = validate(o, {}, ch); preds.update(p); missing += m
    return preds, missing

def groups_for(arm, cases, preds, rnd, rng):
    """Returns list of groups (lists of cases) for a revise round."""
    by_id = {c["id"]: c for c in cases}
    groups = []
    for sub in range(4):
        sub_cases = [c for c in cases if c["sub"] == sub]
        if arm == "F":
            by_key = defaultdict(list)
            for c in sub_cases: by_key[preds.get(c["id"], {}).get("culprit_file")].append(c)
            groups += list(by_key.values())
        elif arm in ("W", "R") and rnd == 1:
            by_warp = defaultdict(list)
            for c in sub_cases: by_warp[c["warp"]].append(c)
            groups += list(by_warp.values())
        elif arm == "W":
            members = [(c["id"], preds.get(c["id"], {}).get("culprit_file")) for c in sub_cases]
            groups += [[by_id[i] for i in g] for g in pack_groups(members)]
        elif arm == "R":
            ids = [c["id"] for c in sub_cases]; rng.shuffle(ids)
            groups += [[by_id[i] for i in ids[k:k+32]] for k in range(0, len(ids), 32)]
        elif arm == "A3":
            by_warp = defaultdict(list)
            for c in sub_cases: by_warp[c["warp"]].append(c)
            groups += list(by_warp.values())
    return groups

async def run_arm(arm, cases, stage1_preds, runner, checkpoint):
    t0 = time.monotonic(); start = len(runner.traces)
    preds = copy.deepcopy(stage1_preds)
    rng = random.Random(777)
    rounds = [dict(round=0, strict=rate(cases, preds))]
    lane_recs, flips = [], []
    for rnd in (1, 2):
        groups = groups_for(arm, cases, preds, rnd, rng)
        truth = {c["id"]: c["truth_file"] for c in cases}
        pr = pair_rate([[c["id"] for c in g] for g in groups], truth)
        single = sum(len(g) for g in groups
                     if len({preds.get(c["id"], {}).get("culprit_file") for c in g}) == 1) / len(cases)
        tasks, metas = [], []
        for gi, g in enumerate(groups):
            for i in range(0, len(g), 8):
                ch = g[i:i+8]; excl = {c["id"] for c in ch}
                if arm in ("W", "R"): info = digest_v2(g, preds, excl)
                elif arm == "F": info = peer_list(g, preds, excl)
                else: info = ""
                ev = {}
                if rnd == 1:
                    for c in ch:
                        o = preds.get(c["id"], {})
                        if o.get("needs_evidence") and o.get("tool_path") in c["evidence"]:
                            ev[c["id"]] = c["evidence"][o["tool_path"]]
                tasks.append(runner.packed(ch, "Revise these items.", arm,
                    {"round": rnd, "group": gi, "prior": preds, "evidence": ev}, info))
                metas.append(ch)
        new_all, missing = {}, 0
        for ch, o in zip(metas, await asyncio.gather(*tasks)):
            p, m = validate(o, preds, ch); new_all.update(p); missing += m
        # flips + lane records
        fl = Counter()
        for c in cases:
            a, b = strict1(c, preds.get(c["id"], {})), strict1(c, new_all.get(c["id"], {}))
            fl[f"{int(a)}->{int(b)}"] += 1
            lane_recs.append(dict(case_id=c["id"], arm=arm, round=rnd, warp0=c["warp"],
                layer=c["layer"], strict_before=a, strict_after=b,
                pred_file=new_all.get(c["id"], {}).get("culprit_file")))
        flips.append(dict(round=rnd, **fl))
        preds = new_all
        rounds.append(dict(round=rnd, strict=rate(cases, preds), pair_rate=pr,
                           single_key_frac=round(single, 3), missing=missing,
                           n_groups=len(groups)))
        checkpoint()
        print(arm, "round", rnd, rounds[-1], "spent", round(runner.budget.spent, 3), flush=True)
    tr = runner.traces[start:]
    cost = sum(t["cost"] for t in tr)
    primary = [c for c in cases if c["layer"] != "negative_control"]
    row = dict(makespan_s=round(time.monotonic()-t0, 1), requests=len(tr),
               cost_rmb=round(cost, 4), strict_rate=rate(cases, preds),
               strict_primary=rate(primary, preds),
               strict_cost_per_success=round(cost / max(sum(strict1(c, preds.get(c["id"], {})) for c in primary), 1), 5),
               rounds=rounds, flips=flips,
               slices={l: rate([c for c in cases if c["layer"] == l], preds)
                       for l in sorted(set(c["layer"] for c in cases))})
    per = [dict(id=c["id"], warp=c["warp"], layer=c["layer"],
                strict=strict1(c, preds.get(c["id"], {}))) for c in cases]
    return row, per, preds, lane_recs

def rate(cases, preds):
    return round(sum(strict1(c, preds.get(c["id"], {})) for c in cases) / len(cases), 4)

def boot(per_a, per_b, seed=7, B=4000):
    rng = random.Random(seed)
    ws = sorted(set(p["warp"] for p in per_a if p["layer"] != "negative_control"))
    def by(per):
        d = defaultdict(list)
        for p in per:
            if p["layer"] != "negative_control": d[p["warp"]].append(p["strict"])
        return d
    A, Bm = by(per_a), by(per_b); deltas = []
    for _ in range(B):
        s = [rng.choice(ws) for _ in ws]
        a = [x for w in s for x in A[w]]; b = [x for w in s for x in Bm[w]]
        deltas.append((sum(a)/len(a) - sum(b)/len(b)) * 100)
    deltas.sort()
    return [round(deltas[int(.025*B)], 2), round(deltas[int(.975*B)], 2)]

def unit_tests():
    members = [(i, f"f{i//10}") for i in range(100)] + [(100+i, "big") for i in range(50)]
    gs = pack_groups(members)
    assert sorted(i for g in gs for i in g) == list(range(150))
    assert all(len(g) <= 32 for g in gs)
    assert pack_groups(members) == gs
    lanes = [dict(id=i) for i in range(4)]
    preds = {i: dict(category="regression", culprit_file="a.py", culprit_symbol="s1") for i in range(3)}
    preds[3] = dict(category="timeout", culprit_file="b.py", culprit_symbol="s2")
    d = digest_v2(lanes, preds, {0})
    assert "b.py:s2" in d and len(d) <= CAP
    out, m = validate({0: dict(category="x", culprit_file="a.py")}, preds, lanes)
    assert m == 3 and out[1] == preds[1]
    print("unit tests ok")

async def balance():
    import urllib.request
    req = urllib.request.Request("https://api.deepseek.com/user/balance")
    sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
    from dynamic_credentials import add_surrogate_to_request
    add_surrogate_to_request(req, "custom.deepseek", allowed_hosts=["api.deepseek.com"])
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a): raise RuntimeError("redirect refused")
    with urllib.request.build_opener(NoRedirect()).open(req, timeout=30) as r:
        print(r.read().decode())

async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["gen", "mock", "run", "balance"], required=True)
    ap.add_argument("--budget-rmb", type=float, default=7.5)
    ap.add_argument("--dataset", default="experiments/api/v7_dataset.json")
    ap.add_argument("--out", default="experiments/api/v7_results.json")
    args = ap.parse_args()
    if args.mode == "balance": await balance(); return
    unit_tests()
    if args.mode == "gen":
        cases = make_dataset()
        json.dump(cases, open(args.dataset, "w"), indent=1, ensure_ascii=False)
        print("cases", len(cases), "sha256", hashlib.sha256(open(args.dataset, "rb").read()).hexdigest())
        print("audit", json.dumps(leak_audit(cases)))
        print("layers", Counter(c["layer"] for c in cases))
        return
    mock = args.mode == "mock"
    cases = json.load(open(args.dataset))
    if mock: cases = [c for c in cases if c["sub"] == 0]
    audit = leak_audit(cases); print("audit", json.dumps(audit), flush=True)
    cs = audit["candidate_sets"]
    if cs["mean_truths_per_group"] < 2 or cs["mean_majority_share"] > 0.8:
        print("LEAK AUDIT FAIL - abort"); return
    budget, traces = Budget(args.budget_rmb), []
    runner = Runner(budget, traces, mock)
    out = dict(meta=dict(mock=mock, budget_cap=args.budget_rmb,
        dataset_sha256=hashlib.sha256(open(args.dataset, "rb").read()).hexdigest(),
        layers=dict(Counter(c["layer"] for c in cases))), audit=audit, arms={}, per_case={})
    def checkpoint():
        out["spent_conservative"] = round(budget.spent, 4)
        out["traces"] = traces
        json.dump(out, open(args.out, "w"), indent=1)
    # PROBE = shared stage-1
    s1, missing = await stage1(cases, runner)
    truth = {c["id"]: c["truth_file"] for c in cases}
    probe_groups = []
    for sub in sorted(set(c["sub"] for c in cases)):
        members = [(c["id"], s1.get(c["id"], {}).get("culprit_file"))
                   for c in cases if c["sub"] == sub]
        probe_groups += pack_groups(members)
    pr = pair_rate(probe_groups, truth)
    # permutation baseline
    rng = random.Random(42); perm = []
    keys = [s1.get(c["id"], {}).get("culprit_file") for c in cases]
    for _ in range(200):
        rng.shuffle(keys); gs = []
        for sub in sorted(set(c["sub"] for c in cases)):
            members = [(c["id"], keys[i]) for i, c in enumerate(cases) if c["sub"] == sub]
            gs += pack_groups(members)
        perm.append(pair_rate(gs, truth))
    out["probe"] = dict(pair_rate=pr, perm_mean=round(sum(perm)/len(perm), 4),
        stage1_strict=rate(cases, s1),
        stage1_primary=rate([c for c in cases if c["layer"] != "negative_control"], s1),
        missing=missing, spent=round(budget.spent, 4),
        anchors=dict(input=0.175, oracle=0.268))
    checkpoint()
    print("PROBE", out["probe"], flush=True)
    if not mock and pr <= 0.175:
        out["verdict"] = "PROBE FAIL premise dead - sealed, full run not executed"
        checkpoint(); print(out["verdict"]); return
    lane_all = []
    for arm in ["W", "F", "A3", "R"]:
        if arm == "R" and not mock and budget.spent > 5.8:
            out["arms"]["R"] = dict(cut=True, reason=f"budget spent {budget.spent:.2f}")
            print("R cut for budget"); continue
        row, per, preds, lr = await run_arm(arm, cases, s1, runner, checkpoint)
        out["arms"][arm] = row; out["per_case"][arm] = per; lane_all += lr
        if arm == "W": w_preds = preds
        checkpoint()
    # E vote-only from W final groups
    if "W" in out["per_case"]:
        groups = groups_for("W", cases, w_preds, 2, random.Random(1))
        e_preds = {}
        for g in groups:
            vote = {}
            for field in ["category", "culprit_file", "culprit_symbol"]:
                vote[field] = Counter(w_preds.get(c["id"], {}).get(field) for c in g).most_common(1)[0][0]
            for c in g: e_preds[c["id"]] = vote
        primary = [c for c in cases if c["layer"] != "negative_control"]
        out["arms"]["E_vote"] = dict(strict_rate=rate(cases, e_preds),
                                     strict_primary=rate(primary, e_preds), cost_rmb=0)
    if all(a in out["per_case"] for a in ["W", "F", "A3"]):
        def delta(a, b):
            pa = [p for p in out["per_case"][a] if p["layer"] != "negative_control"]
            pb = [p for p in out["per_case"][b] if p["layer"] != "negative_control"]
            return round((sum(p["strict"] for p in pa)/len(pa) -
                          sum(p["strict"] for p in pb)/len(pb)) * 100, 2)
        out["primary"] = dict(
            W_minus_F_pp=delta("W", "F"), W_F_ci_pp=boot(out["per_case"]["W"], out["per_case"]["F"]),
            W_minus_A3_pp=delta("W", "A3"), W_A3_ci_pp=boot(out["per_case"]["W"], out["per_case"]["A3"]),
            cost_ratio_W_F=round(out["arms"]["W"]["cost_rmb"] / max(out["arms"]["F"]["cost_rmb"], 1e-9), 3))
        if "R" in out["per_case"]:
            out["primary"]["W_minus_R_pp"] = delta("W", "R")
        p = out["primary"]
        if p["W_minus_F_pp"] <= 0:
            out["verdict"] = "SEALED: W<=F, discipline is a constraint, endgame clause applies"
        elif p["W_F_ci_pp"][0] > 0 and p["cost_ratio_W_F"] <= 1.05:
            out["verdict"] = "SUCCESS (scoped): warp discipline beat free debate at equal cost"
        else:
            out["verdict"] = "UNDECIDED: W>F point but CI/cost gate not passed, no top-up"
    out["lane_recs"] = lane_all
    checkpoint()
    print("PRIMARY", out.get("primary"), "VERDICT", out.get("verdict"),
          "spent", round(budget.spent, 3))

if __name__ == "__main__":
    asyncio.run(main())
