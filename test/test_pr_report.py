import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from pr_report import END, START, details, format_size, license_section, replace_section, size_table


class PrReportTest(unittest.TestCase):
    def test_sizes_change_unit(self) -> None:
        for size, expected in (
            (0, "0 B"), (999, "999 B"), (1000, "1.00 kB"), (999_994, "999.99 kB"),
            (999_996, "1.00 MB"), (45_273_211, "45.27 MB"), (2_500_000_000, "2.50 GB"),
        ):
            with self.subTest(size=size):
                self.assertEqual(format_size(size), expected)
        self.assertEqual(format_size(-20_852_328, "+"), "-20.85 MB")

    def test_table_shows_new_and_missing_packages(self) -> None:
        table = size_table({"gone": 1000, "kept": 2000}, {"kept": 1000, "new": 5}, "v1")
        self.assertIn("| gone | 1.00 kB | - | **no longer built** |", table)
        self.assertIn("| kept | 2.00 kB | 1.00 kB | -1.00 kB (-50.0%) |", table)
        self.assertIn("| new | - | 5 B | new |", table)

    def test_reports_every_kind_of_license_change(self) -> None:
        headline, summary, diff = license_section(
            {"same": "a", "gone": "b", "edited": "MIT"}, {"same": "a", "new": "c", "edited": "GPL"}, "v1")
        self.assertIn("3 license files changed since v1", headline)
        self.assertEqual(summary, ["- changed: `edited`", "- removed: `gone`", "- added: `new`"])
        self.assertIn("-MIT", diff)
        self.assertIn("+GPL", diff)

    def test_states_when_nothing_changed_or_nothing_can_be_compared(self) -> None:
        self.assertEqual(license_section({"a": "x"}, {"a": "x"}, "v1")[0], "No license changes since v1.")
        self.assertIn("cannot be detected", license_section(None, {"a": "x"}, "v1")[0])

    def test_says_when_details_are_cut_short(self) -> None:
        self.assertIn("first 1 of 2 lines", details("Diff", ["aaaa", "bbbb"], 6))
        self.assertNotIn("Cut short", details("Diff", ["aaaa", "bbbb"], 10))

    def test_replaces_only_its_own_section(self) -> None:
        first = replace_section("Description", f"{START}one{END}")
        self.assertEqual(first, f"Description\n\n{START}one{END}")
        self.assertEqual(replace_section(first + "\nfooter", f"{START}two{END}"),
                         f"Description\n\n{START}two{END}\nfooter")


if __name__ == "__main__":
    unittest.main()
