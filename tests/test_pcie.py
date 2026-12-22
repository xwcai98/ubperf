import tempfile
import unittest
from pathlib import Path

from ubperf.topology import pcie


def port(rate=32, current=32, width=4):
    return dict(max_rate=rate, current_rate=current, max_width=4, current_width=width)


class Pcie(unittest.TestCase):
    def test_limit_and_negotiation(self):
        for up, down, reason in [
            (port(), port(), "正常"),
            (port(current=16), port(16, 16), "SSD 限制"),
            (port(16, 16), port(current=16), "上游端口限制"),
            (port(current=16), port(current=16), "链路降速"),
            (port(width=2), port(width=2), "链路降宽"),
            (port(32, 16, 2), port(32, 16, 2), "链路降速、链路降宽"),
            (port(), port(current=16), "速率读数不一致"),
            ({}, port(), "未知"),
        ]:
            with self.subTest(reason=reason):
                self.assertEqual(pcie.diagnose(up, down, True)["status"], reason)

    def test_shared_uplink(self):
        routes = {
            "nvme0": ["root", "switch", "a", "disk0"],
            "nvme1": ["root", "switch", "b", "disk1"],
        }
        ports = {addr: port() for route in routes.values() for addr in route}
        edges = pcie.paths(dict(nvme=routes, pcie_ports=ports))["nvme0"]
        self.assertEqual(len(edges), 2)
        self.assertEqual(edges[0]["shared"], ["nvme0"])
        self.assertEqual(edges[1]["shared"], ["nvme0", "nvme1"])
        self.assertAlmostEqual(edges[1]["downstream"], 31.51, places=2)
        self.assertAlmostEqual(edges[1]["capacity"], 15.75, places=2)

    def test_sysfs(self):
        with tempfile.TemporaryDirectory() as tmp:
            node = Path(tmp) / "bus/pci/devices/0000:91:00.0"
            node.mkdir(parents=True)
            for k, v in dict(
                max_link_speed="16.0 GT/s PCIe",
                max_link_width="4",
                current_link_speed="Unknown",
                current_link_width="0",
            ).items():
                (node / k).write_text(v)
            data = dict(nvme={"nvme0": [node.name]})
            data["pcie_ports"] = pcie.snapshot(data["nvme"], Path(tmp))
            pcie.validate_ports(data)
            self.assertEqual(data["pcie_ports"][node.name], dict(max_rate=16, max_width=4))
            data["pcie_ports"][node.name]["max_rate"] = -1
            with self.assertRaises(ValueError):
                pcie.validate_ports(data)
