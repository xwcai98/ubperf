import json
from importlib import resources

from .storage import save


def _asset(name):
    if hasattr(resources, "files"):
        return resources.files("ubperf.web").joinpath(name).read_text(encoding="utf-8")
    return resources.read_text("ubperf.web", name, encoding="utf-8")


def html(path, windows, comparisons=(), topology=None):
    scripts = ("heatmap.js", "transfer.js", "flow.js", "distribution.js", "views.js")
    template = _asset("index.html").replace("__STYLE__", _asset("style.css"))
    template = template.replace("__APP__", _asset("app.js"))
    template = template.replace("__VIEWS__", "\n".join(map(_asset, scripts)))
    template = template.replace("__PHYSICAL__", _asset("physical.js"))
    inventory = None
    if topology is not None:
        from ubperf.topology.coverage import coverage
        from ubperf.topology.inventory import validate
        from ubperf.topology.pcie import paths

        validate(topology)
        inventory = {
            "ports": topology["ports"],
            "coverage": coverage(topology),
            "pcie_paths": paths(topology),
            "ub_pairs": topology.get("ub_pairs", []),
            "links": [{"a": link["a"], "b": link["b"]} for link in topology["links"]],
        }
        for key in ("numa", "hccs", "nics", "nvme", "nvme_details"):
            if topology.get(key):
                inventory[key] = topology[key]
    payload = {"windows": windows, "references": comparisons, "inventory": inventory}
    data = json.dumps(payload, allow_nan=False).replace("<", "\\u003c")
    save(path, lambda out: out.write(template.replace("__WINDOWS__", data)))
