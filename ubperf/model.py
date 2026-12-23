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


def phase_name(name):
    """A marker packet has one opcode byte and at most 255 UTF-8 bytes."""
    if (
        not isinstance(name, str)
        or not name.strip()
        or not name.isprintable()
        or len(name.encode()) > 255
    ):
        raise ValueError("expected a printable phase name of 1 to 255 UTF-8 bytes")
    return name
