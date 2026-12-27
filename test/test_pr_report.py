import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import pr_report
from licenses import NO_LICENSE, detect
from pr_report import details, format_size, license_section, license_table, size_table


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

    def test_detects_licenses(self) -> None:
        for text, expected in (
            ("GNU General\n * Public License", ["GPL"]),
            ("GNU Lesser General Public License", ["LGPL"]),
            ("GNU General Public License, GCC Runtime Library Exception", ["GPL with GCC runtime exception"]),
            ("Apache License ---- LLVM Exceptions ---- licensed under the GPLv2", ["Apache 2.0 with LLVM exception"]),
            ("All rights reserved", [NO_LICENSE]),
        ):
            with self.subTest(text=text):
                self.assertEqual(detect(text), expected)

    def test_table_lists_a_component_once(self) -> None:
        gpl = "General Public License, public domain"
        table = license_table({"linux-x64/tool/a": gpl, "linux-arm64/tool/a": gpl, "linux-x64/tool/b": gpl,
                               "linux-x64/tool/c": gpl, "linux-x64/includes/common-licenses/MPL": "Mozilla Public License"})
        self.assertEqual(table.splitlines()[2:], ["| ⚠️ GPL | `a` and 2 more with the same file | - |"])

    def test_warns_about_new_licenses_and_new_risky_components(self) -> None:
        old = {"linux-x64/tool/a": "Apache License", "linux-x64/includes/b": "General Public License"}
        headline, summary, _ = license_section(old, old | {
            "linux-x64/tool/new": "General Public License",
            "linux-x64/includes/more": "General Public License",
            "macos-arm64/includes/darwin-headers.txt": f"{NO_LICENSE}: packaged: x.h\n{NO_LICENSE}: excluded: y.h",
        }, "v1")
        self.assertIn("[!CAUTION]", headline)
        self.assertIn("**GPL** in the executables, **new license**: `new` (linux-x64)", headline)
        self.assertIn("**GPL** in the header packages, more code: `more`", headline)
        self.assertIn(f"**{NO_LICENSE}** in the header packages, **new license**: `Darwin header x.h`", headline)
        self.assertNotIn("y.h", headline)
        self.assertEqual(len(summary), 3)

    def test_does_not_warn_about_more_permissive_code(self) -> None:
        old = {"linux-x64/tool/a": "Apache License"}
        headline = license_section(old, old | {"linux-x64/tool/b": "Apache License"}, "v1")[0]
        self.assertEqual(headline, "No new licenses since v1, but 1 license files changed.")

    def test_states_when_nothing_changed_or_nothing_can_be_compared(self) -> None:
        files = {"linux-x64/tool/a": "MIT"}
        self.assertEqual(license_section(files, files, "v1")[0], "No license changes since v1.")
        self.assertIn("cannot be detected", license_section(None, files, "v1")[0])

    def test_says_when_details_are_cut_short(self) -> None:
        self.assertIn("first 1 of 2 lines", details("Diff", ["aaaa", "bbbb"], 6))
        self.assertNotIn("Cut short", details("Diff", ["aaaa", "bbbb"], 10))

    def test_keeps_one_comment_from_the_newest_run(self) -> None:
        def publish(comments: list[dict], head: str) -> list[str]:
            calls = []

            def gh(*args: str, **_: object) -> bytes:
                if "-X" in args:
                    calls.append(" ".join(args[2:4]))
                return json.dumps([comments] if "--slurp" in args else {"head": {"sha": head}}).encode()

            environment = {"GH_REPO": "o/r", "PR_NUMBER": "1", "HEAD_SHA": "mine", "RUN_ID": "20"}
            with mock.patch.object(pr_report, "gh", gh), mock.patch.dict(os.environ, environment):
                pr_report.publish("body")
            return calls

        def comment(run: int, login: str = "github-actions[bot]") -> dict:
            return {"id": 7, "user": {"login": login}, "body": f"{pr_report.MARKER}{run} -->"}

        create, update = ["POST repos/o/r/issues/1/comments"], ["PATCH repos/o/r/issues/comments/7"]
        self.assertEqual(publish([], "mine"), create)
        self.assertEqual(publish([comment(10, "someone")], "mine"), create)
        self.assertEqual(publish([comment(10)], "mine"), update)
        self.assertEqual(publish([comment(30)], "mine"), [])
        self.assertEqual(publish([comment(10)], "newer commit"), [])
        self.assertEqual(publish([], "newer commit"), [])


if __name__ == "__main__":
    unittest.main()
