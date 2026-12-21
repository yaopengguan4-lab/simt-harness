#!/usr/bin/env python3
"""Exp9 kernel compilation vs packed32. Hard stop RMB2.0 conservative.
Key via custom.deepseek surrogate only, never in files.
K: model reads doc + 64 labeled dev, writes judge(item) code, <=3 debug
rounds on dev only, sandbox-executes on 960 test lanes, None -> packed
fallback. D: packed32 zero-shot on same test items (exp8 probe arm)."""
import argparse, ast, asyncio, hashlib, json, os, random, re, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from run_pilot import Budget, build_request, http_call, parse_json, PRICE
from run_v8_probe import TOPICS, LEVELS, BOILER

HERE = os.path.dirname(os.path.abspath(__file__))

def make(n=1024):
    """Exp8 probe generator extended to n items + structured fields.
    Sections identical to probe (same seed); truth logic unchanged."""
    rng = random.Random(20261221)
    sections = []
    for ti, (topic, item, unit) in enumerate(TOPICS):
        base = rng.choice([200,300,400,500,600,800,1000,1200,1500,2000,2500,3000])
        for li in range(2):
            level = LEVELS[(ti+li) % 4] if li == 0 else LEVELS[(ti+2) % 4]
            limit = int(base * (1.0 if li == 0 else rng.choice([1.3,1.5,1.8,2.0])))
            exc = rng.choice(["client-facing travel","approved project work",
                              "quarter-end closing","emergency operations",
                              "regulatory deadline","executive-sponsored event"])
            sections.append(dict(sec=f"S{len(sections)+1:02d}", topic=topic, item=item,
                                 level=level, limit=limit, exc=exc))
    doc_parts = ["COMPANY EXPENSE POLICY HANDBOOK (synthetic, for audit classification)\n"
                 "For each claim decide exactly one category: compliant (within limit), "
                 "violation (over limit without qualifying approval), conditional "
                 "(over limit but covered by the section exception with prior approval). "
                 "Cite the governing section id. Grade aliases: associate=junior staff, "
                 "specialist=senior staff, team lead=manager, VP=director. USD claims convert at 7.2 CNY/USD.\n"]
    for s in sections:
        doc_parts.append(
          f"\n[{s['sec']}] {s['topic'].title()} — {s['level']}. The reimbursable limit for "
          f"{s['item']} expenses incurred by {s['level']} is {s['limit']} CNY per claim. "
          f"Amounts above {s['limit']} CNY are a violation unless the expense arises from "
          f"{s['exc']} AND prior written approval was obtained, in which case it is "
          f"conditional. Amounts at or below the limit are compliant regardless of approval. "
          + BOILER * 2)
    doc = "\n".join(doc_parts)
    templates = [
      "{lvl} submitted a {item} claim of {amt} CNY{appr}.",
      "Expense report: {lvl}, {item}, {amt} CNY{appr}.",
      "A {lvl} employee asks reimbursement of {amt} CNY for {item}{appr}.",
      "Claim filed by {lvl} for {item} totalling {amt} CNY{appr}.",
    ]
    items = []
    for i in range(n):
        s = sections[i % 48] if i < n - 64 else rng.choice(sections)
        r = rng.random(); prior = int(s["limit"] * rng.choice([0,0.4,0.9,1.3,1.7,1.95]))
        if r < 0.4:
            amt = max(10, int(min(s["limit"], s["limit"]*2-prior) * rng.choice([0.6,0.85,0.97,1.0])))
            cat = "compliant"; appr = ""
        elif r < 0.75:
            amt = int(s["limit"] * rng.choice([0.7,0.9,1.03,1.1,1.3])); cat = "violation"; appr = ""
            if prior + amt <= s["limit"]*2 and amt <= s["limit"]: amt = int(s["limit"]*1.07)
            if rng.random() < 0.4: appr = f", mentioning {s['exc']} but without prior approval"
            elif rng.random() < 0.3: appr = ", with prior written approval for a different project"
        else:
            amt = int(s["limit"] * rng.choice([0.85,1.05,1.25])); cat = "conditional"
            if prior + amt <= s["limit"]*2 and amt <= s["limit"]: prior = int(s["limit"]*1.8)
            appr = f", arising from {s['exc']} with prior written approval"
        alias = {"junior staff":"associate","senior staff":"specialist",
                 "manager":"team lead","director":"VP"}[s["level"]]
        if rng.random() < 0.35:
            disp_amt, currency = round(amt/7.2), "USD"
            text = rng.choice(templates).format(lvl=alias, item=s["item"], amt=disp_amt, appr=appr).replace("CNY","USD")
        else:
            disp_amt, currency = amt, "CNY"
            text = rng.choice(templates).format(lvl=alias, item=s["item"], amt=amt, appr=appr)
        text += f" Prior approved claims this month in this category: {prior} CNY."
        items.append(dict(id=i, text=text, level=alias, expense=s["item"],
                          amount=disp_amt, currency=currency, prior_cny=prior,
                          note=appr.strip(", ").strip(),
                          truth_cat=cat, truth_sec=s["sec"]))
    rng.shuffle(items)
    for j, it in enumerate(items): it["id"] = j
    return doc, sections, items

# ---------- sandbox for generated kernel code ----------
ALLOWED_IMPORTS = {"re", "json", "math"}
BANNED_NAMES = {"open","eval","exec","compile","__import__","input","globals","locals","vars","getattr","setattr"}

def validate_code(code):
    tree = ast.parse(code)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                if a.name.split(".")[0] not in ALLOWED_IMPORTS:
                    raise ValueError(f"banned import {a.name}")
        elif isinstance(node, ast.ImportFrom):
            if (node.module or "").split(".")[0] not in ALLOWED_IMPORTS:
                raise ValueError(f"banned import {node.module}")
        elif isinstance(node, ast.Name) and node.id in BANNED_NAMES:
            raise ValueError(f"banned name {node.id}")
        elif isinstance(node, ast.Attribute) and node.attr.startswith("__"):
            raise ValueError(f"banned attribute {node.attr}")
    if not any(isinstance(n, ast.FunctionDef) and n.name == "judge" for n in tree.body):
        raise ValueError("no top-level judge function")

SANDBOX_HARNESS = """
import json, sys, resource
resource.setrlimit(resource.RLIMIT_CPU, (5, 5))
resource.setrlimit(resource.RLIMIT_AS, (512*1024*1024, 512*1024*1024))
code = sys.stdin.read()
payload = json.loads(code)
_real_import = __builtins__["__import__"] if isinstance(__builtins__, dict) else __builtins__.__import__
def _limited_import(name, *a, **kw):
    if name.split(".")[0] not in ("re", "json", "math"):
        raise ImportError(name)
    return _real_import(name, *a, **kw)
g = {"__builtins__": {k: __builtins__[k] if isinstance(__builtins__, dict) else getattr(__builtins__, k)
     for k in ["abs","all","any","bool","dict","enumerate","float","int","len","list","max","min",
               "range","round","set","sorted","str","sum","tuple","zip","isinstance","print"]}}
g["__builtins__"]["__import__"] = _limited_import
exec(compile(payload["code"], "<kernel>", "exec"), g)
out = []
for it in payload["items"]:
    try:
        r = g["judge"](it)
    except Exception as e:
        r = {"error": type(e).__name__}
    out.append(r)
sys.stdout.write(json.dumps(out))
"""

def run_kernel(code, items, timeout=15):
    """Execute generated judge() in isolated subprocess. Returns list of
    dict|None|{'error':...} aligned with items."""
    validate_code(code)
    public = [{k: it[k] for k in ("id","text","level","expense","amount","currency","prior_cny","note")}
              for it in items]
    payload = json.dumps({"code": code, "items": public})
    env = {"PATH": "/usr/bin:/bin", "PYTHONHASHSEED": "0"}
    p = subprocess.run([sys.executable, "-I", "-c", SANDBOX_HARNESS],
                       input=payload, capture_output=True, text=True,
                       timeout=timeout, cwd="/tmp", env=env)
    if p.returncode != 0:
        raise RuntimeError(f"sandbox failed rc={p.returncode}: {p.stderr[-500:]}")
    return json.loads(p.stdout)

# ---------- API runner ----------
class Runner:
    def __init__(self, budget, traces, mock):
        self.budget, self.traces, self.mock = budget, traces, mock
        self.sem = asyncio.Semaphore(8)
    async def call(self, prompt, arm, meta, max_tokens):
        est = (len(prompt)/3.5*PRICE["miss"] + max_tokens*PRICE["out"])/1e6
        if not self.mock and self.budget.spent + est > self.budget.cap:
            raise RuntimeError(f"PREFLIGHT refuse spent {self.budget.spent:.3f}+est {est:.3f}")
        payload = build_request([{"role":"user","content":prompt}], max_tokens=max_tokens)
        async with self.sem:
            t0 = time.monotonic()
            if self.mock:
                await asyncio.sleep(0.002)
                if arm.startswith("compile"):
                    content = json.dumps({"code": "def judge(item):\n    return None\n"})
                else:
                    ids = [int(x) for x in re.findall(r"\[item (\d+)\]", prompt)]
                    content = json.dumps({"results":[dict(id=i,category="compliant",section="S01") for i in ids]})
                usage = {"prompt_tokens":int(len(prompt)/3.5),"completion_tokens":50,
                         "prompt_cache_hit_tokens":0,"prompt_cache_miss_tokens":int(len(prompt)/3.5)}
                cost = 0.0
            else:
                for a in range(3):
                    try:
                        resp = await asyncio.to_thread(http_call, payload, True); break
                    except Exception:
                        if a == 2: raise
                        await asyncio.sleep(2*(a+1))
                content = resp["choices"][0]["message"]["content"]; usage = resp.get("usage", {})
                cost = await self.budget.charge(usage)
            self.traces.append(dict(arm=arm, latency=round(time.monotonic()-t0,3),
                                    cost=cost, usage=usage, **meta))
            return content

async def packed(runner, doc, items, arm):
    groups = [items[i:i+32] for i in range(0, len(items), 32)]
    async def do(g, gi):
        listing = "\n".join(f"[item {it['id']}] {it['text']}" for it in g)
        prompt = (doc + f"\n\nClassify all {len(g)} claims below. Output ONLY a json object "
                  f"{{\"results\":[{{\"id\":0,\"category\":\"compliant|violation|conditional\","
                  f"\"section\":\"S00\"}}]}} one entry per item, ids exactly as given.\n\n" + listing)
        text = await runner.call(prompt, arm, {"group":gi,"n":len(g)}, max_tokens=120*len(g)+200)
        return {r.get("id"): r for r in parse_json(text).get("results", []) if isinstance(r, dict)}
    t0 = time.monotonic()
    outs = await asyncio.gather(*[do(g, i) for i, g in enumerate(groups)])
    preds = {}
    for o in outs: preds.update(o)
    return preds, time.monotonic()-t0

def strict_of(items, preds):
    ok = sum(1 for it in items if preds.get(it["id"], {}).get("category") == it["truth_cat"]
             and preds.get(it["id"], {}).get("section") == it["truth_sec"])
    return ok, ok/max(len(items),1)

COMPILE_SPEC = """
Write a Python function judge(item) that classifies ONE expense claim.
item is a dict with keys: id, text, level (grade alias), expense (expense
item name), amount (number), currency ("CNY" or "USD"), prior_cny (prior
approved claims this month in this category, CNY), note (approval/exception
note, may be empty).
Return {"category": "compliant"|"violation"|"conditional", "section": "Sxx"}
or None to escalate to a human/model fallback when uncertain.
Embed the full section table from the handbook in your code (section id,
expense item, grade, limit, exception). Handle grade aliases and USD
conversion (7.2 CNY/USD). The labeled dev examples below are ground truth:
infer ALL rules they imply, including any pattern involving prior_cny that
the handbook text may not state explicitly. Prefer returning None over
guessing on boundary cases (amount near a limit after conversion).
Only imports allowed: re, json, math. No file/network access.
Output ONLY a json object {"code": "<full python code defining judge>"}.
"""

async def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--mock", action="store_true")
    ap.add_argument("--dataset-only", action="store_true")
    ap.add_argument("--budget-rmb", type=float, default=2.0); args = ap.parse_args()
    doc, sections, items = make(1024)
    dev, test = items[:64], items[64:]
    h = hashlib.sha256((doc + json.dumps(items) + "dev64/test960").encode()).hexdigest()
    ds = dict(doc_chars=len(doc), doc_tokens_est=int(len(doc)/3.5), sections=sections,
              dev_ids=[it["id"] for it in dev], items=items, hash=h)
    json.dump(ds, open(os.path.join(HERE, "v9_dataset.json"), "w"), indent=1)
    print("dataset hash", h, "dev", len(dev), "test", len(test))
    if args.dataset_only: return

    budget, traces = Budget(args.budget_rmb), []
    runner = Runner(budget, traces, args.mock)
    await runner.call(doc + "\n\nReply ONLY a json object {\"results\":[]}", "primer", {}, max_tokens=50)

    # D packed32 on test
    d_preds, d_makespan = await packed(runner, doc, test, "packed32")
    d_ok, d_strict = strict_of(test, d_preds)
    d_cost = sum(t["cost"] for t in traces if t["arm"] == "packed32")
    print(f"D packed32 strict {d_strict:.4f} cost {d_cost:.4f}", flush=True)

    # K compile loop, dev only
    dev_listing = "\n".join(json.dumps({k: it[k] for k in
        ("text","level","expense","amount","currency","prior_cny","note","truth_cat","truth_sec")})
        for it in dev)
    code, dev_strict, rounds = None, 0.0, []
    feedback = ""
    for rnd in range(4):  # initial + <=3 debug rounds
        prompt = doc + "\n" + COMPILE_SPEC + "\nLabeled dev examples (64):\n" + dev_listing + feedback
        text = await runner.call(prompt, f"compile{rnd}", {"round": rnd}, max_tokens=6000)
        try:
            try:
                cand = parse_json(text)["code"]
            except Exception:
                m = re.search(r"```(?:python)?\n(.*?)```", text, re.S)
                cand = m.group(1) if m else text[text.index("def judge"):]
            dev_out = run_kernel(cand, dev)
            code = cand
        except Exception as e:
            rounds.append(dict(round=rnd, error=str(e)[:300], dev_strict=None))
            feedback = f"\n\nYour previous code failed: {e}. Return corrected full code."
            print(f"compile round {rnd} failed: {e}", flush=True)
            continue
        dev_preds = {it["id"]: (r if isinstance(r, dict) and "category" in r else {})
                     for it, r in zip(dev, dev_out)}
        _, dev_strict = strict_of(dev, dev_preds)
        esc = sum(1 for r in dev_out if r is None)
        rounds.append(dict(round=rnd, dev_strict=round(dev_strict,4), dev_escalated=esc,
                           code_chars=len(code)))
        print(f"compile round {rnd} dev_strict {dev_strict:.4f} esc {esc}", flush=True)
        if dev_strict >= 0.98: break
        errs = [dict(item={k: it[k] for k in ("text","level","expense","amount","currency","prior_cny","note")},
                     truth=dict(category=it["truth_cat"], section=it["truth_sec"]),
                     got=r)
                for it, r in zip(dev, dev_out)
                if not (isinstance(r, dict) and r.get("category") == it["truth_cat"]
                        and r.get("section") == it["truth_sec"])][:20]
        feedback = ("\n\nYour previous code scored dev strict "
                    f"{dev_strict:.3f}. Mismatches (item, truth, your output):\n"
                    + json.dumps(errs) + "\nReturn revised FULL code fixing these; "
                    "keep returning None only when genuinely uncertain.")
    compile_cost = sum(t["cost"] for t in traces if t["arm"].startswith("compile"))
    if code is None:
        raise RuntimeError("kernel compile produced no runnable code")

    # K execute on test + fallback
    t0 = time.monotonic()
    test_out = run_kernel(code, test)
    k_exec_s = time.monotonic() - t0
    k_preds, fallback_items = {}, []
    for it, r in zip(test, test_out):
        if isinstance(r, dict) and r.get("category") in ("compliant","violation","conditional") \
           and re.fullmatch(r"S\d\d", str(r.get("section",""))):
            k_preds[it["id"]] = r
        else:
            fallback_items.append(it)
    fb_preds, fb_makespan = ({}, 0.0)
    if fallback_items:
        fb_preds, fb_makespan = await packed(runner, doc, fallback_items, "fallback")
    fb_cost = sum(t["cost"] for t in traces if t["arm"] == "fallback")
    k_all = dict(k_preds); k_all.update(fb_preds)
    k_ok, k_strict = strict_of(test, k_all)
    knf_ok, knf_strict = strict_of(test, k_preds)  # no-fallback ablation
    k_cost = compile_cost + fb_cost
    print(f"K strict {k_strict:.4f} (nofb {knf_strict:.4f}) fallback {len(fallback_items)} "
          f"compile_cost {compile_cost:.4f} fb_cost {fb_cost:.4f}", flush=True)

    # N sweep on test prefix; D cost from actual groups, K fallback prorated
    d_group_costs = [t["cost"] for t in sorted(
        (t for t in traces if t["arm"] == "packed32"), key=lambda t: t["group"])]
    fb_unit = fb_cost / max(len(fallback_items), 1)
    sweep = []
    for n in (64, 256, 512, 960):
        sub = test[:n]
        d_n_cost = sum(d_group_costs[:(n + 31)//32])
        d_n_ok, _ = strict_of(sub, d_preds)
        fb_n = sum(1 for it in fallback_items if it in sub)
        k_n_cost = compile_cost + fb_unit * fb_n
        k_n_ok, _ = strict_of(sub, k_all)
        sweep.append(dict(n=n,
            d_cost=round(d_n_cost,4), d_strict=round(d_n_ok/n,4),
            d_cost_per_success=round(d_n_cost/max(d_n_ok,1),6),
            k_cost=round(k_n_cost,4), k_strict=round(k_n_ok/n,4),
            k_cost_per_success=round(k_n_cost/max(k_n_ok,1),6),
            ratio=round((k_n_cost/max(k_n_ok,1)) / max(d_n_cost/max(d_n_ok,1), 1e-12),4)))
    # crossover: compile fixed vs per-item saving (full-test rates)
    d_per_item = d_cost / len(test); k_var_per_item = fb_cost / len(test)
    crossover = (round(compile_cost / (d_per_item - k_var_per_item))
                 if d_per_item > k_var_per_item else None)
    ratio512 = [s for s in sweep if s["n"] == 512][0]["ratio"]
    quality_ok = k_strict >= d_strict - 0.05
    verdict = ("SUCCESS" if quality_ok and ratio512 <= 0.5 else
               "WEAK" if quality_ok and ratio512 <= 1.0 else "SEALED")
    out = dict(hash=h, doc_tokens_est=ds["doc_tokens_est"], mock=args.mock,
        dev_strict=round(dev_strict,4), compile_rounds=rounds,
        kernel_code_chars=len(code),
        D=dict(n=len(test), strict=round(d_strict,4), cost_rmb=round(d_cost,4),
               cost_per_success=round(d_cost/max(d_ok,1),6), makespan_s=round(d_makespan,2)),
        K=dict(n=len(test), strict=round(k_strict,4), strict_nofallback=round(knf_strict,4),
               fallback_n=len(fallback_items), fallback_rate=round(len(fallback_items)/len(test),4),
               compile_cost_rmb=round(compile_cost,4), fallback_cost_rmb=round(fb_cost,4),
               total_cost_rmb=round(k_cost,4), cost_per_success=round(k_cost/max(k_ok,1),6),
               exec_s=round(k_exec_s,3), fallback_makespan_s=round(fb_makespan,2)),
        sweep=sweep, crossover_n=crossover, ratio_at_512=ratio512,
        quality_gate_pass=quality_ok, verdict=verdict,
        primer_cost_rmb=round(sum(t["cost"] for t in traces if t["arm"]=="primer"),4),
        total_cost_rmb=round(budget.spent,4), traces=traces)
    json.dump(out, open(os.path.join(HERE, "v9_results.json"), "w"), indent=1)
    json.dump({"code": code}, open(os.path.join(HERE, "v9_kernel.json"), "w"), indent=1)
    md = f"""# Experiment 9 — kernel compilation vs packed32

Policy handbook ~{ds['doc_tokens_est']} tokens, 48 sections, 1024 claims
(exp8 probe generator extended; structured fields added), dev64/test960
split, hash `{h[:16]}...`. K: model writes judge() from doc + 64 labeled
dev (<=3 debug rounds, dev only), sandbox-executes test lanes, None ->
packed fallback. D: packed32 zero-shot, same test items. Shared serial
primer excluded from both arms (RMB {out['primer_cost_rmb']}). DeepSeek
deepseek-flash, conservative peak pricing, hard stop RMB2.0.

| arm | n | strict | cost RMB | cost/success | makespan |
|---|---:|---:|---:|---:|---:|
| D packed32 | {len(test)} | {d_strict:.4f} | {d_cost:.4f} | {d_cost/max(d_ok,1):.6f} | {d_makespan:.1f}s |
| K kernel+fallback | {len(test)} | {k_strict:.4f} | {k_cost:.4f} | {k_cost/max(k_ok,1):.6f} | exec {k_exec_s:.2f}s + fb {fb_makespan:.1f}s |
| K no-fallback (ablation) | {len(test)} | {knf_strict:.4f} | {compile_cost:.4f} | - | - |

Compile rounds: {json.dumps(rounds)}; dev strict {dev_strict:.4f};
fallback {len(fallback_items)}/{len(test)} ({len(fallback_items)/len(test):.1%}).

## N sweep (test prefix; K fallback cost prorated)

| N | D strict | D cost/success | K strict | K cost/success | ratio K/D |
|---:|---:|---:|---:|---:|---:|
"""
    for s in sweep:
        md += f"| {s['n']} | {s['d_strict']} | {s['d_cost_per_success']} | {s['k_strict']} | {s['k_cost_per_success']} | {s['ratio']} |\n"
    md += f"""
Crossover N (compile fixed vs per-item saving, full-test rates): **{crossover}**.
Gates: quality K >= D-5pp ({quality_ok}); ratio@512 <=0.5 success,
0.5-1.0 weak, >1.0 or quality collapse sealed. Ratio@512 = {ratio512}.
Verdict: **{verdict}**. Total conservative spend RMB {out['total_cost_rmb']}.

Caveats: single synthetic document; K compile sees 64 labeled dev
examples (D zero-shot) — dev labels can reveal generator patterns the
handbook text does not state (e.g. monthly cumulative pattern in
prior_cny); claim scoped to repetitive rule-based batch judgment with
labeled dev examples available. Program synthesis prior art acknowledged.
"""
    open(os.path.join(HERE, "v9_results.md"), "w").write(md)
    print(md)

if __name__ == "__main__":
    asyncio.run(main())
