import json
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import archives
import pr_report
from licenses import NO_LICENSE, components, detect, undecided
from pr_report import format_size, license_changes, measure, render, size_report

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
            package = root / "out/clang-dumper-linux-x64.tar.zst"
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
            archives.write(root / "stage", root / "clang-dumper-linux-x64.tar.zst")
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

    def test_measures_every_release_format(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "stage").mkdir()
            for name in ("a", "b"):
                (root / "stage" / name).write_bytes(bytes(5000))
            files = root / "files"
            archives.write(root / "stage", files / "clang-dumper-linux-x64-includes.tar.zst")
            with zipfile.ZipFile(files / "clang-dumper-linux-arm64-includes.zip", "w") as archive:
                archive.write(root / "stage/a", "a")
            (files / "clang-dumper-windows-arm64.exe").write_bytes(bytes(1))
            (files / "clang-dumper-linux-x64-plugin.tar.zst").touch()
            sizes = measure(files)
        self.assertEqual({platform: {kind: package["On disk"] for kind, package in packages.items()}
                          for platform, packages in sizes.items()},
                         {"linux-x64": {True: 16384}, "linux-arm64": {True: 8192}, "windows-arm64": {False: 4096}})
        self.assertEqual(sizes["windows-arm64"][False]["Download"], 1)

    def test_compares_download_and_disk_sizes(self) -> None:
        def package(download: int, disk: int) -> dict[str, int]:
            return {"Download": download, "On disk": disk}

        actions, table = size_report(
            {"linux-x64": {False: package(900, 900), True: package(100, 400)}, "macos-x64": {False: package(7, 7)}},
            {"linux-x64": {False: package(400, 900), True: package(100, 600)}, "new": {False: package(1, 2)}}, "v1")
        self.assertEqual(table.splitlines()[2:], [
            "| linux-x64 | Download | 400 B | 100 B | 500 B | -50% |",
            "|  | On disk | 900 B | 600 B | 1.5 kB | +15% |",
            "| macos-x64 | | | | | no longer built |",
            "| new | Download | 1 B | - | 1 B | new |",
            "|  | On disk | 2 B | - | 2 B | new |",
        ])
        self.assertEqual(len(actions), 1)
        self.assertIn("linux-x64 grew from 1.3 kB to 1.5 kB** (on disk)", actions[0])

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
