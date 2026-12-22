"""Directional grouping of calibrated port counters."""

import unittest

from ubperf.analysis.flows import flow_groups


def leg(a, b, size=2**24, status="calibrated"):
    return dict(source=f"npu:{a}:1:{b}", target=f"npu:{b}:1:{a}", tx=size, rx=size, status=status)


class FlowTests(unittest.TestCase):
    def test_seven_routes_in_each_direction(self):
        paths = [leg(0, 1)]
        for mid in range(2, 8):
            paths.extend([leg(0, mid), leg(mid, 1)])
        paths += [
            dict(p, source=p["target"], target=p["source"], tx=65536, rx=65536) for p in paths
        ]
        groups = flow_groups(paths)
        self.assertEqual(groups[0]["target"], "npu:1")
        for a, b in [(0, 1), (1, 0)]:
            routes = next(
                g["routes"]
                for g in groups
                if (g["source"], g["target"]) == (f"npu:{a}", f"npu:{b}")
            )
            self.assertEqual(sorted(map(len, routes)), [1] + [2] * 6)
            self.assertEqual(len({i for r in routes for i in r}), 13)

    def test_no_inference(self):
        for paths in [
            [leg(0, 1), leg(0, 2)],
            [leg(0, 2), leg(2, 1), leg(2, 3)],
            [leg(0, 2), leg(2, 1), leg(3, 2)],
            [leg(0, 2), leg(2, 1, 2**23)],
            [leg(0, 2, 100), leg(2, 1, 100)],
            [leg(0, 2), leg(2, 0)],
            [leg(0, 2), leg(2, 3), leg(3, 1)],
        ]:
            with self.subTest(paths=paths):
                self.assertTrue(all(len(r) == 1 for g in flow_groups(paths) for r in g["routes"]))

    def test_uncertain_pairs_excluded(self):
        self.assertEqual(flow_groups([leg(0, 1, status=s) for s in ("candidate", "mismatch")]), [])
