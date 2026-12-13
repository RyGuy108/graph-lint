import unittest

from graphlint.graph import Graph, Node, matcher
from graphlint import jsongraph, near


def line(*ids):
    g = Graph()
    for i in ids:
        kind, typ = i.split(":")
        g.add(Node(typ + i, kind, typ, i))
    return g


class GraphTests(unittest.TestCase):
    def setUp(self):
        self.g = Graph()
        for nid, kind, typ in [("T", "equipment", "Tank"), ("v1", "piping", "GateValve"),
                               ("P", "equipment", "CentrifugalPump"), ("v2", "piping", "GateValve"),
                               ("V", "equipment", "Vessel"), ("v3", "piping", "CheckValve")]:
            self.g.add(Node(nid, kind, typ, nid))
        for a, b in [("T", "v1"), ("v1", "P"), ("P", "v2"), ("v2", "V"), ("V", "v3")]:
            self.g.connect(a, b)

    def test_walk_directions(self):
        down = [n.id for n, _ in self.g.walk("P", "downstream")]
        up = [n.id for n, _ in self.g.walk("P", "upstream")]
        self.assertEqual(down, ["v2", "V", "v3"])
        self.assertEqual(up, ["v1", "T"])

    def test_through_stops_at_next_unit(self):
        found = [n.id for n, _ in self.g.walk("P", "downstream", through=matcher({"kind": "piping"}))]
        self.assertEqual(found, ["v2", "V"])  # V is seen but not walked past, so v3 is not

    def test_max_hops(self):
        self.assertEqual([n.id for n, _ in self.g.walk("P", "downstream", max_hops=1)], ["v2"])

    def test_matcher(self):
        m = matcher({"kind": "piping", "type": ".*Valve"})
        self.assertTrue(m(self.g.nodes["v1"]))
        self.assertFalse(m(self.g.nodes["P"]))
        self.assertFalse(matcher({"type": "Gate"})(self.g.nodes["v1"]))  # full match, not search

    def test_duplicate_and_unknown(self):
        with self.assertRaises(ValueError):
            self.g.add(Node("P", "equipment"))
        with self.assertRaises(KeyError):
            self.g.connect("P", "nope")


class NearRuleTests(unittest.TestCase):
    RULE = {"id": "check", "message": "{name} needs a check valve", "severity": "error",
            "select": {"type": ".*Pump"},
            "require": [{"direction": "downstream", "find": {"type": "CheckValve"},
                         "within": 5, "through": {"kind": "piping"}}]}

    def graph(self, with_check):
        g = jsongraph.parse("""{"nodes": [
          {"id": "P", "kind": "equipment", "type": "Pump"},
          {"id": "a", "kind": "piping", "type": "%s"},
          {"id": "V", "kind": "equipment", "type": "Vessel"},
          {"id": "b", "kind": "piping", "type": "CheckValve"}],
          "edges": [{"a": "P", "b": "a"}, {"a": "a", "b": "V"}, {"a": "V", "b": "b"}]}"""
                            % ("CheckValve" if with_check else "GateValve"))
        return g

    def test_require(self):
        self.assertEqual(near.check(self.graph(True), self.RULE), [])
        out = near.check(self.graph(False), self.RULE)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0].message, "P needs a check valve")  # b past V does not count

    def test_forbid(self):
        rule = {"id": "no-gate", "message": "{name} has a gate valve", "select": {"type": ".*Pump"},
                "forbid": [{"direction": "downstream", "find": {"type": "GateValve"}, "within": 1}]}
        self.assertEqual(len(near.check(self.graph(False), rule)), 1)
        self.assertEqual(near.check(self.graph(True), rule), [])

    def test_validate(self):
        with self.assertRaises(ValueError):
            near.validate({"id": "x", "message": "m"})
        with self.assertRaises(ValueError):
            near.validate({"id": "x", "message": "m", "require": [{"direction": "sideways"}]})
        with self.assertRaises(ValueError):
            jsongraph.parse("[]")
