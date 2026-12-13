"""A plain JSON graph, for anything that is neither KiCad nor DEXPI.

{"nodes": [{"id": "P-101", "kind": "equipment", "type": "CentrifugalPump", "label": "P-101"}],
 "edges": [{"a": "V-1", "b": "P-101", "kind": "process"}]}
"""

import json

from .graph import Graph, Node


def parse(text):
    data = json.loads(text)
    if not isinstance(data, dict) or "nodes" not in data:
        raise ValueError("JSON graph needs a 'nodes' list")
    g = Graph()
    for n in data["nodes"]:
        g.add(Node(str(n["id"]), n.get("kind", ""), n.get("type", ""), n.get("label", ""),
                   dict(n.get("attrs", {}))))
    for e in data.get("edges", []):
        extra = {k: v for k, v in e.items() if k not in ("a", "b", "kind")}
        g.connect(str(e["a"]), str(e["b"]), e.get("kind", "process"), **extra)
    return g


def read(path):
    with open(path, encoding="utf-8") as f:
        return parse(f.read())
