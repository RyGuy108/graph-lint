# graph-lint

Lint a circuit or a process plant the way a reviewer would: as a graph of
parts and connections, checked against rules like "every pump needs a check
valve on its discharge" or "UART TX goes to RX".

It reads three formats:

- **KiCad netlists** (`.net`), with pin names and pin types
- **P&IDs** in a subset of DEXPI / Proteus XML (`.xml`)
- **plain JSON graphs** (`.json`), for anything else

Output is text, JSON or SARIF, so it can run in CI and post findings on a
pull request. No dependencies beyond the Python standard library.

## Why

AI tools now generate schematics and P&IDs, and the mistakes they make are
mostly about intent, not syntax. KiCad's ERC checks that an output isn't tied
to an output; it does not notice that `SPI_MOSI` lands on a MISO pin, or that
a chip has no decoupling capacitor. A P&ID tool will draw a pump with no check
valve without complaint. Both are graph questions: what is connected to this
node, within a few hops, without passing through another unit?

## See it run

![Terminal: graph-lint flags swapped SPI and UART pins and missing parts on the example KiCad netlist](docs/images/netlist.png)

1. **Pin role mismatch:** the net named SPI_MISO lands on a pin whose only SPI function is MOSI.
2. **TX to TX:** both UART transmit pins share one net, so nothing receives.
3. **Suggested fix:** every finding prints a fix under it.
4. **Missing decoupling:** U3's supply pin has no capacitor to ground.
5. **Exit code:** errors make the command exit with 1, so CI fails.

![Terminal: a house rule written as JSON, then the P&ID check that uses it](docs/images/pid.png)

1. **Select:** the rule applies to every vessel.
2. **Require:** each one needs a pressure instrument within one signal hop.
3. **Built-in rule:** pump P-101 in train A has no check valve on its discharge.
4. **House rule:** V-202 has a level transmitter but no pressure transmitter.

![Diagram: the P&ID graph that graph-lint builds from pump_skid.xml, with the flagged nodes outlined](docs/images/diagram.png)

This one is a diagram drawn from graph-lint's own parsed graph and findings by `docs/make_diagram.py`.

1. **Pump with an error:** P-101 has no check valve and no strainer.
2. **Vessel warnings:** V-102 has a pressure transmitter but no level instrument or relief valve.
3. **Dangling line:** PL-104 leads nowhere.
4. **Train B passes the pump rules:** its strainer and check valve are in place, so P-201 is not flagged.
5. **House rule hit:** V-202 only has a level transmitter, so the JSON rule flags it.

Reproduce with `graph-lint check examples/sensor_board.net` and `graph-lint check examples/pump_skid.xml --rules examples/house_rules.json`; the diagram with `python docs/make_diagram.py examples/pump_skid.xml examples/house_rules.json diagram.html`.

## Try it

```
pip install .
python examples/make_netlist.py && python examples/make_pid.py
graph-lint check examples/sensor_board.net
graph-lint check examples/pump_skid.xml
graph-lint rules
```

The example board has seven planted mistakes:

```
ERROR    pin-role-mismatch            net SPI_MISO uses U1 pin 10 (PA7/SPI1_MOSI), which has no MISO function
ERROR    pin-role-mismatch            net SPI_MOSI uses U1 pin 9 (PA6/SPI1_MISO), which has no MOSI function
ERROR    uart-tx-to-tx                net UART_RX joins two receive pins (U1 PA10/USART1_RX and U3 RXD) and nothing drives it
ERROR    uart-tx-to-tx                net UART_TX joins two transmit pins (U1 PA9/USART1_TX and U3 TXD); TX should go to RX
WARNING  floating-reset               U1 NRST on NRST has no pull resistor, so it can float
WARNING  i2c-pullup                   I2C line I2C_SCL has no pull-up resistor to a supply
WARNING  led-series-resistor          D1 (LED) has no series resistor
WARNING  missing-decoupling           U3 supply pin 1 (VCC) has no capacitor to ground on +5V
WARNING  single-pin-net               net +5V reaches only U3 pin 1 (VCC)
WARNING  single-pin-net               net SPI_SCK reaches only U1 pin 8 (PA5/SPI1_SCK)

4 errors, 6 warnings
```

(each line also prints a suggested fix). The example P&ID has two pump trains.
Train A is drawn with mistakes and train B correctly, and only train A is flagged:

```
ERROR    pump-discharge-check-valve   P-101 has no check valve on its discharge, so flow can run back through it
WARNING  dangling-line                PL-104 has nothing downstream of it
WARNING  pump-suction-strainer        P-101 has no strainer on its suction side
WARNING  vessel-level-instrument      V-102 has no level measurement
WARNING  vessel-pressure-relief       V-102 has no pressure relief device
```

## Writing rules

Plant rules are data. A rule picks nodes, then requires (or forbids) a
matching node within some number of hops:

```json
{
  "id": "vessel-pressure-transmitter",
  "severity": "warning",
  "message": "{name} has no pressure transmitter",
  "select": {"kind": "equipment", "type": ".*Vessel.*"},
  "require": [{"direction": "any", "within": 1, "edges": ["signal"],
               "find": {"kind": "instrument", "attrs": {"category": "^P"}}}]
}
```

- `select` and `find` match on `kind`, `type` (full regex match), `label` and `attrs`.
- `direction` is `upstream`, `downstream` or `any`; process edges are directed.
- `through` limits the walk: the search passes through matching nodes and
  stops at anything else, so a valve on the next unit does not count.
- `forbid` with `max` flags too many matches.

```
graph-lint check examples/pump_skid.xml --rules examples/house_rules.json
```

Circuit rules are Python (`graphlint/kicad.py`), because they need pin names
and pin types. Each is a short function over the same graph.

## Options

```
graph-lint check FILE [--input auto|kicad|dexpi|json] [--rules FILE ...]
                      [--only ID ...] [--disable ID ...] [--no-defaults]
                      [--format text|json|sarif] [--fail-on error|warning|info|never]
```

Exit code is 1 when a finding at or above `--fail-on` (default `error`) is
found, 2 when the input can't be read.

## Limits

- The DEXPI reader handles equipment, nozzles, piping components,
  connections and instrument associations. Full DEXPI has much more.
- Circuit rules use pin names and net names. A pin named `IO7` with no
  role in its name can't be checked for role mismatches.
- Findings are suggestions for a reviewer, not a safety sign-off.

## Background

- Plant rules follow examples in Schulze Balhorn et al., *Rule-Based
  Autocorrection of Piping and Instrumentation Diagrams on Graphs*
  (arXiv:2502.18493).
- Circuit rules target the design-intent errors reported for generated
  schematics in HWE-Bench (arXiv:2603.18102).

## License

MIT
