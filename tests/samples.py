import json
from pathlib import Path

FIXTURES = Path(__file__).resolve().parent.parent / "examples/data"
HOST = "host:1:1:7"
NPU = "npu:0:0:0"


def example(name="duplex"):
    return json.loads((FIXTURES / f"{name}.json").read_text())


def sample(n):
    return {
        "stat": {
            "begin": n,
            "end": n,
            "values": {"port_id": 0, "tx_busi_flit_num": n, "rx_busi_flit_num": n},
        }
    }
