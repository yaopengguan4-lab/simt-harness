from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Metrics:
    instructions_issued: int = 0
    lane_instructions: int = 0
    masked_lane_instructions: int = 0
    branch_events: int = 0
    divergent_branch_events: int = 0
    barrier_events: int = 0
    model_vector_instructions: int = 0
    tool_vector_instructions: int = 0
    logical_tool_calls: int = 0
    physical_tool_calls: int = 0
    coalesced_tool_calls: int = 0


@dataclass
class Warp:
    """A fixed-width group of lanes executing one instruction stream.

    The simulator is intentionally deterministic. Model and tool backends are
    Python callables supplied by the caller; no network or real model is used.
    """

    lanes: int = 32
    model_backends: dict[str, Callable[[Any], Any]] = field(default_factory=dict)
    tool_backends: dict[str, Callable[[Any], Any]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.lanes <= 0:
            raise ValueError("lanes must be positive")
        self._mask_stack: list[list[bool]] = [[True] * self.lanes]
        self._metrics = Metrics()
        self.trace: list[dict[str, Any]] = []

    @property
    def active_mask(self) -> list[bool]:
        return list(self._mask_stack[-1])

    def _check_width(self, values: Sequence[Any], name: str) -> None:
        if len(values) != self.lanes:
            raise ValueError(f"{name} must contain exactly {self.lanes} values")

    def _issue(self, instruction: str, active: Sequence[bool]) -> None:
        active_count = sum(active)
        self._metrics.instructions_issued += 1
        self._metrics.lane_instructions += active_count
        self._metrics.masked_lane_instructions += self.lanes - active_count
        self.trace.append(
            {
                "instruction": instruction,
                "active_mask": [int(bit) for bit in active],
                "active_lanes": active_count,
            }
        )

    def load(self, values: Sequence[Any]) -> list[Any]:
        self._check_width(values, "load values")
        self._issue("LOAD", self._mask_stack[-1])
        return list(values)

    def model(self, name: str, values: Sequence[Any]) -> list[Any]:
        """Apply a fake model backend to active lanes only."""
        self._check_width(values, "model values")
        backend = self.model_backends.get(name)
        if backend is None:
            raise KeyError(f"no model backend registered for {name!r}")
        active = self._mask_stack[-1]
        self._issue(f"MODEL {name}", active)
        self._metrics.model_vector_instructions += 1
        return [backend(value) if is_active else None for value, is_active in zip(values, active)]

    def tool(self, name: str, arguments: Sequence[Any]) -> list[Any]:
        """Apply a tool to active lanes, coalescing identical arguments."""
        self._check_width(arguments, "tool arguments")
        backend = self.tool_backends.get(name)
        if backend is None:
            raise KeyError(f"no tool backend registered for {name!r}")
        active = self._mask_stack[-1]
        self._issue(f"TOOL {name}", active)
        self._metrics.tool_vector_instructions += 1

        cache: dict[str, Any] = {}
        results: list[Any] = []
        for argument, is_active in zip(arguments, active):
            if not is_active:
                results.append(None)
                continue
            self._metrics.logical_tool_calls += 1
            key = json.dumps(argument, sort_keys=True, default=repr)
            if key in cache:
                self._metrics.coalesced_tool_calls += 1
            else:
                cache[key] = backend(argument)
                self._metrics.physical_tool_calls += 1
            results.append(cache[key])
        return results

    @contextmanager
    def branch(self, predicate: Sequence[bool]) -> Iterable[None]:
        """Push an active mask for the branch body, then reconverge."""
        self._check_width(predicate, "branch predicate")
        parent = self._mask_stack[-1]
        child = [bool(p and c) for p, c in zip(parent, predicate)]
        self._metrics.branch_events += 1
        if any(child) and not all(child):
            self._metrics.divergent_branch_events += 1
        self.trace.append(
            {
                "instruction": "BRANCH",
                "active_mask": [int(bit) for bit in child],
                "active_lanes": sum(child),
            }
        )
        self._mask_stack.append(child)
        try:
            yield
        finally:
            self._mask_stack.pop()
            self.trace.append(
                {
                    "instruction": "RECONVERGE",
                    "active_mask": [int(bit) for bit in self._mask_stack[-1]],
                    "active_lanes": sum(self._mask_stack[-1]),
                }
            )

    def barrier(self) -> None:
        self._metrics.barrier_events += 1
        self._issue("BARRIER", self._mask_stack[-1])

    def shuffle(self, values: Sequence[Any], offset: int = 1) -> list[Any]:
        self._check_width(values, "shuffle values")
        active = self._mask_stack[-1]
        self._issue("SHUFFLE", active)
        return [
            values[(index + offset) % self.lanes] if is_active else None
            for index, is_active in enumerate(active)
        ]

    def reduce(self, values: Sequence[Any], op: str = "collect") -> Any:
        self._check_width(values, "reduce values")
        active = self._mask_stack[-1]
        self._issue(f"REDUCE {op}", active)
        selected = [value for value, is_active in zip(values, active) if is_active]
        if op == "collect":
            return selected
        if op == "sum":
            return sum(selected)
        if op == "min":
            return min(selected) if selected else None
        if op == "max":
            return max(selected) if selected else None
        if op == "any":
            return any(selected)
        if op == "all":
            return all(selected)
        raise ValueError(f"unsupported reduction: {op}")

    def metrics(self) -> dict[str, float | int]:
        possible = self._metrics.lane_instructions + self._metrics.masked_lane_instructions
        occupancy = self._metrics.lane_instructions / possible if possible else 0.0
        coalescing_rate = (
            self._metrics.coalesced_tool_calls / self._metrics.logical_tool_calls
            if self._metrics.logical_tool_calls
            else 0.0
        )
        return {
            "lanes": self.lanes,
            "instructions_issued": self._metrics.instructions_issued,
            "lane_instructions": self._metrics.lane_instructions,
            "masked_lane_instructions": self._metrics.masked_lane_instructions,
            "branch_events": self._metrics.branch_events,
            "divergent_branch_events": self._metrics.divergent_branch_events,
            "barrier_events": self._metrics.barrier_events,
            "model_vector_instructions": self._metrics.model_vector_instructions,
            "tool_vector_instructions": self._metrics.tool_vector_instructions,
            "logical_tool_calls": self._metrics.logical_tool_calls,
            "physical_tool_calls": self._metrics.physical_tool_calls,
            "coalesced_tool_calls": self._metrics.coalesced_tool_calls,
            "occupancy": round(occupancy, 4),
            "coalescing_rate": round(coalescing_rate, 4),
        }
