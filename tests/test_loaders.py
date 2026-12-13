import io
import json
import os
import unittest
from contextlib import redirect_stdout

from graphlint import cli, kicad, pid
from examples import make_netlist, make_pid

HERE = os.path.dirname(os.path.abspath(__file__))
EXAMPLES = os.path.join(os.path.dirname(HERE), "examples")


def rules_hit(findings):
    return sorted({f.rule for f in findings})


class KicadTests(unittest.TestCase):
    def setUp(self):
        self.g = kicad.parse(make_netlist.build())

    def test_sexpr(self):
        self.assertEqual(kicad.sexpr('(a "b c" (d e))'), ["a", "b c", ["d", "e"]])
        with self.assertRaises(ValueError):
            kicad.sexpr("(a (b)")
        with self.assertRaises(ValueError):
            kicad.parse("(design)")

    def test_parse(self):
        u1 = self.g.nodes["C:U1"]
        self.assertEqual(u1.type, "MCU")
        nets = {n.name for n in self.g.nodes.values() if n.kind == "net"}
        self.assertIn("UART_TX", nets)  # hierarchical "/" prefix dropped
        pins = {e.attrs["pin"]: e.attrs for e in self.g.edges if e.a == "C:U1"}
        self.assertEqual(pins["4"]["function"], "PA9/USART1_TX")
        self.assertEqual(pins["1"]["type"], "power_in")

    def test_every_planted_mistake_is_found(self):
        found = kicad.run(self.g)
        self.assertEqual(rules_hit(found), ["floating-reset", "i2c-pullup", "led-series-resistor",
                                            "missing-decoupling", "pin-role-mismatch",
                                            "single-pin-net", "uart-tx-to-tx"])
        msgs = " ".join(f.message for f in found)
        self.assertIn("I2C_SCL", msgs)
        self.assertNotIn("I2C_SDA", msgs)       # SDA has R1
        self.assertNotIn("U1 supply", msgs)     # U1 and U2 share C1/C2

    def test_fixed_board_is_clean(self):
        nets = {k: list(v) for k, v in make_netlist.NETS.items()}
        nets["/UART_TX"] = [("U1", "4"), ("U3", "4")]
        nets["/UART_RX"] = [("U1", "5"), ("U3", "3")]
        nets["/SPI_MOSI"] = [("U1", "10"), ("U4", "3")]
        nets["/SPI_MISO"] = [("U1", "9"), ("U4", "4")]
        nets["/SPI_SCK"] = [("U1", "8"), ("U4", "5")]
        parts = dict(make_netlist.PARTS)
        res = ("Device", "1k", "Resistor_SMD:R_0402", [("1", "", "passive"), ("2", "", "passive")])
        parts.update({"R2": res, "R3": res, "R4": res, "C3": make_netlist.PARTS["C1"],
                      "U5": ("Regulator", "AMS1117", "SOT-223", [("1", "GND", "power_in"),
                                                                 ("2", "VOUT", "power_out"),
                                                                 ("3", "VIN", "power_in")])})
        nets["/I2C_SCL"].append(("R2", "1")); nets["+3V3"].append(("R2", "2"))
        nets["/LED"] = [("U1", "11"), ("R3", "1")]; nets["/LED_K"] = [("R3", "2"), ("D1", "2")]
        nets["/NRST"].append(("R4", "1")); nets["+3V3"].append(("R4", "2"))
        nets["+5V"] += [("C3", "1"), ("U5", "3")]; nets["GND"] += [("C3", "2"), ("U5", "1")]
        nets["+3V3"].append(("U5", "2"))
        old = make_netlist.PARTS, make_netlist.NETS
        make_netlist.PARTS, make_netlist.NETS = parts, nets
        try:
            g = kicad.parse(make_netlist.build())
        finally:
            make_netlist.PARTS, make_netlist.NETS = old
        self.assertEqual([f.message for f in kicad.run(g)], [])

    def test_driver_conflict(self):
        text = """(export (components (comp (ref "U1") (value "A")) (comp (ref "U2") (value "B")))
          (nets (net (code "1") (name "SIG")
            (node (ref "U1") (pin "1") (pintype "output")) (node (ref "U2") (pin "1") (pintype "output")))))"""
        found = kicad.run(kicad.parse(text), {"driver-conflict"})
        self.assertEqual(len(found), 1)
        self.assertIn("U1.1, U2.1", found[0].message)


class PidTests(unittest.TestCase):
    def setUp(self):
        self.g = pid.parse(make_pid.build())

    def test_nozzles_fold_into_equipment(self):
        self.assertNotIn("TK-101-N2", self.g.nodes)
        ups = [n.id for n, _ in self.g.walk("P-101", "upstream", {"process"})]
        self.assertEqual(ups[:2], ["XV-101", "TK-101"])
        self.assertEqual(self.g.nodes["LT-101"].attrs["category"], "L")

    def test_train_a_mistakes_train_b_clean(self):
        _g, found, _info = cli.lint(os.path.join(EXAMPLES, "pump_skid.xml"))
        names = sorted((f.rule, f.nodes[0]) for f in found)
        self.assertEqual(names, [("dangling-line", "PL-104"),
                                 ("pump-discharge-check-valve", "P-101"),
                                 ("pump-suction-strainer", "P-101"),
                                 ("vessel-level-instrument", "V-102"),
                                 ("vessel-pressure-relief", "V-102")])
        self.assertFalse([f for f in found if "201" in f.nodes[0] or "202" in f.nodes[0]])


class CliTests(unittest.TestCase):
    def run_cli(self, *args):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = cli.main(list(args))
        return code, buf.getvalue()

    def test_exit_codes_and_formats(self):
        net = os.path.join(EXAMPLES, "sensor_board.net")
        code, out = self.run_cli("check", net)
        self.assertEqual(code, 1)
        self.assertIn("4 errors, 6 warnings", out)
        code, out = self.run_cli("check", net, "--only", "i2c-pullup")
        self.assertEqual(code, 0)  # warnings only; default fail-on is error
        code, _ = self.run_cli("check", net, "--only", "i2c-pullup", "--fail-on", "warning")
        self.assertEqual(code, 1)
        code, out = self.run_cli("check", net, "--format", "sarif")
        doc = json.loads(out)
        self.assertEqual(doc["version"], "2.1.0")
        self.assertEqual(len(doc["runs"][0]["results"]), 10)
        code, out = self.run_cli("check", net, "--format", "json", "--disable", "single-pin-net")
        self.assertEqual(len(json.loads(out)), 8)

    def test_extra_rules(self):
        xml = os.path.join(EXAMPLES, "pump_skid.xml")
        rules = os.path.join(EXAMPLES, "house_rules.json")
        code, out = self.run_cli("check", xml, "--rules", rules, "--no-defaults", "--format", "json")
        self.assertEqual([f["nodes"] for f in json.loads(out)], [["V-202"]])

    def test_bad_input(self):
        self.assertEqual(cli.main(["check", "/nonexistent.net"]), 2)
        with self.assertRaises(SystemExit):
            cli.detect("board.txt", "auto")
