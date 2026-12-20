"""Deterministic example: one review kernel executed by eight lanes."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from simt_harness import Warp


def classify_risk(diff: dict) -> float:
    return min(1.0, diff["changed_lines"] / 500 + (0.35 if diff["touches_auth"] else 0.0))


def run_tests(files: list[str]) -> dict:
    return {"files": files, "status": "passed"}


def main() -> None:
    diffs = [
        {"id": "a", "changed_lines": 40, "touches_auth": False, "files": ["api.py"]},
        {"id": "b", "changed_lines": 320, "touches_auth": True, "files": ["auth.py"]},
        {"id": "c", "changed_lines": 90, "touches_auth": False, "files": ["api.py"]},
        {"id": "d", "changed_lines": 410, "touches_auth": False, "files": ["db.py"]},
        {"id": "e", "changed_lines": 25, "touches_auth": False, "files": ["docs.md"]},
        {"id": "f", "changed_lines": 280, "touches_auth": True, "files": ["auth.py"]},
        {"id": "g", "changed_lines": 130, "touches_auth": False, "files": ["worker.py"]},
        {"id": "h", "changed_lines": 60, "touches_auth": False, "files": ["api.py"]},
    ]

    warp = Warp(
        lanes=len(diffs),
        model_backends={"classify_risk": classify_risk},
        tool_backends={"run_tests": run_tests},
    )

    lane_diffs = warp.load(diffs)
    risk = warp.model("classify_risk", lane_diffs)

    with warp.branch([score > 0.8 for score in risk]):
        test_results = warp.tool("run_tests", [diff["files"] for diff in lane_diffs])

    warp.barrier()
    collected_risk = warp.reduce(risk, op="collect")

    print("risk:", [round(score, 2) for score in collected_risk])
    print("test results:", test_results)
    print("metrics:", json.dumps(warp.metrics(), indent=2))
    print("trace:")
    for event in warp.trace:
        mask = "".join(str(bit) for bit in event["active_mask"])
        print(f"  {event['instruction']:<24} mask={mask}")


if __name__ == "__main__":
    main()
