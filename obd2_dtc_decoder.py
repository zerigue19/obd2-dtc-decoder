#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
obd2-dtc-decoder — OBD-II diagnostic trouble code decoder
Developer: Zeraig Amine
License: MIT

Python 3 standard library only. No network access.
A local tool that decodes the structure of an OBD-II trouble code and shows
descriptions, possible causes, first checks, and approximate severity for
41 built-in common codes.

Note: generic descriptions do not replace the vehicle-specific service
manual. Manufacturer-specific codes (second digit usually 1) may mean
different things on different makes.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

__version__ = "1.0.0"
DEVELOPER = "Zeraig Amine"

_CODE_RE = re.compile(r"^[PCBU][0-3][0-9A-F]{3}$")

SYSTEMS = {
    "P": "Powertrain (engine and transmission)",
    "C": "Chassis (brakes, suspension and steering)",
    "B": "Body (airbags, lighting and comfort systems)",
    "U": "Network (communication between control modules)",
}

# Second digit: the usual interpretation. Note that 2 and 3 vary by system
# and manufacturer, so the service manual is the final reference.
CODE_TYPES = {
    "0": "Generic (SAE)",
    "1": "Manufacturer specific",
    "2": "Generic or manufacturer specific (depends on system/make)",
    "3": "Generic or manufacturer specific (depends on system/make)",
}

# Subsystem by third character for P codes (the standard breakdown).
P_SUBSYSTEMS = {
    "0": "Fuel and air metering / auxiliary emission controls",
    "1": "Fuel and air metering",
    "2": "Fuel and air metering (injector circuit)",
    "3": "Ignition system / misfire",
    "4": "Auxiliary emission controls",
    "5": "Vehicle speed, idle control and auxiliary inputs",
    "6": "Computer output circuit",
    "7": "Transmission",
    "8": "Transmission",
    "9": "Transmission / hybrid related",
    "A": "Hybrid propulsion",
    "B": "Hybrid battery system",
    "C": "Hybrid system",
}

SEVERITY_LABELS = {
    "low": "low",
    "medium": "medium",
    "high": "high",
    "critical": "critical - avoid driving until inspected",
    "unknown": "unknown - depends on the code description in the "
               "vehicle service manual",
}


def _entry(description, severity, possible_causes, first_checks):
    return {
        "description": description,
        "severity": severity,
        "possible_causes": possible_causes,
        "first_checks": first_checks,
    }


# Common codes with their standard meanings (SAE J2012 for generic codes).
# Severity is a general estimate and varies with the actual symptoms.
KNOWN_CODES = {
    "P0011": _entry(
        "Camshaft Position 'A' Timing Over-Advanced or System Performance (Bank 1)", "high",
        ["Low/dirty engine oil or low oil pressure",
         "Stuck VVT/OCV solenoid",
         "Timing chain/belt problem"],
        ["Check oil level and condition first",
         "Clear and monitor with live cam-angle data",
         "Test the VVT solenoid per service manual"]),
    "P0101": _entry(
        "Mass or Volume Air Flow Circuit Range/Performance", "medium",
        ["Dirty or faulty MAF sensor",
         "Air leak after the sensor",
         "Clogged air filter"],
        ["Inspect air filter and intake hoses for leaks",
         "Clean MAF with dedicated cleaner only",
         "Compare live MAF reading with expected values"]),
    "P0113": _entry(
        "Intake Air Temperature Sensor 1 Circuit High", "medium",
        ["Disconnected/corroded connector", "Open wiring", "Faulty sensor"],
        ["Inspect connector and wiring",
         "Measure sensor resistance vs temperature table",
         "Check signal voltage at the ECU"]),
    "P0128": _entry(
        "Coolant Thermostat (Coolant Temperature Below Thermostat Regulating Temperature)", "medium",
        ["Thermostat stuck open",
         "Low coolant level",
         "Faulty coolant temperature sensor"],
        ["Watch live coolant temperature during warm-up",
         "Check coolant level",
         "Test or replace thermostat with gasket"]),
    "P0135": _entry(
        "O2 Sensor Heater Circuit (Bank 1, Sensor 1)", "medium",
        ["Burned sensor heater element",
         "Blown fuse or damaged wiring",
         "Corroded connector"],
        ["Measure heater element resistance",
         "Check fuse, power and ground",
         "Replace sensor if heater is open"]),
    "P0141": _entry(
        "O2 Sensor Heater Circuit (Bank 1, Sensor 2)", "low",
        ["Burned heater element", "Damaged wiring/connector", "Blown fuse"],
        ["Measure heater resistance",
         "Check power, ground and fuse",
         "Replace sensor if needed"]),
    "P0171": _entry(
        "System Too Lean (Bank 1)", "high",
        ["Vacuum/air leak",
         "Dirty MAF sensor",
         "Low fuel pressure or clogged injectors"],
        ["Inspect vacuum and intake hoses",
         "Review live fuel trims",
         "Measure fuel pressure and clean MAF"]),
    "P0172": _entry(
        "System Too Rich (Bank 1)", "high",
        ["Leaking/stuck injector",
         "Faulty fuel pressure regulator",
         "Incorrect MAF/temperature reading"],
        ["Review live fuel trims",
         "Measure fuel pressure and hold pressure",
         "Check injectors and MAF"]),
    "P0201": _entry(
        "Injector Circuit / Open — Cylinder 1", "high",
        ["Disconnected/corroded injector connector",
         "Open wiring",
         "Electrically faulty injector"],
        ["Inspect connector and wiring",
         "Measure injector resistance vs other cylinders",
         "Check control pulse with a suitable test light"]),
    "P0300": _entry(
        "Random / Multiple Cylinder Misfire Detected", "critical",
        ["Weak spark plugs/coils",
         "Air leak or low fuel pressure",
         "Low cylinder compression"],
        ["Avoid prolonged driving to protect the catalyst",
         "Inspect plugs and coils",
         "Review per-cylinder misfire counters and fuel trims"]),
    "P0301": _entry(
        "Cylinder 1 Misfire Detected", "high",
        ["Cylinder 1 plug/coil", "Cylinder 1 injector", "Low cylinder compression"],
        ["Swap coil/plug with another cylinder and see if code moves",
         "Check injector and connector",
         "Measure compression if fault remains"]),
    "P0302": _entry(
        "Cylinder 2 Misfire Detected", "high",
        ["Cylinder 2 plug/coil", "Cylinder 2 injector", "Low cylinder compression"],
        ["Swap coil/plug and see if code moves",
         "Check injector and connector",
         "Measure compression if fault remains"]),
    "P0303": _entry(
        "Cylinder 3 Misfire Detected", "high",
        ["Cylinder 3 plug/coil", "Cylinder 3 injector", "Low cylinder compression"],
        ["Swap coil/plug and see if code moves",
         "Check injector and connector",
         "Measure compression if fault remains"]),
    "P0304": _entry(
        "Cylinder 4 Misfire Detected", "high",
        ["Cylinder 4 plug/coil", "Cylinder 4 injector", "Low cylinder compression"],
        ["Swap coil/plug and see if code moves",
         "Check injector and connector",
         "Measure compression if fault remains"]),
    "P0325": _entry(
        "Knock Sensor 1 Circuit (Bank 1 or Single Sensor)", "medium",
        ["Faulty knock sensor",
         "Damaged wiring/connector",
         "Incorrect sensor torque"],
        ["Inspect connector and wiring",
         "Verify sensor torque per manual",
         "Replace sensor if code persists"]),
    "P0335": _entry(
        "Crankshaft Position Sensor 'A' Circuit", "critical",
        ["Faulty crankshaft sensor",
         "Damaged wiring/connector",
         "Dirty/damaged reluctor ring"],
        ["Inspect connector and wiring",
         "Watch RPM signal while cranking",
         "Test sensor and air gap"]),
    "P0340": _entry(
        "Camshaft Position Sensor 'A' Circuit (Bank 1 or Single Sensor)", "high",
        ["Faulty camshaft sensor",
         "Damaged wiring/connector",
         "Mechanical timing problem"],
        ["Check connector, power and ground",
         "Observe signal with live data/oscilloscope",
         "Verify timing marks if needed"]),
    "P0401": _entry(
        "Exhaust Gas Recirculation Flow Insufficient Detected", "medium",
        ["EGR valve stuck closed with carbon",
         "Blocked EGR passages",
         "Valve control/vacuum problem"],
        ["Inspect EGR valve movement",
         "Clean carbon-blocked passages",
         "Compare commanded vs actual EGR in live data"]),
    "P0420": _entry(
        "Catalyst System Efficiency Below Threshold (Bank 1)", "medium",
        ["Degraded catalyst",
         "Faulty downstream O2 sensor",
         "Exhaust leak or prior misfire"],
        ["Fix any misfire/exhaust leak first",
         "Compare upstream vs downstream O2 signals",
         "Evaluate catalyst after sensors are verified"]),
    "P0430": _entry(
        "Catalyst System Efficiency Below Threshold (Bank 2)", "medium",
        ["Degraded catalyst",
         "Faulty downstream O2 sensor",
         "Exhaust leak or prior misfire"],
        ["Fix misfire/exhaust leak first",
         "Compare Bank 2 upstream vs downstream O2",
         "Evaluate catalyst after sensors are verified"]),
    "P0440": _entry(
        "Evaporative Emission Control System Malfunction", "low",
        ["Loose fuel cap", "Damaged EVAP hose", "Stuck purge/vent valve"],
        ["Tighten fuel cap, clear and monitor",
         "Visually inspect hoses",
         "Test purge and vent valves"]),
    "P0442": _entry(
        "Evaporative Emission System Leak Detected (Small Leak)", "low",
        ["Damaged/loose fuel cap",
         "Cracked hose or fitting",
         "Vent valve not sealing"],
        ["Check fuel cap and seal",
         "Inspect hoses and fittings",
         "Smoke test to locate the leak"]),
    "P0446": _entry(
        "Evaporative Emission System Vent Control Circuit", "low",
        ["Electrically faulty vent valve",
         "Damaged wiring/connector",
         "Blocked vent filter/hose"],
        ["Inspect connector/wiring near canister",
         "Measure valve resistance",
         "Check vent path for blockage"]),
    "P0455": _entry(
        "Evaporative Emission System Leak Detected (Large Leak)", "low",
        ["Missing/open fuel cap",
         "Disconnected or cut EVAP hose",
         "Cracked charcoal canister"],
        ["Check fuel cap first",
         "Trace EVAP hoses from tank to engine",
         "Smoke test if leak is not visible"]),
    "P0500": _entry(
        "Vehicle Speed Sensor 'A'", "medium",
        ["Faulty speed sensor", "Damaged wiring/connector", "Damaged reluctor"],
        ["Compare live vehicle speed with speedometer",
         "Inspect connector and wiring",
         "Test sensor signal while wheels turn safely"]),
    "P0507": _entry(
        "Idle Air Control System RPM Higher Than Expected", "medium",
        ["Vacuum/air leak",
         "Dirty/sticking throttle body",
         "Stuck idle air control valve"],
        ["Check for vacuum leaks",
         "Clean throttle body and relearn idle per manual",
         "Compare live RPM with target"]),
    "P0606": _entry(
        "ECM/PCM Processor", "critical",
        ["Poor ECU power/ground",
         "Incomplete ECU programming",
         "Internal ECU fault"],
        ["Check battery voltage and ECU powers/grounds",
         "Check for software updates with dealer/specialist",
         "Do not replace ECU before ruling out power/wiring"]),
    "P0700": _entry(
        "Transmission Control System (MIL Request)", "high",
        ["Companion code stored in the TCM",
         "Transmission electrical/hydraulic problem"],
        ["Read TCM codes directly",
         "Check transmission fluid level/condition per procedure",
         "Do not diagnose from P0700 alone"]),
    "P0715": _entry(
        "Input/Turbine Speed Sensor 'A' Circuit", "high",
        ["Faulty input speed sensor",
         "Damaged wiring/connector",
         "Degraded/metal-contaminated fluid"],
        ["Watch input/output speeds in live data",
         "Inspect connector and wiring",
         "Check transmission fluid condition"]),
    "P0730": _entry(
        "Incorrect Gear Ratio", "high",
        ["Internal clutch slip",
         "Incorrect fluid level/pressure",
         "Incorrect speed sensor reading"],
        ["Check fluid level/condition with correct procedure",
         "Monitor gears and input/output speeds live",
         "Avoid harsh driving until diagnosed"]),
    "P0741": _entry(
        "Torque Converter Clutch Circuit Performance / Stuck Off", "medium",
        ["TCC solenoid fault",
         "Worn torque converter clutch",
         "Incorrect fluid/hydraulic pressure"],
        ["Monitor TCC command and slip in live data",
         "Check fluid and level",
         "Electrically test TCC solenoid"]),
    "P2135": _entry(
        "Throttle/Pedal Position Sensor/Switch 'A'/'B' Voltage Correlation", "high",
        ["Faulty throttle/pedal position sensor",
         "Damaged wiring/connector",
         "Dirty/sticking throttle body"],
        ["Compare A/B readings while slowly moving pedal",
         "Inspect connectors and wiring",
         "Relearn throttle body per manual after repair"]),
    "C0035": _entry(
        "Left Front Wheel Speed Sensor Circuit", "high",
        ["Faulty wheel speed sensor",
         "Broken/corroded wiring near wheel",
         "Dirty/damaged tone ring"],
        ["Watch all four wheel speeds live at low safe speed",
         "Inspect sensor wiring through steering movement",
         "Clean/inspect tone ring"]),
    "C0040": _entry(
        "Right Front Wheel Speed Sensor Circuit", "high",
        ["Faulty wheel speed sensor",
         "Broken/corroded wiring",
         "Dirty/damaged tone ring"],
        ["Watch all four wheel speeds live",
         "Inspect sensor wiring and connector",
         "Clean/inspect tone ring"]),
    "C0045": _entry(
        "Left Rear Wheel Speed Sensor Circuit", "high",
        ["Faulty wheel speed sensor",
         "Broken/corroded wiring",
         "Dirty/damaged tone ring"],
        ["Watch all four wheel speeds live",
         "Inspect sensor wiring and connector",
         "Clean/inspect tone ring"]),
    "C0050": _entry(
        "Right Rear Wheel Speed Sensor Circuit", "high",
        ["Faulty wheel speed sensor",
         "Broken/corroded wiring",
         "Dirty/damaged tone ring"],
        ["Watch all four wheel speeds live",
         "Inspect sensor wiring and connector",
         "Clean/inspect tone ring"]),
    "U0073": _entry(
        "Control Module Communication Bus 'A' Off", "critical",
        ["Short/open in CAN wiring",
         "A module pulling the bus down",
         "Weak battery voltage/ground"],
        ["Check battery voltage and grounds first",
         "Measure CAN-H/CAN-L resistance per manual",
         "Disconnect modules one by one to isolate the culprit"]),
    "U0100": _entry(
        "Lost Communication With ECM/PCM 'A'", "critical",
        ["Lost ECU power/ground", "Blown fuse", "CAN wiring or ECU fault"],
        ["Check ECU fuses, powers and grounds",
         "Check whether ECU responds to scan tool",
         "Inspect CAN wiring before replacing ECU"]),
    "U0101": _entry(
        "Lost Communication With Transmission Control Module (TCM)", "high",
        ["Lost TCM power/ground", "Blown fuse", "CAN or TCM fault"],
        ["Check TCM fuses and powers",
         "Check TCM response to scan tool",
         "Inspect CAN wiring and connectors"]),
    "U0121": _entry(
        "Lost Communication With Anti-Lock Brake System (ABS) Control Module", "high",
        ["Lost ABS power/ground", "Blown fuse", "CAN or ABS module fault"],
        ["Check ABS fuses, powers and grounds",
         "Check module response to scan tool",
         "Inspect module connector for water/corrosion"]),
    "U0155": _entry(
        "Lost Communication With Instrument Panel Cluster (IPC) Control Module", "medium",
        ["Lost cluster power/ground", "Blown fuse", "CAN or cluster fault"],
        ["Check cluster fuses and powers",
         "Verify gauges and warning lamps operation",
         "Inspect CAN wiring and connectors"]),
}


@dataclass
class DecodedCode:
    code: str
    valid: bool
    error: str = ""
    system: str = ""
    code_type: str = ""
    subsystem: str = ""
    known: bool = False
    description: str = ""
    severity: str = ""
    severity_label: str = ""
    possible_causes: list = field(default_factory=list)
    first_checks: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def normalize_code(raw: str) -> str:
    """Strip spaces, dashes and underscores, and uppercase the code."""
    if not isinstance(raw, str):
        raise TypeError("code must be a string")
    return re.sub(r"[\s\-_]", "", raw).upper()


def decode_code(raw: str) -> DecodedCode:
    """Decode a single code. Returns valid=False with a clear error message
    when the code is malformed."""
    try:
        code = normalize_code(raw)
    except TypeError as exc:
        return DecodedCode(code=str(raw), valid=False, error=str(exc))
    if not code:
        return DecodedCode(code=code, valid=False, error="Empty code")
    if len(code) != 5:
        return DecodedCode(
            code=code, valid=False,
            error=f"Code must be 5 characters (e.g. P0300), got: {code!r}")
    if not _CODE_RE.match(code):
        return DecodedCode(
            code=code, valid=False,
            error="Invalid structure: P/C/B/U + digit 0-3 + 3 hex digits "
                  "(e.g. P0300)")
    system = SYSTEMS[code[0]]
    code_type = CODE_TYPES[code[1]]
    if code[0] == "P" and code[2] in P_SUBSYSTEMS:
        subsystem = P_SUBSYSTEMS[code[2]]
    elif code[0] == "P":
        subsystem = "Powertrain subsystem (see service manual)"
    else:
        subsystem = f"{system} subsystem (see service manual)"
    result = DecodedCode(
        code=code, valid=True, system=system, code_type=code_type,
        subsystem=subsystem)
    known = KNOWN_CODES.get(code)
    if known:
        result.known = True
        result.description = known["description"]
        result.severity = known["severity"]
        result.severity_label = SEVERITY_LABELS[known["severity"]]
        result.possible_causes = list(known["possible_causes"])
        result.first_checks = list(known["first_checks"])
    else:
        result.description = ("Not in the built-in common-code database; "
                              "structure decoded only.")
        result.severity = "unknown"
        result.severity_label = SEVERITY_LABELS["unknown"]
    return result


def decode_many(codes) -> list:
    return [decode_code(c) for c in codes]


def read_codes_file(path) -> list:
    """Read codes from a text file: one code per line, blank lines and
    lines starting with # are ignored. Space/comma/semicolon separators
    within a line are also accepted."""
    text = Path(path).read_text(encoding="utf-8-sig")
    codes = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        for token in re.split(r"[\s,;]+", line):
            if token:
                codes.append(token)
    return codes


def results_to_json(results) -> str:
    return json.dumps([r.to_dict() for r in results],
                      ensure_ascii=False, indent=2)


def results_to_csv(results) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["code", "valid", "error", "system", "code_type",
                     "subsystem", "known", "description", "severity",
                     "severity_label", "possible_causes", "first_checks"])
    for r in results:
        writer.writerow([r.code, r.valid, r.error, r.system, r.code_type,
                         r.subsystem, r.known, r.description, r.severity,
                         r.severity_label, " | ".join(r.possible_causes),
                         " | ".join(r.first_checks)])
    return buf.getvalue()


def format_text(r: DecodedCode) -> str:
    if not r.valid:
        return f"{r.code or '(empty)'}: Error: {r.error}"
    lines = [
        f"=== {r.code} ===",
        f"System: {r.system}",
        f"Type: {r.code_type}",
        f"Subsystem: {r.subsystem}",
        f"Description: {r.description}",
        f"Severity (approximate): {r.severity_label}",
    ]
    if r.possible_causes:
        lines.append("Possible causes:")
        lines += [f"  - {c}" for c in r.possible_causes]
    if r.first_checks:
        lines.append("First checks:")
        lines += [f"  {i}. {s}" for i, s in enumerate(r.first_checks, 1)]
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="obd2-dtc-decoder",
        description=f"obd2-dtc-decoder v{__version__} - OBD-II diagnostic "
                    f"trouble code decoder | Developer: {DEVELOPER} | "
                    "MIT License. Examples: "
                    "python obd2_dtc_decoder.py P0300 P0171 | "
                    "python obd2_dtc_decoder.py --file examples/codes.txt "
                    "--format json")
    parser.add_argument("codes", nargs="*",
                        help="one or more codes, e.g. P0300 U0100")
    parser.add_argument("--file", "-f",
                        help="text file with one code per line "
                             "(# starts a comment)")
    parser.add_argument("--format", choices=["text", "json", "csv"],
                        default="text",
                        help="output format (default: text)")
    parser.add_argument("--output", "-o",
                        help="write the result to a file instead of printing")
    parser.add_argument("--list", action="store_true",
                        help="list the built-in common codes")
    parser.add_argument("--version", action="version",
                        version=f"obd2-dtc-decoder {__version__} - "
                                f"Developer: {DEVELOPER}")
    return parser


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.list:
        out = "\n".join(f"{c}  {KNOWN_CODES[c]['description']}"
                        for c in sorted(KNOWN_CODES))
        print(f"Built-in common codes ({len(KNOWN_CODES)}):\n{out}")
        return 0
    codes = list(args.codes)
    if args.file:
        try:
            codes += read_codes_file(args.file)
        except OSError as exc:
            print(f"Error: could not read file {args.file!r}: {exc}",
                  file=sys.stderr)
            return 2
    if not codes:
        parser.print_usage(sys.stderr)
        print("Error: enter at least one code, or use --file or --list",
              file=sys.stderr)
        return 2
    results = decode_many(codes)
    if args.format == "json":
        out = results_to_json(results)
    elif args.format == "csv":
        out = results_to_csv(results)
    else:
        out = "\n\n".join(format_text(r) for r in results)
    if args.output:
        try:
            Path(args.output).write_text(out + "\n", encoding="utf-8")
        except OSError as exc:
            print(f"Error: could not write to {args.output!r}: {exc}",
                  file=sys.stderr)
            return 2
        print(f"Wrote {len(results)} result(s) to {args.output}")
    else:
        print(out)
    return 0 if all(r.valid for r in results) else 2


if __name__ == "__main__":
    raise SystemExit(main())
