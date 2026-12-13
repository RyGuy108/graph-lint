"""Writes sensor_board.net, a KiCad netlist with seven deliberate mistakes.

1. UART TX wired to TX (and RX to RX)      5. U3 has no decoupling capacitor
2. SPI MOSI and MISO swapped at the MCU    6. NRST has a button but no pull-up
3. I2C SCL has no pull-up                  7. SPI_SCK never reaches the flash chip
4. LED D1 has no series resistor           (+5V also has nothing feeding it)
"""

import os

PARTS = {
    "U1": ("MCU_Generic", "MCU", "Package_QFP:LQFP-32", [
        ("1", "VDD", "power_in"), ("2", "VSS", "power_in"), ("3", "NRST", "input"),
        ("4", "PA9/USART1_TX", "bidirectional"), ("5", "PA10/USART1_RX", "bidirectional"),
        ("6", "PB6/I2C1_SCL", "bidirectional"), ("7", "PB7/I2C1_SDA", "bidirectional"),
        ("8", "PA5/SPI1_SCK", "bidirectional"), ("9", "PA6/SPI1_MISO", "bidirectional"),
        ("10", "PA7/SPI1_MOSI", "bidirectional"), ("11", "PC13", "bidirectional")]),
    "U2": ("Sensor", "BME280", "Package_LGA:Bosch_LGA-8", [
        ("1", "VDD", "power_in"), ("2", "GND", "power_in"),
        ("3", "SDA", "bidirectional"), ("4", "SCL", "input")]),
    "U3": ("Interface_USB", "CH340C", "Package_SO:SOIC-16", [
        ("1", "VCC", "power_in"), ("2", "GND", "power_in"),
        ("3", "TXD", "output"), ("4", "RXD", "input")]),
    "U4": ("Memory_Flash", "W25Q32", "Package_SO:SOIC-8", [
        ("1", "VCC", "power_in"), ("2", "GND", "power_in"), ("3", "DI", "input"),
        ("4", "DO", "output"), ("5", "CLK", "input")]),
    "C1": ("Device", "100nF", "Capacitor_SMD:C_0402", [("1", "", "passive"), ("2", "", "passive")]),
    "C2": ("Device", "100nF", "Capacitor_SMD:C_0402", [("1", "", "passive"), ("2", "", "passive")]),
    "R1": ("Device", "4.7k", "Resistor_SMD:R_0402", [("1", "", "passive"), ("2", "", "passive")]),
    "D1": ("Device", "LED", "LED_SMD:LED_0603", [("1", "K", "passive"), ("2", "A", "passive")]),
    "SW1": ("Switch", "SW_Push", "Button_Switch_SMD:SW_SPST", [("1", "1", "passive"), ("2", "2", "passive")]),
}

NETS = {
    "+3V3": [("U1", "1"), ("U2", "1"), ("U4", "1"), ("C1", "1"), ("C2", "1"), ("R1", "2")],
    "+5V": [("U3", "1")],
    "GND": [("U1", "2"), ("U2", "2"), ("U3", "2"), ("U4", "2"), ("C1", "2"), ("C2", "2"),
            ("D1", "1"), ("SW1", "2")],
    "/UART_TX": [("U1", "4"), ("U3", "3")],
    "/UART_RX": [("U1", "5"), ("U3", "4")],
    "/I2C_SCL": [("U1", "6"), ("U2", "4")],
    "/I2C_SDA": [("U1", "7"), ("U2", "3"), ("R1", "1")],
    "/SPI_SCK": [("U1", "8")],
    "/SPI_MOSI": [("U1", "9"), ("U4", "3")],
    "/SPI_MISO": [("U1", "10"), ("U4", "4")],
    "/LED": [("U1", "11"), ("D1", "2")],
    "/NRST": [("U1", "3"), ("SW1", "1")],
}


def q(s):
    return '"' + s + '"'


def build():
    pin = {(ref, n): (name, t) for ref, (_l, _v, _f, pins) in PARTS.items() for n, name, t in pins}
    out = ['(export (version "E")', '  (design (source "sensor_board.kicad_sch") (tool "Eeschema 8.0"))',
           "  (components"]
    for ref, (lib, val, fp, _p) in PARTS.items():
        out.append(f"    (comp (ref {q(ref)}) (value {q(val)}) (footprint {q(fp)})"
                   f" (libsource (lib {q(lib)}) (part {q(val)})))")
    out.append("  )")
    out.append("  (libparts")
    seen = set()
    for ref, (lib, val, _fp, pins) in PARTS.items():
        if (lib, val) in seen:
            continue
        seen.add((lib, val))
        body = " ".join(f"(pin (num {q(n)}) (name {q(name)}) (type {q(t)}))" for n, name, t in pins)
        out.append(f"    (libpart (lib {q(lib)}) (part {q(val)}) (pins {body}))")
    out.append("  )")
    out.append("  (nets")
    for code, (name, nodes) in enumerate(NETS.items(), 1):
        parts = []
        for ref, n in nodes:
            fn, t = pin[(ref, n)]
            extra = f" (pinfunction {q(fn)})" if fn else ""
            parts.append(f"(node (ref {q(ref)}) (pin {q(n)}){extra} (pintype {q(t)}))")
        out.append(f"    (net (code {q(str(code))}) (name {q(name)}) " + " ".join(parts) + ")")
    out.append("  )")
    out.append(")")
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "sensor_board.net"), "w", encoding="utf-8") as f:
        f.write(build())
