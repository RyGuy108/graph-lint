"""Findings and how they are printed: text, JSON and SARIF (for code review tools)."""

import json
from dataclasses import asdict, dataclass, field

SEVERITY_ORDER = {"info": 0, "warning": 1, "error": 2}


@dataclass
class Finding:
    rule: str
    severity: str
    message: str
    nodes: list = field(default_factory=list)
    fix: str = ""


def text(findings, source=""):
    if not findings:
        return f"{source}: no findings" if source else "no findings"
    out = []
    for f in sorted(findings, key=lambda f: (-SEVERITY_ORDER[f.severity], f.rule, f.nodes)):
        line = f"{f.severity.upper():<8} {f.rule:<28} {f.message}"
        if f.fix:
            line += f"\n{'':37}fix: {f.fix}"
        out.append(line)
    counts = {s: sum(f.severity == s for f in findings) for s in ("error", "warning", "info")}
    out.append("")
    out.append(", ".join(f"{n} {s}{'s' if n != 1 else ''}" for s, n in counts.items() if n))
    return "\n".join(out)


def as_json(findings):
    return json.dumps([asdict(f) for f in findings], indent=2)


def sarif(findings, source, rules, version):
    level = {"error": "error", "warning": "warning", "info": "note"}
    return json.dumps({
        "version": "2.1.0",
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "runs": [{
            "tool": {"driver": {
                "name": "graph-lint", "version": version,
                "rules": [{"id": r["id"], "shortDescription": {"text": r.get("message", r["id"])}}
                          for r in rules]}},
            "results": [{
                "ruleId": f.rule, "level": level[f.severity],
                "message": {"text": f.message + (f" Fix: {f.fix}" if f.fix else "")},
                "locations": [{"physicalLocation": {"artifactLocation": {"uri": source}},
                               "logicalLocations": [{"name": n} for n in f.nodes]}],
            } for f in findings],
        }],
    }, indent=2)
