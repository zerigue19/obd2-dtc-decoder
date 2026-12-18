# -*- coding: utf-8 -*-
"""Tests for obd2-dtc-decoder — run: python -m unittest discover -s tests -v"""
import csv
import io
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from obd2_dtc_decoder import (  # noqa: E402
    KNOWN_CODES, decode_code, decode_many, format_text, main, normalize_code,
    read_codes_file, results_to_csv, results_to_json,
)

ARABIC_RE = re.compile(r"[\u0600-\u06FF]")


class TestStructure(unittest.TestCase):
    def test_powertrain_generic_misfire(self):
        r = decode_code("P0300")
        self.assertTrue(r.valid)
        self.assertTrue(r.system.startswith("Powertrain"))
        self.assertIn("Generic", r.code_type)
        self.assertIn("Ignition", r.subsystem)

    def test_systems(self):
        self.assertTrue(decode_code("C0035").system.startswith("Chassis"))
        self.assertTrue(decode_code("B0020").system.startswith("Body"))
        self.assertTrue(decode_code("U0100").system.startswith("Network"))

    def test_manufacturer_code_type(self):
        r = decode_code("P1234")
        self.assertTrue(r.valid)
        self.assertIn("Manufacturer", r.code_type)

    def test_normalization(self):
        self.assertEqual(normalize_code(" p-0300 "), "P0300")
        self.assertTrue(decode_code("p0171").valid)

    def test_emission_subsystem(self):
        self.assertIn("emission", decode_code("P0420").subsystem.lower())


class TestInvalid(unittest.TestCase):
    def test_invalid_codes(self):
        for bad in ["", "P300", "P03000", "X0300", "P4300", "P03ZZ", "12345"]:
            r = decode_code(bad)
            self.assertFalse(r.valid, bad)
            self.assertTrue(r.error, bad)


class TestKnownCodes(unittest.TestCase):
    def test_database_size_and_required_codes(self):
        self.assertGreaterEqual(len(KNOWN_CODES), 30)
        for code in ["P0300", "P0301", "P0302", "P0303", "P0304", "P0171",
                     "P0172", "P0420", "P0442", "P0455", "P0128", "P0113",
                     "P0101", "P0401", "P0700", "P0715", "U0100", "U0073",
                     "C0035"]:
            self.assertIn(code, KNOWN_CODES)

    def test_known_code_details(self):
        r = decode_code("P0420")
        self.assertTrue(r.known)
        self.assertIn("Catalyst", r.description)
        self.assertIn(r.severity, ["low", "medium", "high", "critical"])
        self.assertGreaterEqual(len(r.possible_causes), 2)
        self.assertGreaterEqual(len(r.first_checks), 2)

    def test_unknown_but_valid(self):
        r = decode_code("P0999")
        self.assertTrue(r.valid)
        self.assertFalse(r.known)
        self.assertEqual(r.severity, "unknown")
        self.assertTrue(r.system.startswith("Powertrain"))

    def test_english_only_output(self):
        for code in ["P0300", "P0420", "U0100", "P0999", "BAD"]:
            text = format_text(decode_code(code))
            self.assertIsNone(ARABIC_RE.search(text), code)
        self.assertIn("System:", format_text(decode_code("P0300")))
        self.assertIn("Possible causes:", format_text(decode_code("P0300")))


class TestBatchAndExport(unittest.TestCase):
    def test_batch_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "codes.txt"
            path.write_text("# comment\nP0300\n\nP0171, U0100\nBAD\n",
                            encoding="utf-8")
            codes = read_codes_file(path)
        self.assertEqual(codes, ["P0300", "P0171", "U0100", "BAD"])
        results = decode_many(codes)
        self.assertEqual([r.valid for r in results], [True, True, True, False])

    def test_json_export(self):
        data = json.loads(results_to_json(decode_many(["P0300", "BAD"])))
        self.assertEqual(len(data), 2)
        self.assertEqual(data[0]["code"], "P0300")
        self.assertTrue(data[0]["known"])
        self.assertIn("Misfire", data[0]["description"])
        self.assertFalse(data[1]["valid"])

    def test_csv_export(self):
        rows = list(csv.DictReader(io.StringIO(
            results_to_csv(decode_many(["U0073"])))))
        self.assertEqual(rows[0]["code"], "U0073")
        self.assertIn("Communication Bus", rows[0]["description"])


class TestCli(unittest.TestCase):
    def test_cli_valid_and_invalid_exit_codes(self):
        self.assertEqual(main(["P0300"]), 0)
        self.assertEqual(main(["NOPE"]), 2)
        self.assertEqual(main([]), 2)

    def test_cli_missing_file(self):
        self.assertEqual(main(["--file", "no_such_file_xyz.txt"]), 2)


class TestGuiImport(unittest.TestCase):
    def test_gui_imports_without_opening_window(self):
        import gui  # importing alone must not create a window
        self.assertTrue(callable(gui.main))
        self.assertTrue(callable(gui.build_app))


if __name__ == "__main__":
    unittest.main()
