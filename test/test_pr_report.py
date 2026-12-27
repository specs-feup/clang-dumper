import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import archives
import pr_report
from licenses import NO_LICENSE, components, detect, undecided
from pr_report import download_sizes, format_size, license_changes, render, size_report

GPL, APACHE = "General Public License", "Apache License"
ENVIRONMENT = {"GH_REPO": "o/r", "PR_NUMBER": "1", "HEAD_SHA": "mine", "RUN_ID": "20"}


class LicensesTest(unittest.TestCase):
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

    def test_flags_only_what_needs_a_decision(self) -> None:
        self.assertEqual(undecided(components({
            "linux-x64/tool/foo": GPL,
            "linux-x64/tool/fine": APACHE,
            "linux-x64/tool/libzstd-dev": GPL,
            "linux-x64/tool/libgcc-99-dev": "Lesser General Public License",
            "linux-x64/includes/foo": GPL,
            "linux-x64/includes/common-licenses/x": "",
            "macos-arm64/includes/darwin-headers.txt":
                f"{NO_LICENSE}: packaged: new.h\n{NO_LICENSE}: packaged: stdint.h\n{NO_LICENSE}: excluded: xpc/xpc.h",
        })), {
            ("tool", "GPL"): {"foo": {"linux-x64"}},
            ("includes", NO_LICENSE): {"Darwin header new.h": {"macos-arm64"}},
        })


class ArchivesTest(unittest.TestCase):
    def test_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "stage/licenses").mkdir(parents=True)
            (root / "stage/licenses/foo").write_text("text")
            (root / "stage/clang-dumper").touch(0o700)
            package = root / "out/clang-dumper-linux-x64.tar.xz"
            archives.write(root / "stage", package)
            self.assertEqual(archives.read_licenses(root / "out"), {"linux-x64/tool/foo": "text"})
            first = package.read_bytes()
            os.utime(root / "stage/clang-dumper", (1, 1))
            archives.write(root / "stage", package)
            self.assertEqual(package.read_bytes(), first)

    def test_rejects_an_archive_without_licenses(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "stage").mkdir()
            archives.write(root / "stage", root / "clang-dumper-linux-x64.tar.xz")
            with self.assertRaises(SystemExit):
                archives.read_licenses(root)


class PrReportTest(unittest.TestCase):
    def render(self, old: dict | None, new: dict, sizes: tuple = ([], "")) -> str:
        current = components(new)
        changes = None if old is None else license_changes(components(old), current)
        with mock.patch.dict(os.environ, ENVIRONMENT):
            return render(undecided(current), changes, sizes, "v1")

    def test_says_when_there_is_nothing_to_do(self) -> None:
        files = {"linux-x64/tool/a": APACHE}
        body = self.render(files, files)
        self.assertIn("✅ No action needed", body)
        self.assertIn("No licenses changed since v1.", body)
        self.assertIn("cannot say what changed", self.render(None, files))

    def test_says_what_to_do(self) -> None:
        body = self.render({"linux-x64/tool/a": APACHE}, {"linux-x64/tool/a": APACHE, "linux-x64/tool/foo": GPL})
        self.assertIn("🔴 Action needed", body)
        self.assertIn("**`foo` in the executables has the GPL license** (linux-x64)", body)
        self.assertIn("**To do:** Remove it", body)
        self.assertNotIn("we can ship everything", body)

    def test_describes_changes_that_need_no_action(self) -> None:
        changes = license_changes(
            components({"linux-x64/includes/a": APACHE, "linux-x64/includes/gone": APACHE}),
            components({"linux-x64/includes/a": GPL, "linux-x64/includes/new": APACHE}))
        self.assertEqual(changes, [
            "- First use of the **GPL** license in the header packages: `a`.",
            "- Added to the header packages: `new`.",
            "- Removed from the header packages: `gone`.",
            "- `a` in the header packages went from Apache 2.0 to GPL.",
        ])

    def test_sizes_change_unit(self) -> None:
        for size, expected in ((999, "999 B"), (1000, "1.0 kB"), (999_960, "1.0 MB"), (2_500_000_000, "2.5 GB")):
            with self.subTest(size=size):
                self.assertEqual(format_size(size), expected)

    def test_compares_sizes_across_archive_formats(self) -> None:
        old = download_sizes({"clang-dumper-linux-x64": 900, "clang-dumper-linux-x64-includes.zip": 100,
                              "clang-dumper-linux-x64-plugin.so": 5, "clang-dumper-windows-arm64.exe": 100,
                              "clang-dumper-macos-x64": 7})
        new = download_sizes({"clang-dumper-linux-x64.tar.xz": 400, "clang-dumper-linux-x64-includes.tar.xz": 100,
                              "clang-dumper-windows-arm64.tar.xz": 120})
        actions, table = size_report(old, new, "v1")
        self.assertIn("| linux-x64 | 400 B | 100 B | 500 B | -50% |", table)
        self.assertIn("| macos-x64 | - | - | - | no longer built |", table)
        self.assertEqual(len(actions), 1)
        self.assertIn("The windows-arm64 download grew from 100 B to 120 B", actions[0])

    def test_keeps_one_comment_from_the_newest_run(self) -> None:
        def publish(comments: list[dict], head: str) -> list[str]:
            calls = []

            def gh(*args: str, **_: object) -> bytes:
                if "-X" in args:
                    calls.append(" ".join(args[2:4]))
                return json.dumps([comments] if "--slurp" in args else {"head": {"sha": head}}).encode()

            with mock.patch.object(pr_report, "gh", gh), mock.patch.dict(os.environ, ENVIRONMENT):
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
