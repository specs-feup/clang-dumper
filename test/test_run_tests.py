#!/usr/bin/env python3

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from run_tests import (
    check_address_consistency,
    configure_bundle_paths,
    compare_build_outputs,
    include_flags,
    normalize_captured_output,
    normalize_static_output,
    normalize_system_source_blocks,
    unresolved_node_ids,
)


def source_record(
    expansion_path: str,
    source: str,
    *,
    spelling_path: str | None = None,
    system_header: bool = False,
) -> str:
    lines = [
        "<IntegerLiteralData>",
        "ADDR_001",
        "IntegerLiteral",
        expansion_path,
        "4",
        "8",
        "<end>",
        "1" if spelling_path is not None else "0",
    ]
    if spelling_path is not None:
        lines.extend([spelling_path, "2", "3", "<end>"])
    lines.extend(
        [
            "1" if system_header else "0",
            "ADDR_002",
            "0",
            "0",
            "0",
            "%CLAVA_SOURCE_BEGIN%",
            source,
            "%CLAVA_SOURCE_END%",
            "42",
        ]
    )
    return "\n".join(lines)


class NormalizeSystemSourceBlocksTest(unittest.TestCase):
    def test_preserves_test_file_source(self) -> None:
        output = source_record("<TEST_DIR>/literal.c", "1.2")
        self.assertEqual(normalize_system_source_blocks(output), output)

    def test_normalizes_direct_system_header_source(self) -> None:
        output = source_record(
            "<SYSTEM_INCLUDE>/stdlib.h",
            "system\nheader\ntext",
            system_header=True,
        )
        self.assertIn(
            "%CLAVA_SYSTEM_SOURCE_BLOCK%",
            normalize_system_source_blocks(output),
        )
        self.assertNotIn(
            "system\nheader\ntext",
            normalize_system_source_blocks(output),
        )

    def test_normalizes_macro_spelled_in_compiler_header(self) -> None:
        output = source_record(
            "<TEST_DIR>/boolean.c",
            "1",
            spelling_path="<CLANG_INCLUDE>/stdbool.h",
        )
        self.assertIn(
            "%CLAVA_SYSTEM_SOURCE_BLOCK%",
            normalize_system_source_blocks(output),
        )

    def test_normalizes_internal_compiler_source(self) -> None:
        output = source_record("<built-in>", "__DBL_MAX__")
        self.assertIn(
            "%CLAVA_SYSTEM_SOURCE_BLOCK%",
            normalize_system_source_blocks(output),
        )

    def test_uses_system_header_flag_for_unrecognized_paths(self) -> None:
        output = source_record(
            "/vendor/sdk/header.h",
            "VENDOR_MACRO",
            system_header=True,
        )
        self.assertIn(
            "%CLAVA_SYSTEM_SOURCE_BLOCK%",
            normalize_system_source_blocks(output),
        )

    def test_preserves_macro_spelled_in_test_file(self) -> None:
        output = source_record(
            "<built-in>",
            "TEST_MACRO",
            spelling_path="<TEST_DIR>/macro.h",
        )
        self.assertEqual(normalize_system_source_blocks(output), output)

    def test_preserves_invalid_empty_source(self) -> None:
        output = "\n".join(
            [
                "<IntegerLiteralData>",
                "ADDR_001",
                "IntegerLiteral",
                "<invalid>",
                "0",
                "1",
                "ADDR_002",
                "0",
                "0",
                "0",
                "%CLAVA_SOURCE_BEGIN%",
                "",
                "%CLAVA_SOURCE_END%",
            ]
        )
        self.assertEqual(normalize_system_source_blocks(output), output)

    def test_does_not_apply_previous_record_provenance(self) -> None:
        system_record = source_record(
            "<SYSTEM_INCLUDE>/stdlib.h",
            "SYSTEM_TEXT",
            system_header=True,
        )
        test_record = source_record("<TEST_DIR>/literal.c", "LOCAL_TEXT")
        normalized = normalize_system_source_blocks(system_record + "\n" + test_record)
        self.assertNotIn("SYSTEM_TEXT", normalized)
        self.assertIn("LOCAL_TEXT", normalized)


class NormalizeSystemPathsTest(unittest.TestCase):
    def test_normalizes_entrypoint_windows_include_archive_paths(self) -> None:
        configure_bundle_paths("C:/a/clang-dumper/clang-dumper/custom-root")
        self.addCleanup(configure_bundle_paths, None)
        output = "\n".join(
            [
                r"C:\a\clang-dumper\clang-dumper\custom-root\mingw\c++\v1\vector",
                r"C:\a\clang-dumper\clang-dumper\custom-root\clang\stddef.h",
                r"C:\a\clang-dumper\clang-dumper\custom-root\mingw\stdio.h",
            ]
        )

        normalized, _ = normalize_captured_output(output, "<TEST_DIR>")

        self.assertIn("<SYSTEM_INCLUDE>/c++", normalized)
        self.assertIn("<CLANG_INCLUDE>", normalized)
        self.assertIn("<SYSTEM_INCLUDE>", normalized)
        self.assertNotIn("custom-root", normalized)


class IncludeFlagsTest(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve() / "package"
        for name in ("package/usr/c++", "package/Frameworks", "outside"):
            (self.root.parent / name).mkdir(parents=True)

    def flags(self, entries: object) -> list[str]:
        (self.root / "entrypoints.json").write_text(json.dumps(entries))
        return include_flags(self.root)

    def test_preserves_flags_and_order(self) -> None:
        self.assertEqual(
            self.flags([["-isystem", "usr/c++"], ["-iframework", "Frameworks"], ["-isystem", "usr"]]),
            [
                "-isystem", str(self.root / "usr/c++"),
                "-iframework", str(self.root / "Frameworks"),
                "-isystem", str(self.root / "usr"),
            ],
        )

    def test_rejects_invalid_manifests(self) -> None:
        for entries in (
            {"-isystem": "usr"},
            ["usr"],
            [["-isystem"]],
            [["-I", "usr"]],
            [["-isystem", 1]],
            [["-isystem", "missing"]],
            [["-isystem", "../outside"]],
            [["-isystem", str(self.root / "usr")]],
        ):
            with self.subTest(entries=entries), self.assertRaises(ValueError):
                self.flags(entries)


class NormalizeUnsignedLongLongTest(unittest.TestCase):
    def test_preserves_real_unsigned_long_long_builtin(self) -> None:
        output = "\n".join(
            [
                "<BuiltinTypeData>",
                "ADDR_001",
                "BuiltinType",
                "unsigned long long",
                "NONE",
                "0",
                "0",
                "0",
                "nullptr_type",
                "ULongLong",
                "unsigned long long",
                "<Id to Class Map>",
                "ADDR_001",
                "BuiltinType",
                "<Visited Children>",
                "ADDR_002",
                "0",
                "<VarDeclData>",
                "ADDR_002",
                "VarDecl",
                "<TEST_DIR>/builtin_types.cpp",
                "12",
                "2",
                "<TEST_DIR>/builtin_types.cpp",
                "12",
                "21",
                "0",
                "0",
                "0",
                "0",
                "0",
                "0",
                "0",
                "0",
                "",
                "unsignedLongLong",
                "0",
                "0",
                "0",
                "None",
                "Default",
                "ADDR_001",
            ]
        )

        self.assertEqual(normalize_static_output(output), output)

    def test_normalizes_external_unsigned_long_long_typedef_builtin(self) -> None:
        output = "\n".join(
            [
                "<BuiltinTypeData>",
                "ADDR_001",
                "BuiltinType",
                "unsigned long long",
                "NONE",
                "0",
                "0",
                "0",
                "nullptr_type",
                "ULongLong",
                "unsigned long long",
                "<Id to Class Map>",
                "ADDR_001",
                "BuiltinType",
                "<Visited Children>",
                "ADDR_002",
                "0",
                "<TypedefNameDeclData>",
                "ADDR_002",
                "TypedefDecl",
                "<SYSTEM_INCLUDE>/stdint.h",
                "27",
                "1",
                "<SYSTEM_INCLUDE>/stdint.h",
                "27",
                "20",
                "0",
                "1",
                "0",
                "0",
                "1",
                "0",
                "0",
                "0",
                "",
                "uint64_t",
                "0",
                "0",
                "0",
                "None",
                "Default",
                "ADDR_003",
                "ADDR_001",
            ]
        )

        normalized = normalize_static_output(output)

        self.assertIn("\nunsigned long\n", normalized)
        self.assertIn("\nULong\n", normalized)
        self.assertNotIn("\nunsigned long long\n", normalized)
        self.assertNotIn("\nULongLong\n", normalized)


class NodeClosureTest(unittest.TestCase):
    def test_accepts_resolved_node_ids(self) -> None:
        output = "\n".join(
            [
                "<TypedefNameDeclData>",
                "ADDR_001",
                "ADDR_002",
                "<Id to Class Map>",
                "ADDR_001",
                "TypedefDecl",
                "<Id to Class Map>",
                "ADDR_002",
                "BuiltinType",
            ]
        )

        self.assertEqual(unresolved_node_ids(output), [])

    def test_reports_unresolved_node_ids(self) -> None:
        output = "\n".join(
            [
                "<TypedefNameDeclData>",
                "ADDR_001",
                "ADDR_002",
                "<Top Level Attributes>",
                "ADDR_003",
                "<Id to Class Map>",
                "ADDR_001",
                "TypedefDecl",
            ]
        )

        self.assertEqual(unresolved_node_ids(output), ["ADDR_002", "ADDR_003"])


class AddressConsistencyTest(unittest.TestCase):
    def test_accepts_single_format(self) -> None:
        self.assertEqual(
            check_address_consistency(
                {"ADDR_001": ["0x7fffff939e08_1", "0x7fffff939e08_1"]}
            ),
            [],
        )
        self.assertEqual(
            check_address_consistency(
                {"ADDR_001": ["00007fffff939e08_1", "00007fffff939e08_1"]}
            ),
            [],
        )

    def test_rejects_mixed_address_formats(self) -> None:
        # Same pointer emitted in LLVM raw_ostream format (0x-prefixed) and
        # CRT %p format (zero-padded, no prefix): the signature of a node ID
        # bypassing clava::getId, which breaks Clava on Windows.
        errors = check_address_consistency(
            {"ADDR_001": ["0x7fffff93a898_1", "00007fffff93a898_1"]}
        )
        self.assertEqual(len(errors), 1)
        self.assertIn("Inconsistent address format", errors[0])

    def test_rejects_different_addresses(self) -> None:
        errors = check_address_consistency(
            {"ADDR_001": ["0x7fffff93a898_1", "0x7fffff9390f0_1"]}
        )
        self.assertEqual(len(errors), 1)
        self.assertIn("Inconsistent address for", errors[0])


class CompareBuildOutputsTest(unittest.TestCase):
    def test_accepts_outputs_that_differ_only_in_addresses(self) -> None:
        dump = "<Id to Class Map>\n{a}\nFunctionDecl\n{b}\n{a}\n"
        self.assertIsNone(
            compare_build_outputs(
                (0, "", dump.format(a="0x5555_1", b="0x6666_1")),
                (0, "", dump.format(a="0x7777_1", b="00000000aaaaaaaa_1")),
            )
        )

    def test_rejects_moved_diagnostic(self) -> None:
        warning = "input.c:1:5: warning: unused variable 'x'\n"
        dump = "<VarDeclData>\n0x5555_1\n"
        mismatch = compare_build_outputs(
            (0, "", warning + dump),
            (0, "", dump + warning),
        )
        self.assertIsNotNone(mismatch)
        self.assertIn("stderr differs at line 1", mismatch)

    def test_rejects_different_address_identity(self) -> None:
        mismatch = compare_build_outputs(
            (0, "", "0x5555_1\n0x5555_1\n"),
            (0, "", "0x7777_1\n0x8888_1\n"),
        )
        self.assertIsNotNone(mismatch)

    def test_rejects_different_exit_codes(self) -> None:
        mismatch = compare_build_outputs((0, "", ""), (1, "", ""))
        self.assertEqual(mismatch, "Exit code 0, compared build exited with 1")


if __name__ == "__main__":
    unittest.main()
