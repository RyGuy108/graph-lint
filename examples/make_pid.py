"""Writes pump_skid.xml, a small DEXPI-style P&ID with deliberate mistakes.

Train A (P-101) is drawn with four mistakes: no suction strainer, no check
valve on the discharge, no relief valve on V-102, no level measurement on
V-102, plus a drain line left open. Train B (P-201) is drawn correctly, so
it should produce no findings.
"""

import os

EQUIP = [("TK-101", "Tank", ["N1", "N2"]), ("P-101", "CentrifugalPump", ["N1", "N2"]),
         ("V-102", "Vessel", ["N1", "N2", "N3"]), ("P-201", "CentrifugalPump", ["N1", "N2"]),
         ("V-202", "Vessel", ["N1", "N2", "N3"])]

PIPING = [  # id, class
    ("XV-101", "GateValve"), ("XV-102", "GateValve"), ("PL-103", "PipingNetworkSegment"),
    ("PL-104", "PipingNetworkSegment"),
    ("XV-201", "GateValve"), ("FS-201", "YStrainer"), ("CV-202", "SwingCheckValve"),
    ("XV-202", "GateValve"), ("PSV-202", "SpringLoadedSafetyValve"),
]

CONNECTIONS = [
    ("TK-101.N2", "XV-101"), ("XV-101", "P-101.N1"), ("P-101.N2", "XV-102"),
    ("XV-102", "PL-103"), ("PL-103", "V-102.N1"), ("V-102.N2", "PL-104"),
    ("TK-101.N1", "XV-201"), ("XV-201", "FS-201"), ("FS-201", "P-201.N1"), ("P-201.N2", "CV-202"),
    ("CV-202", "XV-202"), ("XV-202", "V-202.N1"), ("V-202.N3", "PSV-202"),
]

INSTRUMENTS = [("LT-101", "L", "TK-101"), ("LT-202", "L", "V-202"), ("PT-102", "P", "V-102")]


def tag(value):
    return f'<GenericAttributes><GenericAttribute Name="TagNameAssignmentClass" Value="{value}"/></GenericAttributes>'


def nid(ref):
    return ref.replace(".", "-")


def build():
    out = ['<?xml version="1.0" encoding="utf-8"?>', "<PlantModel>"]
    for eid, cls, nozzles in EQUIP:
        noz = "".join(f'<Nozzle ID="{eid}-{n}"/>' for n in nozzles)
        out.append(f'  <Equipment ID="{eid}" ComponentClass="{cls}">{tag(eid)}{noz}</Equipment>')
    out.append("  <PipingNetworkSystem>")
    for pid_, cls in PIPING:
        out.append(f'    <PipingComponent ID="{pid_}" ComponentClass="{cls}">{tag(pid_)}</PipingComponent>')
    for a, b in CONNECTIONS:
        out.append(f'    <Connection FromID="{nid(a)}" ToID="{nid(b)}"/>')
    out.append("  </PipingNetworkSystem>")
    for iid, cat, target in INSTRUMENTS:
        out.append(f'  <ProcessInstrumentationFunction ID="{iid}" ComponentClass="ProcessInstrumentationFunction">'
                   f'<GenericAttributes><GenericAttribute Name="TagNameAssignmentClass" Value="{iid}"/>'
                   f'<GenericAttribute Name="ProcessInstrumentationFunctionCategoryAssignmentClass" Value="{cat}"/>'
                   f'</GenericAttributes><Association Type="is located in" ItemID="{target}"/>'
                   "</ProcessInstrumentationFunction>")
    out.append("</PlantModel>")
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "pump_skid.xml"), "w", encoding="utf-8") as f:
        f.write(build())
