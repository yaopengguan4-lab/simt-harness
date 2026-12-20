#!/usr/bin/env python3
"""Experiment 3: hybrid F vs packed+evidence D (primary), vs strong C.

Dataset: executable code-mutation scenarios (assertions actually run to
collect failures) + adversarial slice + negative-control slice.
No real historical-failure layer (disclosed in preregistration).
Strict success = category + culprit_file + culprit_symbol all correct.
Budget hard stop in code (conservative peak-price accounting).
"""
import argparse, asyncio, hashlib, json, os, random, statistics, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from run_pilot import Budget, build_request, call, parse_json

TOOL_LATENCY = 0.25
UNIFORM = """You are a CI failure triage engine for a Python monorepo.
Classify each failing test into exactly one category:
regression, api_misuse, fixture_env, flaky_order, timeout, dependency.
Rules: regression = recent code change broke correct behavior;
api_misuse = test or caller uses an API against its contract;
fixture_env = fixture, seed data, or environment setup is wrong;
flaky_order = passes alone, fails depending on test order or shared state;
timeout = exceeds time budget without assertion failure;
dependency = third-party library version/behavior change.
Identify the culprit file and symbol. Candidate files are listed per case.
If the log alone is not enough to be confident which candidate is the
culprit, set needs_evidence=true and request read_file for the single most
relevant candidate file. Output ONLY a JSON object:
{"category": "...", "culprit_file": "...", "culprit_symbol": "...",
 "confidence": 0.0, "needs_evidence": true/false,
 "tool_path": "src/... or null"}
No markdown, no explanation."""

# (file, symbol, category, code_template, assert_template, decisive_note, symptom_file)
# code_template/assert use {a},{b} params; assertion is executed to collect
# the real failure message.
SCEN = [
 ("src/billing/invoice.py","apply_discount","regression",
  "def apply_discount(total, pct):\n    return total  # discount branch dropped",
  "assert apply_discount({a}, {b}) == {a}*(100-{b})/100",
  "commit dropped the discount multiplication in apply_discount","src/billing/checkout.py"),
 ("src/billing/tax.py","compute_tax","regression",
  "def compute_tax(amount, rate):\n    return round(amount*rate/100)  # banker's rounding added",
  "assert compute_tax({a}, {b}) == {a}*{b}/100",
  "rounding mode changed in compute_tax","src/billing/invoice.py"),
 ("src/search/rank.py","normalize_scores","regression",
  "def normalize_scores(xs):\n    m=max(xs) or 1\n    return [x/(m+1) for x in xs]",
  "assert normalize_scores([{a},{b}])[0] == 1.0",
  "denominator changed to max+1 in normalize_scores","src/search/query.py"),
 ("src/search/paginate.py","page_slice","regression",
  "def page_slice(xs, page, size):\n    return xs[page*size:(page+1)*size-1]",
  "assert len(page_slice(list(range({a})), 0, {b})) == {b}",
  "off-by-one in page_slice end index","src/search/results.py"),
 ("src/scheduler/cron.py","next_weekday","regression",
  "def next_weekday(d):\n    return (d+2) % 7",
  "assert next_weekday({a}) == ({a}+1) % 7",
  "weekday offset +2 instead of +1 in next_weekday","src/scheduler/jobs.py"),
 ("src/scheduler/retry.py","backoff_delay","regression",
  "def backoff_delay(n):\n    return 2*n",
  "assert backoff_delay({a}) == 2**{a}",
  "exponential backoff replaced by linear in backoff_delay","src/worker/queue.py"),
 ("src/cache/store.py","Store.clear","flaky_order",
  "class Store:\n    data={}\n    @classmethod\n    def clear(cls):\n        pass  # clear became no-op",
  "Store.data['k']='v'; Store.clear(); assert Store.data.get('k') is None",
  "Store.clear is a no-op; shared state leaks between tests","tests/test_cache.py"),
 ("src/cache/ttl.py","is_expired","regression",
  "def is_expired(age, ttl):\n    return age > ttl*2",
  "assert is_expired({a}, {b}) == ({a} > {b})",
  "ttl comparison doubled in is_expired","src/cache/store.py"),
 ("src/api/client.py","Client.get","api_misuse",
  "class Client:\n    def get(self, url, *, timeout):\n        return url",
  "assert Client().get('u', {a}) == 'u'",
  "timeout became keyword-only; caller passes positionally","tests/test_api.py"),
 ("src/api/pagination.py","parse_cursor","api_misuse",
  "def parse_cursor(c):\n    return int(c.split(':')[1])",
  "assert parse_cursor('{a}') == {a}",
  "cursor format is 'v2:<n>'; caller sends bare number","src/api/client.py"),
 ("tests/conftest.py","seed_users","fixture_env",
  "def seed_users(db):\n    db.append('admin'); db.append('admin')\n    return db",
  "assert len(set(seed_users([]))) == len(seed_users([]))",
  "fixture inserts admin twice when DB not reset","tests/test_auth.py"),
 ("tests/fixtures.py","load_seed","fixture_env",
  "def load_seed():\n    return {'currency': 'EUR'}  # seed switched currency",
  "assert load_seed()['currency'] == 'USD'",
  "seed data currency changed to EUR in load_seed","src/billing/invoice.py"),
 ("src/importer/loader.py","load_rows","timeout",
  "def load_rows(n):\n    return [i for i in range(n)]  # row-by-row commit path",
  "assert load_rows({a})[-1] == {a}-1 and False, 'exceeded 30s budget'",
  "row-by-row commit makes load_rows exceed time budget","src/importer/report.py"),
 ("src/worker/queue.py","enqueue","dependency",
  "def enqueue(q, item):\n    return q.StrictRedis().rpush(item)",
  "class Q:\n    pass\nassert enqueue(Q(), {a})",
  "redis-py 5.x removed StrictRedis used by enqueue","src/worker/runner.py"),
 ("src/auth/token.py","is_valid","regression",
  "def is_valid(exp, now):\n    return exp >= now-3600  # grace window added",
  "assert is_valid({a}, {a}+{b}) == False",
  "one-hour grace window added to is_valid","src/auth/session.py"),
 ("src/auth/password.py","check_strength","regression",
  "def check_strength(pw):\n    return len(pw) >= 4",
  "assert check_strength('x'* {a}) == ({a} >= 8)",
  "minimum length lowered to 4 in check_strength","src/auth/register.py"),
 ("src/orders/pricing.py","bulk_price","regression",
  "def bulk_price(unit, qty):\n    return unit*qty  # bulk tier removed",
  "assert bulk_price({a}, {b}) == {a}*{b}*0.9",
  "bulk discount tier removed from bulk_price","src/orders/cart.py"),
 ("src/orders/shipping.py","shipping_fee","regression",
  "def shipping_fee(weight):\n    return 5 + weight*3",
  "assert shipping_fee({a}) == 5 + {a}*2",
  "per-kg rate raised in shipping_fee without notice","src/orders/checkout.py"),
 ("src/users/validate.py","valid_email","regression",
  "def valid_email(e):\n    return '@' in e",
  "assert valid_email('a@b') == False",
  "domain check dropped from valid_email","src/users/signup.py"),
 ("src/users/merge.py","merge_profiles","flaky_order",
  "def merge_profiles(a, b):\n    a.update(b); return a  # mutates shared dict",
  "base={'x':1}; merge_profiles(base, {'y':2}); assert base == {'x':1}",
  "merge_profiles mutates caller dict; order-dependent","tests/test_users.py"),
 ("src/reports/aggregate.py","daily_totals","regression",
  "def daily_totals(xs):\n    return sum(xs[:-1])",
  "assert daily_totals([{a},{b},7]) == {a}+{b}+7",
  "last bucket dropped in daily_totals","src/reports/export.py"),
 ("src/reports/format.py","fmt_money","api_misuse",
  "def fmt_money(cents):\n    return f'${cents/100:.2f}'",
  "assert fmt_money({a}.0) == '${a}.00'",
  "fmt_money expects cents; caller passes dollars","src/reports/export.py"),
 ("src/geo/distance.py","haversine_km","regression",
  "def haversine_km(d):\n    return d*0.621  # miles factor applied",
  "assert haversine_km({a}) == {a}",
  "km converted to miles inside haversine_km","src/geo/routing.py"),
 ("src/text/slugify.py","slugify","regression",
  "def slugify(s):\n    return s.lower().replace(' ', '_')",
  "assert slugify('Hello World') == 'hello-world'",
  "separator changed to underscore in slugify","src/text/publish.py"),
 ("src/text/truncate.py","truncate","regression",
  "def truncate(s, n):\n    return s[:n+3] + '...'",
  "assert len(truncate('x'*50, {a})) == {a}",
  "ellipsis not counted in truncate length","src/text/preview.py"),
 ("src/queue/priority.py","pop_highest","regression",
  "def pop_highest(xs):\n    return min(xs)",
  "assert pop_highest([{a},{b},99]) == 99",
  "pop_highest returns min after heap refactor","src/queue/worker.py"),
 ("src/config/loader.py","get_int","fixture_env",
  "def get_int(env, key, default):\n    return default  # env ignored",
  "assert get_int({'PORT':'{a}'}, 'PORT', 80) == {a}",
  "get_int ignores environment; test env not applied","tests/test_config.py"),
 ("src/db/migrate.py","apply_migration","dependency",
  "def apply_migration(db):\n    return db.execute_legacy()",
  "class DB:\n    pass\nassert apply_migration(DB())",
  "ORM upgrade removed execute_legacy used by apply_migration","src/db/session.py"),
 ("src/notify/email.py","render_subject","regression",
  "def render_subject(name):\n    return f'Hi {name}!'",
  "assert render_subject('Ann') == 'Hi Ann'",
  "exclamation added to render_subject template","src/notify/send.py"),
 ("src/notify/throttle.py","allow_send","timeout",
  "def allow_send(count, limit):\n    return count <= limit*10",
  "assert allow_send({a}, {b}) == ({a} <= {b})",
  "throttle limit multiplied by 10 in allow_send; sends time out downstream","src/notify/send.py"),
 ("src/files/paths.py","join_key","api_misuse",
  "def join_key(*parts):\n    return '/'.join(parts)",
  "assert join_key('a/', 'b') == 'a/b'",
  "join_key does not strip slashes; caller passes trailing slash","src/files/upload.py"),
 ("src/files/chunk.py","chunk_bytes","regression",
  "def chunk_bytes(data, size):\n    return [data[i:i+size] for i in range(0, len(data)-1, size)]",
  "assert b''.join(chunk_bytes(b'x'*{a}, {b})) == b'x'*{a}",
  "last byte dropped in chunk_bytes range bound","src/files/upload.py"),
]

DISTRACT = ["DeprecationWarning in src/api/client.py","runner disk at 81%",
            "lockfile regenerated Friday","flaky network retry earlier",
            "formatting-only commit in src/cache/store.py"]

def run_mutation(scen, a, b):
    """Execute mutated code + assertion; return real failure message."""
    _,_,_,code,assert_tpl,_,_ = scen
    src = code + "\n" + assert_tpl.replace("{a}",str(a)).replace("{b}",str(b))
    try:
        exec(src, {})
        return None
    except Exception as e:
        return f"{type(e).__name__}: {e}"[:220]

def make_dataset(n=320, seed=20261221):
    rng = random.Random(seed); cases = []
    # layers: mutation 192, adversarial 64, negative_control 64
    plan = ([("mutation", False)]*96 + [("mutation", True)]*96 +
            [("adversarial", True)]*64 + [("negative_control", False)]*32 +
            [("negative_control", True)]*32)
    assert len(plan) == n
    for i,(layer, need_ev) in enumerate(plan):
        scen = SCEN[i % len(SCEN)]
        a, b = rng.randint(40,900), rng.randint(5,60)
        err = run_mutation(scen, a, b) or "AssertionError: mutated behavior"
        f, sym, cat, code, _, note, symptom = scen
        if layer == "negative_control":
            f = f"src/unique/module_{i}.py"; symptom = f"src/unique/caller_{i}.py"
            sym = f"handler_{i}"
        cand = sorted({f, symptom})
        if layer == "adversarial":
            # trace points at symptom file; root cause elsewhere
            trace = f"tests/test_case.py -> {symptom}:dispatch -> (internal)"
            log = (f"recent changes in both {cand[0]} and {cand[1]}; "
                   f"symptom surfaces in {symptom}")
        elif need_ev:
            trace = f"tests/test_case.py -> {symptom}:dispatch -> (internal)"
            log = f"both {cand[0]} and {cand[1]} changed this week; unclear which broke it"
        else:
            trace = f"tests/test_case.py -> {f}:{sym}"
            log = f"failure isolated to {f}; no other recent changes"
        hist = "; ".join(rng.sample(DISTRACT, 2))
        cases.append(dict(
            id=i, layer=layer, evidence_needed=need_ev,
            test=f"tests/test_case_{i}.py::test_variant_{rng.randint(100,999)}",
            error=err, trace=trace, candidates=cand,
            history=f"{log}. {hist}. passed {rng.randint(8,14)}/14 before.",
            truth_cat=cat, truth_file=f, truth_symbol=sym,
            evidence={f: f"# {f}\n{code}\n# recent change: {note}\n",
                      symptom: f"# {symptom}\ndef dispatch(...):\n    # thin wrapper, no logic change\n    ...\n"}))
    # warp grouping with natural duplication: sort by truth_file clusters
    # within shuffled blocks so warps share culprit files partially
    rng.shuffle(cases)
    cases.sort(key=lambda c: (hash(c["truth_file"]) % 5))
    for j,c in enumerate(cases):
        c["warp"], c["lane"] = j//32, j % 32
    return cases

def case_text(c):
    return (f"Failing test: {c['test']}\nError: {c['error']}\nTrace: {c['trace']}\n"
            f"Candidate files: {', '.join(c['candidates'])}\nHistory: {c['history']}")

async def tool_read(c, path, cache):
    if cache is not None and path in cache: return cache[path], 0
    await asyncio.sleep(TOOL_LATENCY)
    ev = c["evidence"].get(path, f"# {path}\n(no such file)\n")
    ev += "\n# context\n" + "\n".join(f"# line {k}: guard/logging" for k in range(10))
    if cache is not None: cache[path] = ev
    return ev, 1

def revise_msgs(c, path, ev):
    return [{"role":"system","content":UNIFORM},
            {"role":"user","content":case_text(c)+
             f"\n\nEvidence from read_file({path}):\n{ev}\n"
             "Revise your JSON answer. needs_evidence must be false."}]

async def lane_two_stage(c, arm, sem, budget, traces, mock, muse, cache):
    out = parse_json(await call(build_request(
        [{"role":"system","content":UNIFORM},{"role":"user","content":case_text(c)}]),
        sem, budget, traces, arm, {"case":c["id"],"stage":1}, mock, muse))
    logical = physical = 0
    if out.get("needs_evidence") and out.get("tool_path"):
        logical = 1
        ev, physical = await tool_read(c, out["tool_path"], cache)
        out = parse_json(await call(build_request(revise_msgs(c, out["tool_path"], ev)),
                         sem, budget, traces, arm, {"case":c["id"],"stage":2}, mock, muse))
    return out, logical, physical

async def packed_classify(lanes, arm, sem, budget, traces, mock, muse):
    items = "\n\n".join(f"[item {c['id']}]\n{case_text(c)}" for c in lanes)
    prompt = (UNIFORM + f"\n\nClassify all {len(lanes)} items. Output ONLY "
              '{"results": [{"id": 0, ...same fields...}, ...]} '
              "one entry per item, id matching item number.\n\n" + items)
    text = await call(build_request([{"role":"user","content":prompt}], max_tokens=6000),
                      sem, budget, traces, arm, {"stage":1}, mock, muse)
    return {r.get("id"): r for r in parse_json(text).get("results", [])
            if isinstance(r, dict)}

def warps(cases):
    for w in sorted(set(c["warp"] for c in cases)):
        yield [c for c in cases if c["warp"] == w]

async def arm_C(cases, sem, budget, traces, mock, muse):
    t0=time.monotonic(); cache={}
    await lane_two_stage(cases[0],"C-primer",sem,budget,traces,mock,muse,cache)
    res = await asyncio.gather(*[lane_two_stage(c,"C",sem,budget,traces,mock,muse,cache)
                                 for c in cases])
    return list(res), time.monotonic()-t0, {}

async def arm_D(cases, sem, budget, traces, mock, muse):
    t0=time.monotonic(); results=[None]*len(cases); cache={}
    logical=physical=0
    for lanes in warps(cases):
        by_id = await packed_classify(lanes,"D",sem,budget,traces,mock,muse)
        need=[(c,by_id.get(c["id"],{})) for c in lanes
              if by_id.get(c["id"],{}).get("needs_evidence") and by_id.get(c["id"],{}).get("tool_path")]
        logical+=len(need); ev_by={}
        for c,o in need:
            if o["tool_path"] not in ev_by:
                ev_by[o["tool_path"]],p = await tool_read(c,o["tool_path"],cache); physical+=p
        rev={}
        if need:
            items="\n\n".join(f"[item {c['id']}]\n{case_text(c)}\nEvidence:\n{ev_by[o['tool_path']]}"
                              for c,o in need)
            prompt=(UNIFORM+"\n\nRevise these items using evidence. Output ONLY "
                    '{"results": [{"id": 0, ...same fields..., "needs_evidence": false}, ...]}\n\n'+items)
            text=await call(build_request([{"role":"user","content":prompt}],max_tokens=6000),
                            sem,budget,traces,"D",{"stage":2},mock,muse)
            rev={r.get("id"):r for r in parse_json(text).get("results",[]) if isinstance(r,dict)}
        for c in lanes:
            results[cases.index(c)]=(rev.get(c["id"],by_id.get(c["id"],{})),
                                     1 if c["id"] in rev else 0,0)
    return results, time.monotonic()-t0, dict(logical=logical,physical=physical)

async def arm_F(cases, sem, budget, traces, mock, muse, mask=True, coalesce=True, label="F"):
    t0=time.monotonic(); results=[None]*len(cases); cache={} if coalesce else None
    logical=physical=masked=0
    for lanes in warps(cases):
        by_id = await packed_classify(lanes,label,sem,budget,traces,mock,muse)
        if mask:
            active=[(c,by_id.get(c["id"],{})) for c in lanes
                    if by_id.get(c["id"],{}).get("needs_evidence") and by_id.get(c["id"],{}).get("tool_path")]
        else:  # no mask: every lane enters evidence stage
            active=[(c, dict(by_id.get(c["id"],{}),
                             tool_path=by_id.get(c["id"],{}).get("tool_path") or c["candidates"][0]))
                    for c in lanes]
        masked+=len(lanes)-len(active); logical+=len(active)
        ev={}
        if coalesce:
            for p in sorted({o["tool_path"] for _,o in active}):
                c0=next(c for c,o in active if o["tool_path"]==p)
                ev[p],phys=await tool_read(c0,p,cache); physical+=phys
        async def revise(c,o):
            if coalesce: e=ev[o["tool_path"]]
            else:
                e,_=await tool_read(c,o["tool_path"],None)
            return parse_json(await call(build_request(revise_msgs(c,o["tool_path"],e)),
                              sem,budget,traces,label,{"case":c["id"],"stage":2},mock,muse))
        if not coalesce: physical+=len(active)
        revised=await asyncio.gather(*[revise(c,o) for c,o in active])
        rev={c["id"]:r for (c,_),r in zip(active,revised)}
        for c in lanes:
            results[cases.index(c)]=(rev.get(c["id"],by_id.get(c["id"],{})),
                                     1 if c["id"] in rev else 0,0)
    return results, time.monotonic()-t0, dict(logical=logical,physical=physical,masked=masked)

def strict_score(cases, results):
    n=len(cases); cat=file_=sym=strict=schema=0; per=[]
    for c,(o,_,_) in zip(cases,results):
        okc=o.get("category")==c["truth_cat"]; okf=o.get("culprit_file")==c["truth_file"]
        oks=(o.get("culprit_symbol") or "").split(".")[-1]==c["truth_symbol"].split(".")[-1]
        s=bool(okc and okf and oks)
        cat+=okc; file_+=okf; sym+=oks; strict+=s; schema+=bool(o.get("category"))
        per.append(dict(id=c["id"],warp=c["warp"],layer=c["layer"],
                        evidence_needed=c["evidence_needed"],strict=s,
                        cat=okc,file=okf,sym=oks))
    return dict(n=n,strict_success=strict,strict_rate=strict/n,category_acc=cat/n,
                file_acc=file_/n,symbol_acc=sym/n,schema_rate=schema/n),per

def bootstrap_ci(per_a, per_b, cost_a, cost_b, seed=7, B=2000):
    """Warp-cluster bootstrap for strict-rate diff (a-b) and cost/success ratio a/b.
    Costs allocated per warp proportionally to cases (arm total cost fixed)."""
    rng=random.Random(seed)
    warps_sorted=sorted(set(p["warp"] for p in per_a))
    def agg(per, ws):
        sel=[p for p in per if p["warp"] in ws]
        # weight by warp multiplicity
        tot=sum(ws.count(p["warp"]) for p in per)
        suc=sum(ws.count(p["warp"]) for p in per if p["strict"])
        return suc, tot
    diffs=[]; ratios=[]
    for _ in range(B):
        ws=[rng.choice(warps_sorted) for _ in warps_sorted]
        sa,ta=agg(per_a,ws); sb,tb=agg(per_b,ws)
        if ta and tb: diffs.append(sa/ta-sb/tb)
        if sa and sb: ratios.append((cost_a/sa)/(cost_b/sb))
    def ci(xs): xs=sorted(xs); return [round(xs[int(.025*len(xs))],4),round(xs[int(.975*len(xs))],4)]
    return dict(strict_rate_diff_ci95=ci(diffs), cost_per_success_ratio_ci95=ci(ratios))

ARMS={"C":arm_C,"D":arm_D,"F":arm_F,
      "F_nomask":lambda *a,**k: arm_F(*a,mask=False,label="F_nomask",**k),
      "F_nocoalesce":lambda *a,**k: arm_F(*a,coalesce=False,label="F_nocoalesce",**k)}

async def run_arm(name,cases,sem,budget,traces,mock,muse):
    start=len(traces)
    res,dt,extra=await ARMS[name](cases,sem,budget,traces,mock,muse)
    tr=traces[start:]; cost=sum(t["cost"] for t in tr)
    sc,per=strict_score(cases,res)
    row=dict(makespan_s=round(dt,2),requests=len(tr),
             input_tokens=sum(t["usage"].get("prompt_tokens",0) for t in tr),
             cache_hit_tokens=sum(t["usage"].get("prompt_cache_hit_tokens",0) for t in tr),
             output_tokens=sum(t["usage"].get("completion_tokens",0) for t in tr),
             cost_rmb=round(cost,4),
             strict_cost_per_success=round(cost/max(sc["strict_success"],1),5),
             **extra,**sc)
    # slices
    row["slices"]={}
    for layer in sorted(set(c["layer"] for c in cases)):
        sel=[p for p in per if p["layer"]==layer]
        row["slices"][layer]=dict(n=len(sel),strict_rate=round(
            sum(p["strict"] for p in sel)/len(sel),4))
    sel=[p for p in per if p["evidence_needed"]]
    row["slices"]["evidence_needed"]=dict(n=len(sel),strict_rate=round(
        sum(p["strict"] for p in sel)/len(sel),4))
    return row,per

async def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--mode",choices=["gen","mock","dev","main"],required=True)
    ap.add_argument("--budget-rmb",type=float,default=8.0)
    ap.add_argument("--concurrency",type=int,default=16)
    ap.add_argument("--dataset",default="experiments/api/v3_dataset.json")
    ap.add_argument("--out",default="experiments/api/v3_results.json")
    args=ap.parse_args()
    if args.mode=="gen":
        cases=make_dataset()
        with open(args.dataset,"w") as f: json.dump(cases,f,indent=1,ensure_ascii=False)
        h=hashlib.sha256(open(args.dataset,"rb").read()).hexdigest()
        from collections import Counter
        print("cases",len(cases),"sha256",h)
        print("layers",Counter(c["layer"] for c in cases))
        print("evidence_needed",sum(c["evidence_needed"] for c in cases))
        print("unique truth files",len(set(c["truth_file"] for c in cases)))
        return
    cases=json.load(open(args.dataset))
    mock=args.mode=="mock"
    budget,traces=Budget(args.budget_rmb),[]
    sem=asyncio.Semaphore(args.concurrency)
    t_start=time.monotonic()
    if args.mode in ("mock","dev"):
        sub=cases[:32] if mock else cases[::7][:48]
        # re-warp subset
        for j,c in enumerate(sub): c=dict(c); sub[j]=c; c["warp"],c["lane"]=j//32,j%32
        out={}
        for arm in ["C","D","F"]:
            row,_=await run_arm(arm,sub,sem,budget,traces,mock,True)
            out[arm]=row; print(args.mode,arm,row,flush=True)
        print("dev/mock total cost",round(budget.spent,4),
              "wall",round(time.monotonic()-t_start,1))
        return
    # main: C/D/F 3 repeats randomized order + ablations 160 subset 1 repeat
    rng=random.Random(4242); per_repeat=[]; per_case={}
    for rep in range(3):
        arms=["C","D","F"]; rng.shuffle(arms)
        row={"repeat":rep,"order":arms}
        for arm in arms:
            r,per=await run_arm(arm,cases,sem,budget,traces,False,True)
            row[arm]=r; per_case[f"{arm}@{rep}"]=per
            print(f"rep{rep} {arm}: strict {r['strict_rate']:.3f} cost {r['cost_rmb']} "
                  f"cps {r['strict_cost_per_success']} makespan {r['makespan_s']}s "
                  f"spent {budget.spent:.3f}",flush=True)
        per_repeat.append(row)
    abl_cases=cases[::2]  # 160 subset
    for j,c in enumerate(abl_cases): c=dict(c); abl_cases[j]=c; c["warp"],c["lane"]=j//32,j%32
    ablations={}
    for arm in ["F_nomask","F_nocoalesce"]:
        r,per=await run_arm(arm,abl_cases,sem,budget,traces,False,True)
        ablations[arm]=r; per_case[arm]=per
        print(f"ablation {arm}: strict {r['strict_rate']:.3f} cost {r['cost_rmb']} "
              f"cps {r['strict_cost_per_success']} spent {budget.spent:.3f}",flush=True)
    agg={}
    for arm in ["C","D","F"]:
        agg[arm]={k:round(statistics.mean(r[arm][k] for r in per_repeat),5)
                  for k in ["makespan_s","cost_rmb","strict_cost_per_success",
                            "strict_rate","category_acc","file_acc","symbol_acc","requests"]}
        agg[arm]["makespan_sd"]=round(statistics.pstdev(
            [r[arm]["makespan_s"] for r in per_repeat]),2)
    # pooled per-case across repeats for bootstrap (warp clusters x repeat)
    def pooled(arm):
        out=[]
        for rep in range(3):
            for p in per_case[f"{arm}@{rep}"]:
                q=dict(p); q["warp"]=rep*100+p["warp"]; out.append(q)
        return out
    comp={
      "F_vs_D":bootstrap_ci(pooled("F"),pooled("D"),
                            agg["F"]["cost_rmb"]*3,agg["D"]["cost_rmb"]*3),
      "F_vs_C":bootstrap_ci(pooled("F"),pooled("C"),
                            agg["F"]["cost_rmb"]*3,agg["C"]["cost_rmb"]*3)}
    out=dict(aggregate=agg,per_repeat=per_repeat,ablations=ablations,
             comparisons=comp,per_case=per_case,
             meta=dict(cases=len(cases),repeats=3,tool_latency_s=TOOL_LATENCY,
                       total_cost_rmb=round(budget.spent,4),
                       budget_cap_rmb=args.budget_rmb,
                       wall_s=round(time.monotonic()-t_start,1),
                       dataset_sha256=hashlib.sha256(open(args.dataset,"rb").read()).hexdigest()),
             traces=traces)
    with open(args.out,"w") as f: json.dump(out,f,indent=1)
    print(json.dumps(agg,indent=1)); print(json.dumps(comp,indent=1))
    print("total cost",round(budget.spent,4),"wall",out["meta"]["wall_s"])

if __name__=="__main__":
    asyncio.run(main())
