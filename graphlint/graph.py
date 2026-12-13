"""A small typed graph shared by the circuit and plant loaders."""

import re
from collections import deque
from dataclasses import dataclass, field


@dataclass
class Node:
    id: str
    kind: str           # component, net, equipment, piping, instrument ...
    type: str = ""      # e.g. CentrifugalPump, GateValve, or a part value
    label: str = ""     # tag or reference shown to people
    attrs: dict = field(default_factory=dict)

    @property
    def name(self):
        return self.label or self.id


@dataclass
class Edge:
    a: str
    b: str
    kind: str = "process"   # process (directed a -> b), signal, pin
    attrs: dict = field(default_factory=dict)


class Graph:
    def __init__(self):
        self.nodes = {}
        self.edges = []
        self._out = {}
        self._in = {}

    def add(self, node):
        if node.id in self.nodes:
            raise ValueError(f"duplicate node id {node.id}")
        self.nodes[node.id] = node
        self._out.setdefault(node.id, [])
        self._in.setdefault(node.id, [])
        return node

    def connect(self, a, b, kind="process", **attrs):
        for n in (a, b):
            if n not in self.nodes:
                raise KeyError(f"edge refers to unknown node {n}")
        e = Edge(a, b, kind, attrs)
        self.edges.append(e)
        self._out[a].append(e)
        self._in[b].append(e)
        return e

    def edges_of(self, nid, direction="any", kinds=None):
        if direction in ("out", "downstream", "any"):
            for e in self._out[nid]:
                if kinds is None or e.kind in kinds:
                    yield e, e.b
        if direction in ("in", "upstream", "any"):
            for e in self._in[nid]:
                if kinds is None or e.kind in kinds:
                    yield e, e.a

    def walk(self, start, direction="any", kinds=None, through=None, max_hops=10):
        """Breadth-first from start. Yields (node, hops).

        Nodes for which `through(node)` is false are yielded but not walked past,
        so a search for a pump's valves stops at the next vessel.
        """
        seen = {start}
        queue = deque([(start, 0)])
        while queue:
            nid, hops = queue.popleft()
            if hops == max_hops:
                continue
            for _e, nxt in self.edges_of(nid, direction, kinds):
                if nxt in seen:
                    continue
                seen.add(nxt)
                node = self.nodes[nxt]
                yield node, hops + 1
                if through is None or through(node):
                    queue.append((nxt, hops + 1))


def matcher(spec):
    """Build a node predicate from {"kind": ..., "type": regex, "label": regex, "attrs": {k: regex}}."""
    if spec is None:
        return lambda n: True
    kind = spec.get("kind")
    t = re.compile(spec["type"], re.I) if "type" in spec else None
    lab = re.compile(spec["label"], re.I) if "label" in spec else None
    attrs = {k: re.compile(v, re.I) for k, v in spec.get("attrs", {}).items()}

    def ok(n):
        if kind and n.kind != kind:
            return False
        if t and not t.fullmatch(n.type or ""):
            return False
        if lab and not lab.search(n.name):
            return False
        return all(p.search(str(n.attrs.get(k, ""))) for k, p in attrs.items())

    return ok
