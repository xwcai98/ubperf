from ubperf.model import Port

from .commands import CaptureError, number


def host_ports(output):
    """ubctl ls labels the -d selector die_id, not the enumerated ubctl_id."""
    chip = die = port = None
    found = {}
    for line in output.splitlines():
        key, _, value = line.strip().partition(":")
        value = value.strip()
        if key == "ubctl_id":
            chip = die = port = None
        elif key == "chip_id":
            chip = number(value)
        elif key == "die_id":
            die = number(value)
        elif key == "port_id":
            port = number(value)
        elif key == "link_status" and None not in (chip, die, port):
            found[Port("host", chip, die, port)] = value.lower()
    if not found:
        raise CaptureError("ubctl ls: no port topology found")
    return found


def commands(port, include_nl):
    base = ["ubctl", "-c", str(port.device), "-d", str(port.unit)]
    base += ["-p", str(port.port), "-f", "pkt_stats", "-m"]
    yield "dl", base + ["dl"]
    if include_nl:
        yield "nl", base + ["nl"]
