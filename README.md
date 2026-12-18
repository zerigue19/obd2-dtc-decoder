# obd2-dtc-decoder — OBD-II Diagnostic Trouble Code Decoder

**Developer: Zeraig Amine** · MIT License · Python 3 (standard library only, no network)

A local tool that decodes OBD-II DTC structure (P/C/B/U system, code type,
subsystem) and shows a description, possible causes, ordered first checks
and approximate severity for 41 built-in common codes. A structurally valid
code outside the database is decoded structurally only, with an explicit
notice.

> Note: generic descriptions do not replace the vehicle-specific service
> manual; manufacturer codes may differ between makes, and severity is
> approximate.

## Usage

```bash
# single code
python obd2_dtc_decoder.py P0300

# multiple codes
python obd2_dtc_decoder.py P0171 U0100

# batch file + JSON export
python obd2_dtc_decoder.py --file examples/codes.txt --format json --output result.json

# CSV export
python obd2_dtc_decoder.py P0171 U0100 --format csv

# list built-in codes
python obd2_dtc_decoder.py --list

# simple GUI (Tkinter)
python gui.py
```

Tested example output:

```text
$ python obd2_dtc_decoder.py P0300
=== P0300 ===
System: Powertrain (engine and transmission)
Type: Generic (SAE)
Subsystem: Ignition system / misfire
Description: Random / Multiple Cylinder Misfire Detected
Severity (approximate): critical - avoid driving until inspected
Possible causes:
  - Weak spark plugs/coils
  - Air leak or low fuel pressure
  - Low cylinder compression
First checks:
  1. Avoid prolonged driving to protect the catalyst
  2. Inspect plugs and coils
  3. Review per-cylinder misfire counters and fuel trims
```

Batch input: one code per line, `#` comments, space/comma separators also
accepted. An invalid code prints a clear error and exits with code 2.

## Tests

```bash
python -m unittest discover -s tests -v
# Ran 16 tests — OK
```

## Structure

```text
obd2_dtc_decoder.py   # logic, code database, CLI
gui.py                # simple Tkinter GUI
tests/test_decoder.py # unittest tests
examples/codes.txt    # batch input example
LICENSE               # MIT — Zeraig Amine
```

## Limitations

- Only 41 common codes, not an exhaustive or manufacturer database.
- Subsystems are detailed for P codes; C/B/U get a general subsystem note
  referring to the service manual.
- No scan-tool or vehicle connection; codes are entered manually or by file.
