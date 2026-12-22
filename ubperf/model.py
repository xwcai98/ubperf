"""Canonical UB endpoint identity shared by collectors and analysis."""

import re
from dataclasses import dataclass


@dataclass(frozen=True, order=True)
class Port:
    side: str
    device: int
    unit: int
    port: int

    def __str__(self):
        return f"{self.side}:{self.device}:{self.unit}:{self.port}"

    @classmethod
    def parse(cls, name):
        if not re.fullmatch(r"(host|npu):[0-9]+:[0-9]+:[0-9]+", name):
            raise ValueError(f"invalid port {name!r}, expected host:1:1:7 or npu:0:0:0")
        side, *fields = name.split(":")
        return cls(side, *map(int, fields))
