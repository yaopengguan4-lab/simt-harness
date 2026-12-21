#!/usr/bin/env python3
"""Exp8 probe: packed32 vs chunked8 quality on uniform-heavy citation task.
Hard stop RMB1.5 conservative. Key via custom.deepseek surrogate only."""
import argparse, asyncio, hashlib, json, os, random, re, sys, time
from collections import Counter, defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from run_pilot import Budget, build_request, http_call, parse_json, PRICE

TOPICS = [
 ("domestic airfare","flight ticket","CNY"),("hotel lodging","hotel night","CNY"),
 ("meal allowance","daily meals","CNY"),("ground transport","taxi rides","CNY"),
 ("training course","course fee","CNY"),("conference fee","conference registration","CNY"),
 ("equipment purchase","device purchase","CNY"),("software license","software subscription","CNY"),
 ("overtime meal","overtime dinner","CNY"),("client entertainment","client dinner","CNY"),
 ("office supplies","stationery order","CNY"),("courier shipping","courier parcel","CNY"),
 ("mobile phone bill","phone bill","CNY"),("home internet","internet bill","CNY"),
 ("gym membership","gym fee","CNY"),("medical checkup","health screening","CNY"),
 ("childcare subsidy","childcare fee","CNY"),("relocation allowance","moving cost","CNY"),
 ("visa fee","visa application","CNY"),("translation service","translation job","CNY"),
 ("printing service","print job","CNY"),("venue rental","meeting venue","CNY"),
 ("catering service","catering order","CNY"),("car rental","rental car day","CNY"),
]
LEVELS = ["junior staff","senior staff","manager","director"]
BOILER = ("This section applies to all employees in the relevant grade band unless a "
 "more specific regional appendix overrides it. Claims must be submitted within "
 "thirty days with itemised receipts, business justification, cost centre code, "
 "and line manager attestation. Finance may sample claims for audit, request "
 "supporting correspondence, and recover amounts paid in error from subsequent "
 "payroll. Repeated misuse may lead to suspension of claiming privileges and "
 "referral under the conduct policy. Where two sections appear to overlap, the "
 "section whose topic most specifically matches the expense governs. Currency "
 "conversion uses the central bank rate on the transaction date. Taxes that are "
 "recoverable by the company must be excluded from the claimed amount. ")

def make():
    rng = random.Random(20261221)
    sections = []
    # 24 topics x 2 levels = 48 sections, similar pairs as distractors
    for ti,(topic,item,unit) in enumerate(TOPICS):
        base = rng.choice([200,300,400,500,600,800,1000,1200,1500,2000,2500,3000])
        for li in range(2):
            level = LEVELS[(ti+li) % 4] if li==0 else LEVELS[(ti+2) % 4]
            limit = int(base * (1.0 if li==0 else rng.choice([1.3,1.5,1.8,2.0])))
            exc = rng.choice(["client-facing travel","approved project work",
                              "quarter-end closing","emergency operations",
                              "regulatory deadline","executive-sponsored event"])
            sections.append(dict(sec=f"S{len(sections)+1:02d}", topic=topic, item=item,
                                 level=level, limit=limit, exc=exc))
    doc_parts = ["COMPANY EXPENSE POLICY HANDBOOK (synthetic, for audit classification)\n"
                 "For each claim decide exactly one category: compliant (within limit), "
                 "violation (over limit without qualifying approval), conditional "
                 "(over limit but covered by the section exception with prior approval). "
                 "Cite the governing section id. Grade aliases: associate=junior staff, ""specialist=senior staff, team lead=manager, VP=director. USD claims convert at 7.2 CNY/USD.\n"]
    for s in sections:
        doc_parts.append(
          f"\n[{s['sec']}] {s['topic'].title()} — {s['level']}. The reimbursable limit for "
          f"{s['item']} expenses incurred by {s['level']} is {s['limit']} CNY per claim. "
          f"Amounts above {s['limit']} CNY are a violation unless the expense arises from "
          f"{s['exc']} AND prior written approval was obtained, in which case it is "
          f"conditional. Amounts at or below the limit are compliant regardless of approval. "
          + BOILER * 2)
    doc = "\n".join(doc_parts)
    items = []
    templates = [
      "{lvl} submitted a {item} claim of {amt} CNY{appr}.",
      "Expense report: {lvl}, {item}, {amt} CNY{appr}.",
      "A {lvl} employee asks reimbursement of {amt} CNY for {item}{appr}.",
      "Claim filed by {lvl} for {item} totalling {amt} CNY{appr}.",
    ]
    for i in range(256):
        s = sections[i % 48] if i < 240 else rng.choice(sections)
        r = rng.random(); prior = int(s["limit"] * rng.choice([0,0.4,0.9,1.3,1.7,1.95]))
        if r < 0.4:
            amt = max(10,int(min(s["limit"], s["limit"]*2-prior) * rng.choice([0.6,0.85,0.97,1.0]))); cat="compliant"; appr=""
        elif r < 0.75:
            amt = int(s["limit"] * rng.choice([0.7,0.9,1.03,1.1,1.3])); cat="violation"; appr=""
            if prior + amt <= s["limit"]*2 and amt <= s["limit"]: amt = int(s["limit"]*1.07)
            if rng.random()<0.4: appr = f", mentioning {s['exc']} but without prior approval"
            elif rng.random()<0.3: appr = ", with prior written approval for a different project"
        else:
            amt = int(s["limit"] * rng.choice([0.85,1.05,1.25])); cat="conditional"
            if prior + amt <= s["limit"]*2 and amt <= s["limit"]: prior = int(s["limit"]*1.8)
            appr = f", arising from {s['exc']} with prior written approval"
        alias={"junior staff":"associate","senior staff":"specialist","manager":"team lead","director":"VP"}[s["level"]]
        if rng.random()<0.35:
            text = rng.choice(templates).format(lvl=alias, item=s["item"], amt=round(amt/7.2), appr=appr).replace("CNY","USD")
            text += f" Prior approved claims this month in this category: {prior} CNY."
        else:
            text = rng.choice(templates).format(lvl=alias, item=s["item"], amt=amt, appr=appr)
            text += f" Prior approved claims this month in this category: {prior} CNY."
        items.append(dict(id=i, text=text, truth_cat=cat, truth_sec=s["sec"]))
    rng.shuffle(items)
    for j,it in enumerate(items): it["id"]=j
    return doc, sections, items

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
            t0=time.monotonic()
            if self.mock:
                await asyncio.sleep(0.002)
                ids=[int(x) for x in re.findall(r"\[item (\d+)\]",prompt)]
                content=json.dumps({"results":[dict(id=i,category="compliant",section="S01") for i in ids]})
                usage={"prompt_tokens":int(len(prompt)/3.5),"completion_tokens":30*len(ids),
                       "prompt_cache_hit_tokens":0,"prompt_cache_miss_tokens":int(len(prompt)/3.5)}
                cost=0.0
            else:
                for a in range(3):
                    try:
                        resp=await asyncio.to_thread(http_call,payload,True); break
                    except Exception:
                        if a==2: raise
                        await asyncio.sleep(2*(a+1))
                content=resp["choices"][0]["message"]["content"]; usage=resp.get("usage",{})
                cost=await self.budget.charge(usage)
            self.traces.append(dict(arm=arm,latency=round(time.monotonic()-t0,3),cost=cost,usage=usage,**meta))
            return content

async def run_arm(runner, doc, items, arm, size):
    groups=[items[i:i+size] for i in range(0,len(items),size)]
    async def do(g,gi):
        listing="\n".join(f"[item {it['id']}] {it['text']}" for it in g)
        prompt=(doc+f"\n\nClassify all {len(g)} claims below. Output ONLY a json object "
                f"{{\"results\":[{{\"id\":0,\"category\":\"compliant|violation|conditional\","
                f"\"section\":\"S00\"}}]}} one entry per item, ids exactly as given.\n\n"+listing)
        text=await runner.call(prompt,arm,{"group":gi,"n":len(g)},max_tokens=120*len(g)+200)
        return g,{r.get("id"):r for r in parse_json(text).get("results",[]) if isinstance(r,dict)}
    t0=time.monotonic()
    outs=await asyncio.gather(*[do(g,i) for i,g in enumerate(groups)])
    makespan=time.monotonic()-t0
    preds={}; group_of={}
    for gi,(g,o) in enumerate(outs):
        for it in g:
            group_of[it["id"]]=gi
            if it["id"] in o: preds[it["id"]]=o[it["id"]]
    return preds, group_of, makespan

def score(items, preds, group_of):
    by_id={it["id"]:it for it in items}
    groups=defaultdict(list)
    for it in items: groups[group_of[it["id"]]].append(it)
    strict=cat=sec=missing=cross=0
    for it in items:
        p=preds.get(it["id"])
        if not p: missing+=1; continue
        c_ok=p.get("category")==it["truth_cat"]; s_ok=p.get("section")==it["truth_sec"]
        cat+=c_ok; sec+=s_ok; strict+= (c_ok and s_ok)
        if not s_ok and any(m["id"]!=it["id"] and m["truth_sec"]==p.get("section")
                            for m in groups[group_of[it["id"]]]):
            cross+=1
    n=len(items)
    return dict(n=n,strict=round(strict/n,4),cat_acc=round(cat/n,4),sec_acc=round(sec/n,4),
                missing=missing,missing_rate=round(missing/n,4),crosstalk=cross,
                crosstalk_rate=round(cross/n,4))

async def main():
    ap=argparse.ArgumentParser(); ap.add_argument("--mock",action="store_true")
    ap.add_argument("--budget-rmb",type=float,default=1.5); args=ap.parse_args()
    doc,sections,items=make()
    here=os.path.dirname(os.path.abspath(__file__))
    ds=dict(doc_chars=len(doc),doc_tokens_est=int(len(doc)/3.5),sections=sections,items=items,
            hash=hashlib.sha256((doc+json.dumps(items)).encode()).hexdigest())
    json.dump(ds,open(os.path.join(here,"v8_probe_dataset.json"),"w"),indent=1)
    budget,traces=Budget(args.budget_rmb),[]
    runner=Runner(budget,traces,args.mock)
    # serial primer to warm cache (tiny output, full uniform prefix)
    await runner.call(doc+"\n\nReply ONLY a json object {\"results\":[]}", "primer", {}, max_tokens=50)
    results={}
    for arm,size,subset in [("packed32",32,items),("chunked8",8,items),("perlane",1,items[:64])]:
        preds,group_of,makespan=await run_arm(runner,doc,subset,arm,size)
        tr=[t for t in traces if t["arm"]==arm]
        hit=sum(t["usage"].get("prompt_cache_hit_tokens",0) for t in tr)
        miss=sum(t["usage"].get("prompt_cache_miss_tokens",0) for t in tr)
        results[arm]=dict(**score(subset,preds,group_of),
            cost_rmb=round(sum(t["cost"] for t in tr),4),requests=len(tr),
            makespan_s=round(makespan,2),cache_hit_tokens=hit,cache_miss_tokens=miss,
            cache_hit_rate=round(hit/max(hit+miss,1),4))
        print(arm,results[arm],flush=True)
    gap=round((results["chunked8"]["strict"]-results["packed32"]["strict"])*100,2)
    verdict=("COLLAPSE" if gap>=8 else "DEAD" if gap<3 else "WEAK")
    out=dict(doc_tokens_est=ds["doc_tokens_est"],hash=ds["hash"],arms=results,
             gap_pp=gap,verdict=verdict,total_cost_rmb=round(budget.spent,4),
             primer_cost_rmb=round(sum(t["cost"] for t in traces if t["arm"]=="primer"),4))
    json.dump(out,open(os.path.join(here,"v8_probe_results.json"),"w"),indent=1)
    md=f"""# Experiment 8 probe — packed32 vs chunked8 quality (uniform-heavy citation)

Synthetic policy handbook ~{ds['doc_tokens_est']} tokens, 48 sections
(similar pairs as distractors), 256 tiny claims, truth = category+section.
Same uniform prefix first, serial primer, DeepSeek deepseek-flash,
conservative peak pricing. Hard stop RMB1.5.

| arm | n | strict | cat | section | missing | crosstalk | cost RMB | makespan s | cache hit |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
"""
    for arm,r in results.items():
        md+=f"| {arm} | {r['n']} | {r['strict']} | {r['cat_acc']} | {r['sec_acc']} | {r['missing']} | {r['crosstalk']} | {r['cost_rmb']} | {r['makespan_s']} | {r['cache_hit_rate']} |\n"
    md+=f"""
Gap chunked8 - packed32 strict: **{gap}pp**. Verdict: **{verdict}**
(gap >=8pp collapse worth exp8 quality redesign; <3pp dead).
Total conservative cost RMB {out['total_cost_rmb']} (primer {out['primer_cost_rmb']}).
Crosstalk = wrong section that equals a pack-mate's truth section.
Single synthetic document; probe only, not confirmatory.
"""
    open(os.path.join(here,"v8_probe_results.md"),"w").write(md)
    print(json.dumps(out,indent=1))

if __name__=="__main__":
    asyncio.run(main())
