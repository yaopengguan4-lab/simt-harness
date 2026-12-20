# simt-harness

**32 agents. One instruction stream.**

`simt-harness` is a concept and executable simulator for a SIMT-style agent
runtime: a group of agent lanes executes the same program in lockstep over
different data, with explicit active masks, branch divergence, reconvergence,
barriers, shuffles, reductions, and coalesced tool calls.

This is not another multi-agent chat framework. The unit of execution is not
an autonomous agent with its own loop. It is a **warp**: one shared program
counter, uniform state shared by every lane, and lane-local state for the data
each lane owns.

> Status: concept prototype. The simulator in this repository is deterministic
> and does not call a real model. It exists to make the execution semantics
> concrete and falsifiable before any production harness is built.

## Why SIMT for agents?

Many agent workloads run the same procedure over many items: files, claims,
test failures, log shards, tickets, prompts, or candidate patches. Today's
harnesses usually spawn independent agents or batch independent requests. That
duplicates shared context, hides where execution diverges, and makes tool-call
duplication an accident of scheduling rather than a property of the program.

A SIMT harness makes those costs explicit:

- **Shared instruction stream** — every lane executes the same kernel.
- **Active masks** — a branch disables lanes instead of forking new agents.
- **Divergence accounting** — divergent paths are serialized and measured.
- **Reconvergence** — lanes rejoin at a known program point.
- **Tool-call coalescing** — identical lane requests become one physical call.
- **Warp scheduling** — another warp can run while one waits on tools.
- **Occupancy metrics** — useful lane work is separated from masked-off work.

## Kernel sketch

```python
from simt_harness import Warp

warp = Warp(lanes=8)
diffs = warp.load([...])                 # one value per lane
risk = warp.model("classify_risk", diffs)

with warp.branch([score > 0.8 for score in risk]):
    warp.tool("run_tests", [diff.files for diff in diffs])

warp.barrier()
summary = warp.reduce(risk, op="collect")
print(warp.metrics())
```

The current simulator accepts Python callables as fake model/tool backends so
the semantics can be tested without network access or API keys.

## Run the example

```bash
python3 examples/review_kernel.py
python3 -m unittest discover -s tests -v
```

## Repository map

- [`docs/spec.md`](docs/spec.md) — execution model and instruction semantics
- [`docs/benchmark.md`](docs/benchmark.md) — how to falsify the concept
- [`simt_harness/`](simt_harness/) — deterministic simulator
- [`examples/review_kernel.py`](examples/review_kernel.py) — end-to-end example
- [`tests/`](tests/) — semantics tests

## Related work and distinction

SIMD-style concurrent agent workflows already exist; for example, C3Flow
describes transforming Claude Code into a SIMD-style concurrent compute engine
where each agent instance is an isolated, schedulable unit. This project asks a
narrower systems question: what happens if the harness itself adopts SIMT
execution semantics — shared program counter, active masks, divergence stacks,
reconvergence points, and coalescing — instead of treating each lane as an
independent agent loop?

If those mechanisms do not reduce duplicated context, duplicated tool calls,
or scheduling waste on real workloads, the concept should be rejected. The
benchmark plan is written to make that outcome visible.

## Roadmap

1. Deterministic simulator and formal semantics.
2. Python-embedded kernel DSL with typed lane values.
3. Trace format for masks, divergence, coalescing, and occupancy.
4. Batched model backend with shared-prefix accounting.
5. Tool runtime with coalescing, cancellation, and warp scheduling.
6. Benchmarks against independent-agent and naive batching baselines.

## License

MIT
