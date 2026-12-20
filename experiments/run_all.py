"""Deterministic validation experiments for the SIMT agent execution model.

These experiments use the simulator and explicit cost models. They do not call
a real model and do not claim real-world latency or accuracy improvements.
Run from the repository root:

    python3 experiments/run_all.py
"""

from __future__ import annotations

import csv
import heapq
import sys
from collections import deque
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from simt_harness import Warp

OUT = Path(__file__).resolve().parent
LANES = 32


def divergence_sweep() -> list[dict]:
    """Measure occupancy when a branch splits a 32-lane warp.

    Kernel shape: LOAD, MODEL, conditional TOOL, BARRIER, REDUCE. As fewer
    lanes enter the conditional path, more of that vector instruction is
    masked off and occupancy falls.
    """
    rows = []
    for active in range(0, LANES + 1, 4):
        predicate = [index < active for index in range(LANES)]
        warp = Warp(
            lanes=LANES,
            model_backends={"classify": lambda value: value},
            tool_backends={"conditional_tool": lambda value: value},
        )
        values = warp.load(list(range(LANES)))
        warp.model("classify", values)
        with warp.branch(predicate):
            warp.tool("conditional_tool", values)
        warp.barrier()
        warp.reduce(values, op="collect")
        metrics = warp.metrics()
        serialized_paths = int(active > 0)
        rows.append(
            {
                "experiment": "divergence",
                "parameter": "conditional_lanes",
                "parameter_value": active,
                "conditional_fraction": round(active / LANES, 4),
                "occupancy": metrics["occupancy"],
                "masked_lane_instructions": metrics["masked_lane_instructions"],
                "serialized_branch_paths": serialized_paths,
                "divergent": int(0 < active < LANES),
            }
        )
    return rows


def coalescing_sweep() -> list[dict]:
    """Measure physical tool calls as argument duplication increases."""
    rows = []
    for unique in [32, 24, 16, 8, 4, 2, 1]:
        warp = Warp(lanes=LANES, tool_backends={"lookup": lambda value: value})
        arguments = warp.load([f"key-{index % unique}" for index in range(LANES)])
        warp.tool("lookup", arguments)
        metrics = warp.metrics()
        rows.append(
            {
                "experiment": "coalescing",
                "parameter": "unique_arguments",
                "parameter_value": unique,
                "duplicate_fraction": round(1 - unique / LANES, 4),
                "logical_tool_calls": metrics["logical_tool_calls"],
                "physical_tool_calls": metrics["physical_tool_calls"],
                "coalesced_tool_calls": metrics["coalesced_tool_calls"],
                "coalescing_rate": metrics["coalescing_rate"],
                "call_reduction": round(1 - metrics["physical_tool_calls"] / LANES, 4),
            }
        )
    return rows


def shared_prefix_accounting() -> list[dict]:
    """Compare token materialization under three explicit accounting models.

    Assumptions: 4,000 uniform tokens, 250 lane tokens. Independent agents
    materialize uniform+lane tokens per lane. SIMT materializes uniform once.
    Prompt-cache baseline writes uniform once and reads it per lane at 10% of
    the uniform token count, plus lane tokens. These are accounting units, not
    a claim about any provider's price.
    """
    uniform_tokens = 4000
    lane_tokens = 250
    cache_read_fraction = 0.10
    rows = []
    for lanes in [1, 2, 4, 8, 16, 32, 64]:
        independent = lanes * (uniform_tokens + lane_tokens)
        simt = uniform_tokens + lanes * lane_tokens
        prompt_cache = uniform_tokens + lanes * (
            cache_read_fraction * uniform_tokens + lane_tokens
        )
        rows.append(
            {
                "experiment": "shared_prefix",
                "parameter": "lanes",
                "parameter_value": lanes,
                "independent_tokens": independent,
                "simt_tokens": simt,
                "prompt_cache_tokens": int(prompt_cache),
                "simt_reduction_vs_independent": round(1 - simt / independent, 4),
                "simt_reduction_vs_prompt_cache": round(1 - simt / prompt_cache, 4),
            }
        )
    return rows


def _schedule_warps(warp_count: int, compute_cycles: int = 2, wait_cycles: int = 10) -> dict:
    """Discrete-event model of one issue slot shared by resident warps.

    Each warp runs compute -> wait -> compute -> wait -> compute. Compute
    occupies the single issue slot; waits overlap freely. This isolates latency
    hiding from tool throughput.
    """
    stages = [("compute", compute_cycles), ("wait", wait_cycles)] * 2 + [
        ("compute", compute_cycles)
    ]
    ready: deque[tuple[int, int]] = deque((warp_id, 0) for warp_id in range(warp_count))
    waiting: list[tuple[int, int, int]] = []  # wake time, warp id, next stage
    time = 0
    busy = 0
    finished = 0

    while finished < warp_count:
        while waiting and waiting[0][0] <= time:
            _, warp_id, stage = heapq.heappop(waiting)
            ready.append((warp_id, stage))
        if not ready:
            time = waiting[0][0]
            continue
        warp_id, stage = ready.popleft()
        kind, duration = stages[stage]
        if kind == "compute":
            busy += duration
            time += duration
            next_stage = stage + 1
            if next_stage == len(stages):
                finished += 1
            else:
                # The following stage is a wait; it starts after compute.
                wait_duration = stages[next_stage][1]
                heapq.heappush(waiting, (time + wait_duration, warp_id, next_stage + 1))
        else:  # pragma: no cover - waits are handled when compute completes
            heapq.heappush(waiting, (time + duration, warp_id, stage + 1))

    sequential = warp_count * sum(duration for _, duration in stages)
    return {
        "makespan": time,
        "sequential_makespan": sequential,
        "speedup_vs_sequential": round(sequential / time, 4),
        "issue_slot_utilization": round(busy / time, 4),
    }


def warp_scheduling() -> list[dict]:
    rows = []
    for warps in [1, 2, 4, 6, 8, 12, 16]:
        result = _schedule_warps(warps)
        rows.append(
            {
                "experiment": "warp_scheduling",
                "parameter": "resident_warps",
                "parameter_value": warps,
                **result,
            }
        )
    return rows


def _svg_line_chart(
    path: Path,
    title: str,
    x_label: str,
    y_label: str,
    series: list[tuple[str, list[tuple[float, float]], str]],
) -> None:
    width, height = 720, 420
    left, right, top, bottom = 70, 30, 55, 65
    plot_w = width - left - right
    plot_h = height - top - bottom
    xs = [x for _, points, _ in series for x, _ in points]
    ys = [y for _, points, _ in series for _, y in points]
    x_min, x_max = min(xs), max(xs)
    y_min, y_max = 0.0, max(ys) * 1.12 if max(ys) else 1.0

    def px(x: float) -> float:
        return left + (x - x_min) / (x_max - x_min or 1) * plot_w

    def py(y: float) -> float:
        return top + plot_h - (y - y_min) / (y_max - y_min or 1) * plot_h

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="white"/>',
        f'<text x="{width/2}" y="30" text-anchor="middle" font-family="sans-serif" font-size="20" font-weight="600">{title}</text>',
        f'<line x1="{left}" y1="{top + plot_h}" x2="{left + plot_w}" y2="{top + plot_h}" stroke="#333"/>',
        f'<line x1="{left}" y1="{top}" x2="{left}" y2="{top + plot_h}" stroke="#333"/>',
        f'<text x="{left + plot_w/2}" y="{height - 18}" text-anchor="middle" font-family="sans-serif" font-size="14">{x_label}</text>',
        f'<text x="20" y="{top + plot_h/2}" text-anchor="middle" transform="rotate(-90 20 {top + plot_h/2})" font-family="sans-serif" font-size="14">{y_label}</text>',
    ]
    for tick in range(6):
        value = y_min + (y_max - y_min) * tick / 5
        y = py(value)
        parts.append(
            f'<line x1="{left}" y1="{y:.1f}" x2="{left + plot_w}" y2="{y:.1f}" stroke="#e5e7eb"/>'
            f'<text x="{left - 8}" y="{y + 4:.1f}" text-anchor="end" font-family="sans-serif" font-size="11">{value:.2g}</text>'
        )
    legend_x = left + 12
    for label, points, color in series:
        coords = " ".join(f"{px(x):.1f},{py(y):.1f}" for x, y in points)
        parts.append(f'<polyline points="{coords}" fill="none" stroke="{color}" stroke-width="3"/>')
        for x, y in points:
            parts.append(f'<circle cx="{px(x):.1f}" cy="{py(y):.1f}" r="4" fill="{color}"/>')
        parts.append(
            f'<line x1="{legend_x}" y1="{top + 12}" x2="{legend_x + 24}" y2="{top + 12}" stroke="{color}" stroke-width="3"/>'
            f'<text x="{legend_x + 30}" y="{top + 16}" font-family="sans-serif" font-size="13">{label}</text>'
        )
        legend_x += 190
    parts.append("</svg>")
    path.write_text("\n".join(parts) + "\n", encoding="utf-8")


def write_outputs(all_rows: dict[str, list[dict]]) -> None:
    flat = [row for rows in all_rows.values() for row in rows]
    fieldnames = sorted({key for row in flat for key in row})
    # Keep experiment/parameter first for readability.
    fieldnames = ["experiment", "parameter", "parameter_value"] + [
        name for name in fieldnames if name not in {"experiment", "parameter", "parameter_value"}
    ]
    with (OUT / "results.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(flat)

    divergence = all_rows["divergence"]
    coalescing = all_rows["coalescing"]
    prefix = all_rows["shared_prefix"]
    scheduling = all_rows["warp_scheduling"]

    _svg_line_chart(
        OUT / "divergence.svg",
        "Branch divergence vs occupancy",
        "Fraction of lanes in conditional path",
        "Occupancy",
        [("occupancy", [(r["conditional_fraction"], r["occupancy"]) for r in divergence], "#2563eb")],
    )
    _svg_line_chart(
        OUT / "coalescing.svg",
        "Tool-call coalescing",
        "Unique tool arguments (32 lanes)",
        "Physical tool calls",
        [
            ("physical calls", [(r["parameter_value"], r["physical_tool_calls"]) for r in coalescing], "#dc2626"),
            ("logical calls", [(r["parameter_value"], r["logical_tool_calls"]) for r in coalescing], "#6b7280"),
        ],
    )
    _svg_line_chart(
        OUT / "scheduling.svg",
        "Warp scheduling latency hiding",
        "Resident warps",
        "Issue-slot utilization",
        [
            (
                "utilization",
                [(r["parameter_value"], r["issue_slot_utilization"]) for r in scheduling],
                "#059669",
            )
        ],
    )

    half = next(r for r in divergence if r["parameter_value"] == 16)
    prefix32 = next(r for r in prefix if r["parameter_value"] == 32)
    sched8 = next(r for r in scheduling if r["parameter_value"] == 8)
    results = f"""# Validation experiment results

These are deterministic simulator and cost-model experiments. They validate
execution semantics and identify where the abstraction can help or hurt; they
do not measure a real model, provider pricing, or end-to-end task accuracy.

Reproduce with:

```bash
python3 experiments/run_all.py
python3 -m unittest discover -s tests -v
```

## 1. Divergence sweep

Kernel: `LOAD -> MODEL -> conditional TOOL -> BARRIER -> REDUCE` on 32 lanes.

- All lanes enter the conditional path: occupancy
  {divergence[-1]["occupancy"]:.3f}.
- Half the lanes enter it: occupancy {half["occupancy"]:.3f} and
  {half["masked_lane_instructions"]} masked lane-instructions.
- No lanes enter it: occupancy {divergence[0]["occupancy"]:.3f}; the vector
  instruction is fully masked in this simulator.
- Interpretation: divergence does not fork agents, but masked lanes still
  occupy the warp. The runtime should expose occupancy so kernels with
  chronic low-active branches can be split, predicated, compacted, or routed
  to independent agents.

![Divergence chart](divergence.svg)

## 2. Coalescing sweep

With 32 lanes, physical tool calls equal the number of unique arguments in
this exact-match model: 32 unique arguments produce 32 physical calls, while
1 unique argument produces 1 physical call and a coalescing rate of
{coalescing[-1]["coalescing_rate"]:.3f}.

- Interpretation: coalescing is a workload property, not a guaranteed saving.
  It matters when lanes repeatedly request the same files, schemas, tests, or
  API records; it does nothing for fully unique arguments.

![Coalescing chart](coalescing.svg)

## 3. Shared-prefix accounting

Assumptions: 4,000 uniform tokens and 250 lane tokens. The prompt-cache
baseline writes the uniform prefix once and reads it per lane at 10% of its
token count. These are accounting units, not provider prices.

At 32 lanes:

- Independent agents: {prefix32["independent_tokens"]:,} tokens.
- SIMT shared prefix: {prefix32["simt_tokens"]:,} tokens
  ({prefix32["simt_reduction_vs_independent"]:.1%} fewer than independent).
- Prompt-cache baseline: {prefix32["prompt_cache_tokens"]:,} tokens.
- SIMT vs prompt-cache baseline:
  {prefix32["simt_reduction_vs_prompt_cache"]:.1%} fewer accounting units.

- Interpretation: ordinary prompt caching captures much of the shared-prefix
  benefit. SIMT must justify itself through execution semantics, coalescing,
  scheduling, and traceability, not prefix sharing alone.

## 4. Warp scheduling

Discrete-event model: each warp runs compute 2, wait 10, compute 2, wait 10,
compute 2. One issue slot executes compute; waits overlap.

- 1 resident warp: makespan {scheduling[0]["makespan"]}, issue-slot
  utilization {scheduling[0]["issue_slot_utilization"]:.1%}.
- 8 resident warps: makespan {sched8["makespan"]}, utilization
  {sched8["issue_slot_utilization"]:.1%}, speedup vs sequential warps
  {sched8["speedup_vs_sequential"]:.2f}x.
- Interpretation: resident warps can hide tool latency until the issue slot
  saturates. This is a scheduler model, not evidence that a real tool runtime
  has unlimited parallel capacity.

![Scheduling chart](scheduling.svg)

## What this does not prove

- Real model latency, accuracy, or cost improvements.
- That batched model inference preserves per-lane quality.
- That tool providers permit or benefit from coalesced calls.
- That kernel authoring is easier than independent agent loops.

The next validation step is a real-model microbenchmark against independent
agents and naive batching on the same tasks, model, tools, and success
criteria.
"""
    (OUT / "results.md").write_text(results, encoding="utf-8")


def main() -> None:
    all_rows = {
        "divergence": divergence_sweep(),
        "coalescing": coalescing_sweep(),
        "shared_prefix": shared_prefix_accounting(),
        "warp_scheduling": warp_scheduling(),
    }
    write_outputs(all_rows)
    for name, rows in all_rows.items():
        print(f"{name}: {len(rows)} rows")
    print(f"wrote {OUT / 'results.csv'}")
    print(f"wrote {OUT / 'results.md'}")


if __name__ == "__main__":
    main()
