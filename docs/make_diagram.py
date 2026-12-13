"""Draw the graph graph-lint parses from a P&ID, colouring nodes that have findings.
Usage (from the repo root, after pip install .):
    python docs/make_diagram.py examples/pump_skid.xml examples/house_rules.json diagram.html"""
import html, sys
from graphlint.cli import lint, load_rules

path, rules, out = sys.argv[1:4]
g, findings, _ = lint(path, extra_rules=load_rules([rules]))
flag = {}
for f in findings:
    for n in f.nodes:
        flag.setdefault(n, []).append(f)

proc = [e for e in g.edges if e.kind == "process"]
sig = [e for e in g.edges if e.kind == "signal"]
layer = {n: 0 for n in g.nodes}
for _ in range(len(g.nodes)):
    for e in proc:
        layer[e.b] = max(layer[e.b], layer[e.a] + 1)
# row per train: follow process edges from each branch leaving the first source
src = [n for n in g.nodes if g.nodes[n].kind == "equipment" and not any(e.b == n for e in proc)][0]
row = {src: 1.0}
for i, e0 in enumerate([e for e in proc if e.a == src]):
    stack = [e0.b]
    while stack:
        n = stack.pop(); row[n] = 0 if i == 0 else 2
        stack += [e.b for e in proc if e.a == n]
X0, DX, Y0, DY, W, H = 84, 150, 130, 118, 132, 46
pos = {n: (X0 + layer[n] * DX, Y0 + row[n] * DY) for n in row}
for e in sig:  # instrument above (row 0 / middle) or below (row 2) its target
    tx, ty = pos[e.b]
    pos[e.a] = (tx, ty - 74 if row[e.b] < 2 else ty + 74)
SEV = {"error": "#c92a2a", "warning": "#e8590c"}
svg = []
for e in proc + sig:
    (x1, y1), (x2, y2) = pos[e.a], pos[e.b]
    if e.kind == "process":
        if y1 != y2:
            x1 += W / 2; xm = x1 + 12
            svg.append(f'<path d="M{x1},{y1} H{xm} V{y2} H{x2 - W/2 - 2}" class="p"/>')
        else:
            svg.append(f'<line x1="{x1 + W/2}" y1="{y1}" x2="{x2 - W/2 - 2}" y2="{y2}" class="p"/>')
    else:
        d = 1 if y2 > y1 else -1
        svg.append(f'<line x1="{x1}" y1="{y1 + d*21}" x2="{x2}" y2="{y2 - d*H/2}" class="s"/>')
for n, (x, y) in pos.items():
    node = g.nodes[n]
    f = flag.get(n)
    sev = "error" if f and any(x.severity == "error" for x in f) else ("warning" if f else None)
    stroke = SEV[sev] if sev else "#495057"
    fill = {"error": "#fff0f0", "warning": "#fff4e6"}.get(sev, "#ffffff")
    if node.kind == "instrument":
        svg.append(f'<circle cx="{x}" cy="{y}" r="21" fill="#f1f3f5" stroke="#495057" stroke-width="1.5"/>'
                   f'<text x="{x}" y="{y+4}" class="i">{html.escape(node.name)}</text>')
        continue
    rx = 22 if node.kind == "equipment" else 4
    svg.append(f'<g id="n-{n}"><rect x="{x-W/2}" y="{y-H/2}" width="{W}" height="{H}" rx="{rx}" fill="{fill}" '
               f'stroke="{stroke}" stroke-width="{2.5 if sev else 1.5}"/>'
               f'<text x="{x}" y="{y-3}" class="t">{html.escape(node.name)}</text>'
               f'<text x="{x}" y="{y+13}" class="ty">{html.escape(node.type)}</text></g>')
items = "".join(f'<li class="{f.severity}"><b>{f.severity.upper()}</b> <code>{html.escape(f.rule)}</code> '
                f'{html.escape(f.message)}</li>' for f in findings)
width = X0 + 8 * DX + 40
page = f"""<!doctype html><meta charset=utf-8><title>graph-lint diagram</title><style>
body{{font:14px Inter,system-ui,sans-serif;margin:24px;color:#212529;background:#fff}}
h1{{font-size:17px;margin:0 0 4px}} p{{margin:0 0 10px;color:#495057}}
.p{{stroke:#343a40;stroke-width:1.8;fill:none;marker-end:url(#a)}} .s{{stroke:#868e96;stroke-width:1.4;stroke-dasharray:4 3}}
.t{{font:600 13px Inter,sans-serif;text-anchor:middle}} .ty{{font:10px Inter,sans-serif;fill:#6c757d;text-anchor:middle}}
.i{{font:600 10px Inter,sans-serif;text-anchor:middle}} .lab{{font:600 12px Inter,sans-serif;fill:#868e96}}
ul{{list-style:none;padding:0;margin:8px 0 0}} li{{padding:3px 0}} li b{{display:inline-block;width:72px}}
li.error b{{color:#c92a2a}} li.warning b{{color:#e8590c}} code{{font:12.5px 'DejaVu Sans Mono',monospace;background:#f1f3f5;padding:1px 4px;border-radius:3px}}
</style><h1>Diagram: the process graph graph-lint reads from {html.escape(path)}</h1>
<p>Solid arrows are process flow, dashed lines are instrument signals. Nodes with findings are outlined in red (error) or orange (warning).</p>
<svg width="{width}" height="{Y0 + 2*DY + 100}"><defs><marker id="a" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="#343a40"/></marker></defs>
<text x="{X0 + DX - 50}" y="{Y0 - 34}" class="lab">TRAIN A</text><text x="{X0 + DX - 50}" y="{Y0 + 2*DY + 46}" class="lab">TRAIN B</text>
{''.join(svg)}</svg>
<ul id="findings">{items}</ul>"""
open(out, "w", encoding="utf-8").write(page)
print("wrote", out, len(findings), "findings")
