#!/usr/bin/env python3
"""Real-API pilot for simt-harness (DeepSeek, OpenAI-compatible).

Arms: B concurrent independent, C strong baseline (cache-aware prefix +
tool dedup), D packed batching, E SIMT-full (mask + coalescing + barrier).
Budget guard uses conservative peak RMB prices and hard-stops at the cap.
Key sources: DEEPSEEK_API_KEY env, or --muse-connector (surrogate exchange).
"""
import argparse, asyncio, json, os, random, re, statistics, sys, time
import urllib.request, urllib.error
from collections import Counter, defaultdict

MODEL = "deepseek-flash"
API = "https://api.deepseek.com/chat/completions"
# Conservative peak prices, RMB per 1M tokens (flash): cache hit/miss/output.
PRICE = {"hit": 0.04, "miss": 2.0, "out": 8.0}

UNIFORM = """You are a CI failure triage engine for a Python monorepo.
Repository layout: src/auth/, src/billing/, src/search/, src/importer/,
src/scheduler/, src/cache/, src/api/, src/worker/. Tests live in tests/.
Classify each failing test into exactly one category:
regression, api_misuse, fixture_env, flaky_order, timeout, dependency.
Rules: regression = recent code change broke correct behavior;
api_misuse = test or caller uses an API against its contract;
fixture_env = fixture, seed data, or environment setup is wrong;
flaky_order = passes alone, fails depending on test order or shared state;
timeout = exceeds time budget without assertion failure;
dependency = third-party library version/behavior change.
Identify the culprit file and symbol. If the stack trace alone is not
enough to be confident, set needs_evidence=true and request read_file
for the single most relevant file. Output ONLY a JSON object:
{"category": "...", "culprit_file": "...", "culprit_symbol": "...",
 "confidence": 0.0, "needs_evidence": true/false,
 "tool_path": "src/... or null"}
No markdown, no explanation."""

# 8 root-cause templates; variants share culprit files (natural duplication).
TEMPLATES = [
    dict(cat="regression", file="src/billing/invoice.py", sym="apply_discount",
         err="AssertionError: assert total == 90.0, got 100.0",
         trace="tests/test_billing.py::test_discount -> invoice.py:apply_discount",
         note="discount branch changed in commit a1b2c3 yesterday"),
    dict(cat="regression", file="src/search/rank.py", sym="normalize_scores",
         err="AssertionError: top result id 7 != expected 3",
         trace="tests/test_search.py::test_ranking -> rank.py:normalize_scores",
         note="score normalization rewritten last week"),
    dict(cat="api_misuse", file="src/api/client.py", sym="Client.get",
         err="TypeError: get() missing required keyword-only argument 'timeout'",
         trace="tests/test_api.py::test_fetch -> client.py:Client.get",
         note="timeout became keyword-only in v2.4, callers not updated"),
    dict(cat="fixture_env", file="tests/conftest.py", sym="seed_users",
         err="IntegrityError: UNIQUE constraint failed: users.email",
         trace="tests/test_auth.py::test_login -> conftest.py:seed_users",
         note="fixture inserts duplicate admin user when DB not reset"),
    dict(cat="flaky_order", file="src/cache/store.py", sym="Store.clear",
         err="AssertionError: assert cache.get('k') is None, got 'v'",
         trace="tests/test_cache.py::test_isolation -> store.py:Store.clear",
         note="passes alone; fails after test_warm_cache runs first"),
    dict(cat="timeout", file="src/importer/loader.py", sym="load_csv",
         err="TimeoutError: test exceeded 30s budget (took 47s)",
         trace="tests/test_importer.py::test_big_file -> loader.py:load_csv",
         note="no assertion failure; row-by-row commit on 50k rows"),
    dict(cat="dependency", file="src/worker/queue.py", sym="enqueue",
         err="AttributeError: module 'redis' has no attribute 'StrictRedis'",
         trace="tests/test_worker.py::test_enqueue -> queue.py:enqueue",
         note="redis-py upgraded 4.x -> 5.x in requirements"),
    dict(cat="regression", file="src/scheduler/cron.py", sym="next_run",
         err="AssertionError: next_run('0 0 * * 1') == Tue, expected Mon",
         trace="tests/test_scheduler.py::test_weekly -> cron.py:next_run",
         note="weekday offset changed in DST fix commit d4e5f6"),
]
EVIDENCE = {t["file"]: f"# {t['file']}\ndef {t['sym'].split('.')[-1]}(...):\n"
            f"    # recent change: {t['note']}\n    ...\n" for t in TEMPLATES}
EVIDENCE["tests/conftest.py"] = "# tests/conftest.py\ndef seed_users(db):\n    # inserts admin twice if DB not reset\n    ...\n"

def make_cases(n, seed=7):
    rng = random.Random(seed); cases = []
    for i in range(n):
        t = TEMPLATES[i % len(TEMPLATES)]
        cases.append(dict(id=i, warp=i // 32, lane=i % 32,
            test=f"tests/test_{t['file'].split('/')[-1].replace('.py','')}.py::test_case_{i}",
            error=t["err"], trace=t["trace"],
            history=f"passed 14/14 runs before; variant seed {rng.randint(100,999)}",
            truth_cat=t["cat"], truth_file=t["file"]))
    rng.shuffle(cases)
    for j, c in enumerate(cases): c["warp"], c["lane"] = j // 32, j % 32
    return cases

class Budget:
    def __init__(self, cap): self.cap, self.spent, self.lock = cap, 0.0, asyncio.Lock()
    async def charge(self, usage):
        hit = usage.get("prompt_cache_hit_tokens", 0)
        miss = usage.get("prompt_cache_miss_tokens",
                         usage.get("prompt_tokens", 0) - hit)
        out = usage.get("completion_tokens", 0)
        cost = (hit*PRICE["hit"] + miss*PRICE["miss"] + out*PRICE["out"]) / 1e6
        async with self.lock:
            self.spent += cost
            if self.spent > self.cap: raise RuntimeError(f"BUDGET CAP {self.cap} exceeded: {self.spent:.4f}")
        return cost

def build_request(messages, max_tokens=220):
    return {"model": MODEL, "messages": messages, "temperature": 0,
            "max_tokens": max_tokens, "stream": False,
            "thinking": {"type": "disabled"},
            "response_format": {"type": "json_object"}}

def http_call(payload, muse_connector, timeout=90):
    data = json.dumps(payload).encode()
    req = urllib.request.Request(API, data=data,
        headers={"Content-Type": "application/json"})
    if muse_connector:
        sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
        from dynamic_credentials import add_surrogate_to_request
        add_surrogate_to_request(req, "custom.deepseek",
                                 allowed_hosts=["api.deepseek.com"])
    else:
        req.add_header("Authorization", f"Bearer {os.environ['DEEPSEEK_API_KEY']}")
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a): raise RuntimeError("redirect refused")
    with urllib.request.build_opener(NoRedirect()).open(req, timeout=timeout) as r:
        return json.loads(r.read())

async def call(payload, sem, budget, traces, arm, meta, mock, muse_connector):
    async with sem:
        t0 = time.monotonic()
        if mock:
            await asyncio.sleep(0.01)
            resp = {"choices": [{"message": {"content": json.dumps(
                {"category": "regression", "culprit_file": "src/billing/invoice.py",
                 "culprit_symbol": "apply_discount", "confidence": 0.5,
                 "needs_evidence": False, "tool_path": None})}}],
                "usage": {"prompt_tokens": 500, "completion_tokens": 60,
                          "prompt_cache_hit_tokens": 0, "prompt_cache_miss_tokens": 500}}
        else:
            resp = await asyncio.to_thread(http_call, payload, muse_connector)
        dt = time.monotonic() - t0
        usage = resp.get("usage", {})
        cost = await budget.charge(usage) if not mock else 0.0
        traces.append(dict(arm=arm, latency=dt, cost=cost, usage=usage, **meta))
        return resp["choices"][0]["message"]["content"]

def parse_json(text):
    try: return json.loads(text)
    except Exception:
        m = re.search(r"\{.*\}", text or "", re.S)
        return json.loads(m.group(0)) if m else {}

def case_text(c):
    return (f"Failing test: {c['test']}\nError: {c['error']}\n"
            f"Trace: {c['trace']}\nHistory: {c['history']}")

async def run_lane(c, arm, sem, budget, traces, mock, muse, cache_aware, tool_cache):
    if cache_aware:
        msgs = [{"role": "system", "content": UNIFORM},
                {"role": "user", "content": case_text(c)}]
    else:  # lane first: defeats prefix cache, ordinary independent agent
        msgs = [{"role": "user", "content": case_text(c) + "\n\n" + UNIFORM}]
    out = parse_json(await call(build_request(msgs), sem, budget, traces,
                                arm, {"case": c["id"], "stage": 1}, mock, muse))
    logical = physical = 0
    if out.get("needs_evidence") and out.get("tool_path"):
        logical = 1
        path = out["tool_path"]
        if tool_cache is not None and path in tool_cache:
            evidence = tool_cache[path]
        else:
            physical = 1
            evidence = EVIDENCE.get(path, f"# {path}\n(no such file)\n")
            if tool_cache is not None: tool_cache[path] = evidence
        msgs2 = [{"role": "system", "content": UNIFORM},
                 {"role": "user", "content": case_text(c) +
                  f"\n\nEvidence from read_file({path}):\n{evidence}\n"
                  "Revise your JSON answer. needs_evidence must be false."}]
        out = parse_json(await call(build_request(msgs2), sem, budget, traces,
                                    arm, {"case": c["id"], "stage": 2}, mock, muse))
    return out, logical, physical

async def arm_independent(cases, arm, sem, budget, traces, mock, muse, cache_aware, dedup):
    t0 = time.monotonic()
    tool_cache = {} if dedup else None
    if cache_aware and not mock:  # primer to warm prefix cache
        await run_lane(cases[0], arm + "-primer", sem, budget, traces, mock, muse, True, tool_cache)
    results = await asyncio.gather(*[
        run_lane(c, arm, sem, budget, traces, mock, muse, cache_aware, tool_cache)
        for c in cases])
    return results, time.monotonic() - t0

async def arm_simt(cases, sem, budget, traces, mock, muse):
    """Warp kernel: MODEL -> BRANCH tool (mask+coalesce) -> MODEL -> REDUCE."""
    t0 = time.monotonic(); results = [None] * len(cases)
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
        masked += len(lanes) - len(active)
        # coalesce exact tool arguments across active lanes
        paths = {o["tool_path"] for _, o in active}
        logical += len(active); physical += len(paths)
        evidence = {p: EVIDENCE.get(p, f"# {p}\n(no such file)\n") for p in paths}
        async def revise(c, o):
            p = o["tool_path"]
            msgs = [{"role": "system", "content": UNIFORM},
                    {"role": "user", "content": case_text(c) +
                     f"\n\nEvidence from read_file({p}):\n{evidence[p]}\n"
                     "Revise your JSON answer. needs_evidence must be false."}]
            return parse_json(await call(build_request(msgs), sem, budget,
                              traces, "E", {"case": c["id"], "stage": 2}, mock, muse))
        revised = await asyncio.gather(*[revise(c, o) for c, o in active])
        rev = {c["id"]: r for (c, _), r in zip(active, revised)}
        for c, o in zip(lanes, outs):
            results[cases.index(c)] = (rev.get(c["id"], o),
                1 if c["id"] in rev else 0, 0)
    return results, time.monotonic() - t0, dict(logical=logical, physical=physical, masked=masked)

async def arm_packed(cases, sem, budget, traces, mock, muse):
    t0 = time.monotonic(); results = [None] * len(cases)
    for w in sorted(set(c["warp"] for c in cases)):
        lanes = [c for c in cases if c["warp"] == w]
        items = "\n\n".join(f"[item {c['id']}]\n{case_text(c)}" for c in lanes)
        prompt = (UNIFORM + f"\n\nClassify all {len(lanes)} items. Output ONLY "
                  '{"results": [{"id": 0, ...same fields...}, ...]} '
                  "with one entry per item, id matching the item number.\n\n" + items)
        text = await call(build_request([{"role": "user", "content": prompt}],
                                        max_tokens=4000),
                          sem, budget, traces, "D", {"warp": w, "stage": 1}, mock, muse)
        parsed = parse_json(text)
        by_id = {r.get("id"): r for r in parsed.get("results", []) if isinstance(r, dict)}
        for c in lanes:
            results[cases.index(c)] = (by_id.get(c["id"], {}), 0, 0)
    return results, time.monotonic() - t0

def score(cases, results):
    ok_cat = ok_file = schema = 0
    for c, (o, _, _) in zip(cases, results):
        if o.get("category"): schema += 1
        if o.get("category") == c["truth_cat"]: ok_cat += 1
        if o.get("culprit_file") == c["truth_file"]: ok_file += 1
    n = len(cases)
    return dict(schema_rate=schema/n, category_acc=ok_cat/n, file_acc=ok_file/n,
                success=ok_cat)  # success = correct category

async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", type=int, default=64)
    ap.add_argument("--budget-rmb", type=float, default=10.0)
    ap.add_argument("--concurrency", type=int, default=16)
    ap.add_argument("--mock", action="store_true")
    ap.add_argument("--muse-connector", action="store_true")
    ap.add_argument("--out", default="experiments/api/pilot_results.json")
    args = ap.parse_args()
    cases = make_cases(args.cases)
    budget, traces = Budget(args.budget_rmb), []
    sem = asyncio.Semaphore(args.concurrency)
    summary = {}
    arms = {}
    arms["B"], tb = await arm_independent(cases, "B", sem, budget, traces,
                                          args.mock, args.muse_connector, False, False)
    arms["C"], tc = await arm_independent(cases, "C", sem, budget, traces,
                                          args.mock, args.muse_connector, True, True)
    arms["D"], td = await arm_packed(cases, sem, budget, traces,
                                     args.mock, args.muse_connector)
    arms["E"], te, simt_extra = await arm_simt(cases, sem, budget, traces,
                                               args.mock, args.muse_connector)
    times = {"B": tb, "C": tc, "D": td, "E": te}
    for arm, results in arms.items():
        tr = [t for t in traces if t["arm"] == arm]
        cost = sum(t["cost"] for t in tr)
        sc = score(cases, results)
        summary[arm] = dict(
            makespan_s=round(times[arm], 2), requests=len(tr),
            input_tokens=sum(t["usage"].get("prompt_tokens", 0) for t in tr),
            cache_hit_tokens=sum(t["usage"].get("prompt_cache_hit_tokens", 0) for t in tr),
            output_tokens=sum(t["usage"].get("completion_tokens", 0) for t in tr),
            cost_rmb=round(cost, 4),
            cost_per_success_rmb=round(cost / max(sc["success"], 1), 5),
            logical_tools=sum(r[1] for r in results),
            physical_tools=sum(r[2] for r in results), **sc)
    summary["E"].update(simt_extra)
    summary["E"]["physical_tools"] = simt_extra["physical"]
    summary["_meta"] = dict(cases=len(cases), model=MODEL, mock=args.mock,
                            total_cost_rmb=round(budget.spent, 4),
                            budget_cap_rmb=args.budget_rmb,
                            price_rmb_per_1m_peak=PRICE)
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w") as f:
        json.dump(dict(summary=summary, traces=traces), f, indent=1)
    print(json.dumps(summary, indent=1))

if __name__ == "__main__":
    asyncio.run(main())
