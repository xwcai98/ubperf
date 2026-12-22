"""Device discovery, Host path matching and RDMA locality."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tests.samples import FIXTURES
from ubperf import topology
from ubperf.topology.calibration import calibrate
from ubperf.topology.coverage import coverage, uncalibrated
from ubperf.topology.inventory import device_topology
from ubperf.topology.locality import locality, nvme_details, validate_locality
from ubperf.topology.matching import paired

PAYLOAD = 10000 * 65536
HOST = ("host:0:1:5", "host:0:1:6")
NPU = ("npu:2:1:4", "npu:2:1:7")


def window(tx, rx):
    rows = [dict(port=p, tx_business_bytes=n * 65536) for p, n in zip(HOST, tx)]
    rows.extend(dict(port=p, rx_business_bytes=n * 65536) for p, n in zip(NPU, rx))
    return dict(rows=rows, exit_code=0)


class DeviceTopology(unittest.TestCase):
    def test_driver_matrices(self):
        fixtures = Path(__file__).parent / "fixtures"
        expected = topology.load(FIXTURES / "topology.json")["ub_pairs"]
        server = device_topology((fixtures / "server-25.6.rc3.1.txt").read_text())
        self.assertEqual(server, (expected, {}))
        pairs, nics = device_topology((fixtures / "pod-25.1.rc5.txt").read_text())
        self.assertEqual(pairs, expected)
        self.assertEqual(set(nics), {f"NIC{i}" for i in range(4)})
        for i in range(4):
            nic = nics[f"NIC{i}"]
            self.assertEqual(nic["interfaces"], [f"hrn5_{2 * i}", f"hrn5_{2 * i + 1}"])
            self.assertEqual(nic["ub_npus"], list(range(8)))
            self.assertEqual(nic["peers"], {k: "NA" for k in nics if k != f"NIC{i}"})

    def test_interleaved_nic_and_non_ub_cells(self):
        table = """NPU0 NIC1 NPU3 CPU Affinity
        NPU0 X UB UB 0-95
        NIC1 UB X NA
        NPU3 UB NA X 0-95
        NIC1: hrn5_2"""
        pairs, nics = device_topology(table)
        self.assertEqual(pairs, [[0, 3]])
        self.assertEqual(nics, {"NIC1": {"interfaces": ["hrn5_2"], "ub_npus": [0]}})

    def test_bad_nic_metadata(self):
        data = topology.load(FIXTURES / "topology.json")
        for name, interfaces, ids in [
            ("NIC0", ["<bad>"], [1]),
            ("invalid", [], []),
            ("NIC1", [], [1, 1]),
            ("NIC1", [], [-1]),
        ]:
            data["nics"] = {name: dict(interfaces=interfaces, ub_npus=ids)}
            with self.assertRaisesRegex(ValueError, "NIC"):
                topology.validate(data)

    def test_sparse_npu_ids_and_non_ub_cells(self):
        table = """NPU2 NPU4 NPU7 CPU Affinity
        NPU2 X UB PCIe 0-95
        NPU4 UB X UB 0-95
        NPU7 PCIe UB X 0-95"""
        self.assertEqual(device_topology(table), ([[2, 4], [4, 7]], {}))


class Split(unittest.TestCase):
    def setUp(self):
        self.base = dict(
            schema="ubperf/topology/1",
            machine="a" * 24,
            ports=dict.fromkeys(HOST + NPU, "up"),
            links=[],
        )
        self.trace = dict(
            machine=self.base["machine"],
            probe=dict(
                verified=True,
                source="host",
                destination="npu:2",
                payloads=[PAYLOAD, 2 * PAYLOAD],
            ),
        )

    def calibrate(self, second):
        first = window([5100, 5200], [5201, 5101])
        with patch("ubperf.topology.calibration.analyze", return_value=[first, second]):
            return calibrate(self.base, self.trace)

    def test_missing_host_and_peer(self):
        links = [
            dict(a=HOST[0], b=NPU[0]),
            dict(a=HOST[1], b=NPU[1]),
            dict(a=NPU[0], b="npu:0:0:2"),
        ]
        self.assertEqual(uncalibrated([(0, 2), (1, 2), (0, 0), (2, 2)], links), [(1, 2), (0, 0)])

    def test_partial_split_retry(self):
        second = window([10200, 10400], [10401, 10201])
        self.base = self.calibrate(second)
        self.base["links"].pop()
        self.base["failures"] = [dict(a=2, b=2, reason="busy")]
        self.assertTrue(coverage(self.base)["host"]["pending"][0]["partial"])
        self.assertEqual(uncalibrated([(2, 2)], self.base["links"]), [(2, 2)])
        updated = self.calibrate(second)
        self.assertEqual(coverage(updated)["host"]["complete"], 1)
        self.assertEqual(coverage(updated)["host"]["port_pairs"], 2)
        self.assertEqual(updated["failures"], [])
        self.assertFalse(uncalibrated([(2, 2)], updated["links"]))

    def test_single_path_error_boundary(self):
        rows = window([12500, 0], [12250, 0])["rows"]
        self.assertEqual(list(paired(rows, "host", "npu:2", PAYLOAD)), [(HOST[0], NPU[0])])
        rows[2]["rx_business_bytes"] -= 1
        with self.assertRaises(ValueError):
            paired(rows, "host", "npu:2", PAYLOAD)

    def test_reject_cross_socket_and_extra_leg(self):
        rows = window([5100, 5200], [5200, 5100])["rows"]
        extra = dict(port="host:1:1:5", tx_business_bytes=5100 * 65536)
        for candidates in ([extra, *rows[1:]], [extra, *rows]):
            with self.assertRaises(ValueError):
                paired(candidates, "host", "npu:2", PAYLOAD)

    def test_split_gap_must_exceed_noise_floor(self):
        rows = window([5100, 5100], [5100, 5100])["rows"]
        rows[1]["tx_business_bytes"] += 16384
        rows[3]["rx_business_bytes"] += 16384
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            paired(rows, "host", "npu:2", PAYLOAD)
        rows[1]["tx_business_bytes"] += 1
        rows[3]["rx_business_bytes"] += 1
        self.assertEqual(len(paired(rows, "host", "npu:2", PAYLOAD)), 2)

    def test_two_stable_paths(self):
        data = self.calibrate(window([10200, 10400], [10401, 10201]))
        self.assertEqual([(p["a"], p["b"]) for p in data["links"]], list(zip(HOST, reversed(NPU))))
        self.assertTrue(all(p["split"] for p in data["links"]))

    def test_reject_ambiguous_unstable_or_incomplete_split(self):
        for tx, rx in [
            ([10300, 10304], [10305, 10299]),
            ([10300, 10300], [10300, 10300]),
            ([10200, 10400], [10200, 10400]),
            ([12000, 8600], [8600, 12000]),
            ([6100, 6200], [6200, 6100]),
            ([10200, 10400], [10400, 10300]),
        ]:
            with self.subTest(tx=tx, rx=rx), self.assertRaises(ValueError):
                self.calibrate(window(tx, rx))
            self.assertEqual(self.base["links"], [])


class Locality(unittest.TestCase):
    def test_nvme_controller_with_two_namespaces(self):
        with tempfile.TemporaryDirectory() as tmp:
            ctrl = Path(tmp) / "class/nvme/nvme0"
            (ctrl / "device").mkdir(parents=True)
            for namespace in ("nvme0n1", "nvme0n2"):
                (ctrl / namespace).mkdir()
            (ctrl / "model").write_text("Test SSD")
            (ctrl / "device/numa_node").write_text("-1")
            self.assertEqual(nvme_details(["nvme0"], Path(tmp)), {"nvme0": {"model": "Test SSD"}})
            (ctrl / "device/numa_node").write_text("2")
            self.assertEqual(nvme_details(["nvme0"], Path(tmp))["nvme0"]["numa"], 2)

    def test_nic_on_cpu_with_inactive_port(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            node = root / "devices/system/node/node3"
            node.mkdir(parents=True)
            (node / "cpulist").write_text("288-383")
            (node / "distance").write_text("20 20 15 10")
            cpu = root / "devices/system/cpu/cpu288/topology"
            cpu.mkdir(parents=True)
            (cpu / "physical_package_id").write_text("1")
            path = root / "devices/ub_bus_controller1/00002/00014"
            (path / "net/ens1f0").mkdir(parents=True)
            (path / "numa").write_text("0x03")
            ib = root / "class/infiniband/hrn5_2"
            (ib / "ports/1").mkdir(parents=True)
            (ib / "ports/1/state").write_text("1: DOWN")
            (ib / "device").symlink_to(path)
            nics = {"NIC1": {"interfaces": ["hrn5_2", "hrn5_3"]}}
            nodes = locality(nics, root)
            self.assertEqual(nodes["3"], dict(socket=1, distances=[20, 20, 15, 10]))
            self.assertEqual(
                nics["NIC1"]["details"],
                {"hrn5_2": dict(numa=3, controller=1, net=["ens1f0"], states=["DOWN"])},
            )
            validate_locality(dict(nics=nics, numa=nodes))
            nics["NIC1"]["details"]["hrn5_2"]["net"] = ["<bad>"]
            with self.assertRaises(ValueError):
                validate_locality(dict(nics=nics))
