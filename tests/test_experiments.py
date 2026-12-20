import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "run_all", ROOT / "experiments" / "run_all.py"
)
run_all = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(run_all)


class ExperimentTest(unittest.TestCase):
    def test_divergence_even_split_lowers_occupancy(self):
        rows = run_all.divergence_sweep()
        even = next(row for row in rows if row["parameter_value"] == 16)
        uniform = rows[-1]
        self.assertEqual(even["serialized_branch_paths"], 1)
        self.assertLess(even["occupancy"], uniform["occupancy"])

    def test_coalescing_physical_calls_equal_unique_arguments(self):
        for row in run_all.coalescing_sweep():
            self.assertEqual(row["physical_tool_calls"], row["parameter_value"])

    def test_shared_prefix_beats_independent_at_32_lanes(self):
        row = next(
            row
            for row in run_all.shared_prefix_accounting()
            if row["parameter_value"] == 32
        )
        self.assertLess(row["simt_tokens"], row["independent_tokens"])
        self.assertLess(row["simt_tokens"], row["prompt_cache_tokens"])

    def test_more_resident_warps_hide_latency(self):
        rows = run_all.warp_scheduling()
        self.assertGreater(
            rows[-1]["issue_slot_utilization"], rows[0]["issue_slot_utilization"]
        )
        self.assertGreater(rows[-1]["speedup_vs_sequential"], 1)


if __name__ == "__main__":
    unittest.main()
