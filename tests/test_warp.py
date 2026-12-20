import unittest

from simt_harness import Warp


class WarpSemanticsTest(unittest.TestCase):
    def test_branch_masks_model_work_and_reconverges(self):
        calls = []
        warp = Warp(
            lanes=4,
            model_backends={"score": lambda value: calls.append(value) or value * 10},
        )
        values = warp.load([1, 2, 3, 4])
        with warp.branch([True, False, True, False]):
            scored = warp.model("score", values)
        self.assertEqual(scored, [10, None, 30, None])
        self.assertEqual(calls, [1, 3])
        self.assertEqual(warp.active_mask, [True, True, True, True])
        self.assertEqual(warp.metrics()["divergent_branch_events"], 1)

    def test_tool_calls_coalesce_identical_arguments(self):
        physical_calls = []
        warp = Warp(
            lanes=4,
            tool_backends={
                "lookup": lambda arg: physical_calls.append(arg) or {"arg": arg}
            },
        )
        args = warp.load(["a", "a", "b", "a"])
        results = warp.tool("lookup", args)
        self.assertEqual(len(results), 4)
        self.assertEqual(physical_calls, ["a", "b"])
        metrics = warp.metrics()
        self.assertEqual(metrics["logical_tool_calls"], 4)
        self.assertEqual(metrics["physical_tool_calls"], 2)
        self.assertEqual(metrics["coalesced_tool_calls"], 2)
        self.assertEqual(metrics["coalescing_rate"], 0.5)

    def test_shuffle_and_reduce(self):
        warp = Warp(lanes=4)
        values = warp.load([10, 20, 30, 40])
        self.assertEqual(warp.shuffle(values, offset=1), [20, 30, 40, 10])
        self.assertEqual(warp.reduce(values, op="sum"), 100)

    def test_width_mismatch_is_rejected(self):
        warp = Warp(lanes=3)
        with self.assertRaises(ValueError):
            warp.load([1, 2])


if __name__ == "__main__":
    unittest.main()
