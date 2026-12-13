"""graph-lint: check a circuit netlist or a P&ID for design mistakes."""

import argparse
import json
import sys

from . import __version__, jsongraph, kicad, near, pid
from .findings import SEVERITY_ORDER, as_json, sarif, text


def detect(path, fmt):
    if fmt != "auto":
        return fmt
    low = path.lower()
    if low.endswith(".net"):
        return "kicad"
    if low.endswith(".xml"):
        return "dexpi"
    if low.endswith(".json"):
        return "json"
    raise SystemExit(f"graph-lint: can't tell the format of {path}; pass --input kicad|dexpi|json")


def load_rules(paths):
    rules = []
    for p in paths or []:
        with open(p, encoding="utf-8") as f:
            data = json.load(f)
        for r in data if isinstance(data, list) else data.get("rules", []):
            rules.append(near.validate(r))
    return rules


def lint(path, fmt="auto", extra_rules=(), only=None, disable=(), defaults=True):
    kind = detect(path, fmt)
    graph = {"kicad": kicad.read, "dexpi": pid.read, "json": jsongraph.read}[kind](path)
    findings, info = [], []
    keep = lambda rid: (only is None or rid in only) and rid not in disable
    if kind == "kicad" and defaults:
        findings += kicad.run(graph, {r["id"] for r in kicad.rules_info() if keep(r["id"])})
        info += kicad.rules_info()
    declarative = list(pid.DEFAULT_RULES) if kind == "dexpi" and defaults else []
    declarative += list(extra_rules)
    for rule in declarative:
        info.append({"id": rule["id"], "severity": rule.get("severity", "warning"),
                     "message": rule["message"].replace("{name}", "the item")})
        if keep(rule["id"]):
            findings += near.check(graph, rule)
    return graph, findings, info


def main(argv=None):
    ap = argparse.ArgumentParser(prog="graph-lint", description=__doc__)
    ap.add_argument("--version", action="version", version=f"graph-lint {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("check", help="check a netlist, P&ID or JSON graph")
    c.add_argument("file")
    c.add_argument("--input", default="auto", choices=["auto", "kicad", "dexpi", "json"])
    c.add_argument("--rules", action="append", help="JSON file of extra rules (repeatable)")
    c.add_argument("--only", action="append", help="run only this rule id (repeatable)")
    c.add_argument("--disable", action="append", default=[], help="skip this rule id")
    c.add_argument("--no-defaults", action="store_true", help="run only rules from --rules")
    c.add_argument("--format", default="text", choices=["text", "json", "sarif"])
    c.add_argument("--fail-on", default="error", choices=["error", "warning", "info", "never"])

    r = sub.add_parser("rules", help="list the built-in rules")
    r.add_argument("--input", default="all", choices=["all", "kicad", "dexpi"])

    a = ap.parse_args(argv)
    if a.cmd == "rules":
        if a.input in ("all", "kicad"):
            print("circuits (KiCad netlist):")
            for r in kicad.rules_info():
                print(f"  {r['id']:<28} {r['severity']:<8} {r['message']}")
        if a.input in ("all", "dexpi"):
            print("plants (DEXPI P&ID):")
            for rule in pid.DEFAULT_RULES:
                print(f"  {rule['id']:<28} {rule['severity']:<8} {rule['message'].format(name='X')}")
        return 0

    try:
        extra = load_rules(a.rules)
        _g, findings, info = lint(a.file, a.input, extra, set(a.only) if a.only else None,
                                  set(a.disable), not a.no_defaults)
    except (OSError, ValueError, KeyError) as e:
        print(f"graph-lint: {e}", file=sys.stderr)
        return 2
    if a.format == "text":
        print(text(findings, a.file))
    elif a.format == "json":
        print(as_json(findings))
    else:
        print(sarif(findings, a.file, info, __version__))
    if a.fail_on == "never":
        return 0
    worst = max((SEVERITY_ORDER[f.severity] for f in findings), default=-1)
    return 1 if worst >= SEVERITY_ORDER[a.fail_on] else 0


if __name__ == "__main__":
    sys.exit(main())
