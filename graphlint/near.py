"""Declarative rules: "every X must (or must not) have a Y nearby".

A rule is JSON:

{
  "id": "pump-discharge-check-valve",
  "severity": "error",
  "message": "{name} has no check valve on its discharge",
  "fix": "Add a check valve downstream of the pump",
  "select": {"kind": "equipment", "type": "CentrifugalPump|Pump"},
  "require": [{"direction": "downstream", "find": {"type": "CheckValve"},
               "within": 4, "through": {"kind": "piping"}}],
  "forbid": []
}

`through` limits the walk: the search passes through matching nodes (pipe,
valves) and stops at anything else (the next vessel), so a valve on another
unit does not count.
"""

from .findings import Finding
from .graph import matcher


def check(graph, rule):
    select = matcher(rule.get("select"))
    out = []
    for node in sorted(graph.nodes.values(), key=lambda n: n.id):
        if not select(node):
            continue
        for cond in rule.get("require", []):
            if _count(graph, node, cond) < cond.get("min", 1):
                out.append(_finding(rule, node, cond))
        for cond in rule.get("forbid", []):
            if _count(graph, node, cond) > cond.get("max", 0):
                out.append(_finding(rule, node, cond))
    return out


def _count(graph, node, cond):
    find = matcher(cond.get("find"))
    through = matcher(cond["through"]) if "through" in cond else None
    kinds = set(cond["edges"]) if "edges" in cond else None
    return sum(1 for n, _ in graph.walk(node.id, cond.get("direction", "any"), kinds,
                                        through, cond.get("within", 1)) if find(n))


def _finding(rule, node, cond):
    fmt = {"name": node.name, "type": node.type, "label": cond.get("label", "")}
    return Finding(rule["id"], rule.get("severity", "warning"),
                   cond.get("message", rule["message"]).format(**fmt),
                   [node.name], rule.get("fix", "").format(**fmt))


def validate(rule):
    for key in ("id", "message"):
        if key not in rule:
            raise ValueError(f"rule is missing '{key}': {rule}")
    if not rule.get("require") and not rule.get("forbid"):
        raise ValueError(f"rule {rule['id']} has nothing to require or forbid")
    for cond in rule.get("require", []) + rule.get("forbid", []):
        if cond.get("direction", "any") not in ("upstream", "downstream", "any"):
            raise ValueError(f"rule {rule['id']}: bad direction {cond['direction']}")
    return rule
