#!/usr/bin/env python3
"""Print a Markdown report on the licenses and sizes of a set of release archives.

Usage: release_report.py <latest-release-dir> <archives-dir>

Fails if a license needs a decision. Header packages may contain any open source license,
because they only pass the files on. Executables contain the compiled code, so a restrictive
license needs an entry in licenses/accepted.toml. So does anything without a known license.
"""
import re
import subprocess
import sys
import tarfile
import tomllib
from collections import defaultdict
from fnmatch import fnmatchcase
from io import BytesIO
from pathlib import Path

ACCEPTED = Path(__file__).parent.parent / "licenses/accepted.toml"
PARTS = {"tool": "executables", "includes": "header packages"}
UNKNOWN = "unknown"
# A text can match several licenses.
RESTRICTIVE = {
    "AGPL": r"Affero General Public License|\bAGPL",
    "GPL": r"(?<!Lesser )(?<!Library )(?<!Affero )General Public License|License: (GNU )?GPL",
    "LGPL": r"(Lesser|Library) General Public License|\bLGPL",
    "MPL": r"Mozilla Public License",
    "EPL": r"Eclipse Public License",
    "CDDL": r"Common Development and Distribution License",
    "APSL": r"Apple Public Source License",
}
PERMISSIVE = {
    "GPL with GCC runtime exception": r"GCC Runtime Library Exception",
    "GPL with Linux system call exception": r"Linux-syscall-note|use kernel services by normal system calls",
    "Apache 2.0 with LLVM exception": r"LLVM[- ]exception",
    "Apache 2.0": r"Apache License",
    "Zope": r"Zope Public License",
    "BSD": r"Redistribution and use in source and binary forms|License: BSD",
    "MIT or ISC": r"Permission (is hereby granted, free of charge|to use, copy, modify)",
    "zlib": r"provided .as-is., without any express or implied",
    "Python": r"Python Software Foundation License|PSF License",
    "public domain": r"public domain",
}


def detect(text):
    """Return the licenses that a text mentions, or {UNKNOWN}."""
    text = re.sub(r"[\s*/#]+", " ", text)
    found = {name for name, pattern in (RESTRICTIVE | PERMISSIVE).items() if re.search(pattern, text, re.I)}
    # "X with an exception" replaces "X".
    return found - {name.split(" with ")[0] for name in found if " with " in name} or {UNKNOWN}


def read(directory):
    """Return {(part, component, license)} and {platform: {part: (download size, size on disk)}}."""
    licenses, sizes = set(), defaultdict(dict)
    for path in directory.iterdir():
        name = re.fullmatch(r"clang-dumper-(\w+-\w+)(-includes)?\.tar\.zst", path.name)
        if not name:
            continue
        part = "includes" if name[2] else "tool"
        data = subprocess.run(["zstd", "-dcq", path], stdout=subprocess.PIPE, check=True).stdout
        texts, disk = defaultdict(str), 0
        with tarfile.open(fileobj=BytesIO(data)) as archive:
            for member in filter(tarfile.TarInfo.isfile, archive):
                disk += -(-member.size // 4096) * 4096
                match member.name.split("/"):
                    case ["licenses", "common-licenses", *_]:
                        continue  # Texts that the other files refer to, whether or not we ship anything under them
                    case ["licenses", component, *_]:
                        pass
                    case ["sdk", *_]:  # The Darwin headers only have the license notice in each file
                        component = member.name
                    case _:
                        continue
                texts[component] += archive.extractfile(member).read().decode(errors="replace")
        if not texts:
            sys.exit(f"{path.name} has no license files")
        licenses |= {(part, component, license) for component, text in texts.items() for license in detect(text)}
        sizes[name[1]][part] = path.stat().st_size, disk
    return licenses, sizes


def undecided(licenses):
    """Return the entries that we may not ship without a decision."""
    accepted = tomllib.loads(ACCEPTED.read_text(encoding="utf-8"))["accepted"]
    return {(part, component, license) for part, component, license in licenses
            if (license == UNKNOWN or part == "tool" and license in RESTRICTIVE)
            and not any(part == entry["part"] and license in entry["licenses"]
                        and any(fnmatchcase(component, pattern) for pattern in entry["components"])
                        for entry in accepted)}


def listed(licenses, limit=10):
    """Return one Markdown line for each license, with the components that have it."""
    groups = defaultdict(list)
    for part, component, license in sorted(licenses):
        groups[part, license].append(f"`{component}`")
    return [f"- **{license}** license in the {PARTS[part]}: {', '.join(names[:limit])}"
            + (f" and {len(names) - limit} more" if len(names) > limit else "")
            for (part, license), names in groups.items()]


def size_table(old, new):
    lines = ["| Platform | Size | Executable | Headers | Total | Change |", "|---|---|---:|---:|---:|---:|"]
    for platform in sorted(old.keys() | new.keys()):
        for index, kind in enumerate(("Download", "On disk")):
            before, after = ([sizes[platform][part][index] if part in sizes.get(platform, {}) else 0 for part in PARTS]
                             for sizes in (old, new))
            change = f"{sum(after) / sum(before) - 1:+.0%}" if sum(before) else "new"
            cells = [f"{size / 1e6:.1f} MB" for size in (*after, sum(after))]
            lines.append(f"| {' | '.join([platform, kind, *cells, change])} |")
    return lines


def report(old, new):
    """Return the report on two results of read(), and whether a license needs a decision."""
    (old_licenses, old_sizes), (new_licenses, new_sizes) = old, new
    problems = undecided(new_licenses)
    if problems:
        lines = ["## 🔴 Action needed", "", "We may not be allowed to ship these:", "", *listed(problems), "",
                 "Remove them, or find a license or exception that lets us ship them and record it in "
                 "`licenses/accepted.toml`. This check fails until then."]
    else:
        lines = ["## ✅ No action needed", "", "We can ship everything in the executables and header packages."]
    for title, changes in (("Added", new_licenses - old_licenses), ("Removed", old_licenses - new_licenses)):
        if old_licenses and changes:
            lines += ["", f"**{title} since the latest release:**", "", *listed(changes)]
    if not old_licenses:
        lines += ["", "The latest release has no `.tar.zst` archives to compare with."]
    elif old_licenses == new_licenses:
        lines += ["", "No licenses changed since the latest release."]
    return "\n".join([*lines, "", *size_table(old_sizes, new_sizes)]), bool(problems)


if __name__ == "__main__":
    text, failed = report(*(read(Path(directory)) for directory in sys.argv[1:]))
    print(text)
    sys.exit(failed)
