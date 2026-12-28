import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from release_report import UNKNOWN, detect, report, undecided

FINE = ("tool", "llvm", "Apache 2.0 with LLVM exception")
GPL = ("tool", "foo", "GPL")


class ReleaseReportTest(unittest.TestCase):
    def test_detects_licenses(self) -> None:
        for text, expected in (
            ("GNU General\n * Public License", {"GPL"}),
            ("GNU Lesser General Public License", {"LGPL"}),
            ("GNU General Public License, GCC Runtime Library Exception", {"GPL with GCC runtime exception"}),
            ("Apache License ---- LLVM Exceptions ---- licensed under the GPLv2", {"Apache 2.0 with LLVM exception"}),
            ("All rights reserved", {UNKNOWN}),
        ):
            with self.subTest(text=text):
                self.assertEqual(detect(text), expected)

    def test_flags_only_what_needs_a_decision(self) -> None:
        unknown = ("includes", "sdk/new.h", UNKNOWN)
        accepted = {("tool", "libzstd-dev", "GPL"), ("tool", "libgcc-99-dev", "LGPL"),
                    ("includes", "sdk/stdint.h", UNKNOWN)}
        self.assertEqual(undecided({FINE, GPL, unknown, ("includes", "foo", "GPL")} | accepted), {GPL, unknown})

    def test_reports_problems_and_changes(self) -> None:
        text, failed = report(({FINE}, {}), ({GPL}, {}))
        self.assertTrue(failed)
        self.assertIn("🔴 Action needed", text)
        self.assertIn("**Added since the latest release:**\n\n- **GPL** license in the executables: `foo`", text)
        self.assertIn("**Removed since the latest release:**", text)
        text, failed = report(({FINE}, {}), ({FINE}, {}))
        self.assertFalse(failed)
        self.assertIn("No licenses changed", text)
        text, _ = report((set(), {}), ({FINE}, {}))
        self.assertIn("no `.tar.zst` archives to compare with", text)
        self.assertNotIn("Added since", text)

    def test_compares_sizes(self) -> None:
        old = {"linux-x64": {"tool": (4_000_000, 8_000_000), "includes": (1_000_000, 2_000_000)}}
        new = {"linux-x64": {"tool": (5_000_000, 8_000_000), "includes": (1_000_000, 1_000_000)}}
        text, _ = report((set(), old), (set(), new))
        self.assertEqual(text.splitlines()[-2:], [
            "| linux-x64 | Download | 5.0 MB | 1.0 MB | 6.0 MB | +20% |",
            "| linux-x64 | On disk | 8.0 MB | 1.0 MB | 9.0 MB | -10% |",
        ])


if __name__ == "__main__":
    unittest.main()
