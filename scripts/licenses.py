#!/usr/bin/env python3
"""Decides whether we may ship the licenses found in the release archives.

Usage: licenses.py <archives-dir>, which fails if something needs a decision.

Header packages may contain any open source license, because they only pass the files on
with their license texts. Executables contain the compiled code, so a license with
conditions on the whole program or on linking needs an entry in licenses/accepted.toml.
So does anything without a known license.
"""
import re
import sys
import tomllib
from fnmatch import fnmatchcase
from pathlib import Path

from archives import read_licenses

ACCEPTED = Path(__file__).resolve().parent.parent / "licenses/accepted.toml"
PARTS = {"tool": "executables", "includes": "header packages"}
DARWIN = "Darwin header "
NO_LICENSE = "No known license"
WHOLE_PROGRAM = "It can require us to release all of clang-dumper under the same license."
OWN_CODE = "It sets conditions on how we link it, such as offering its source code."

# Name: (pattern, the risk of having it in an executable). A text can match several.
LICENSES = {
    NO_LICENSE: (None, "We do not know whether we are allowed to redistribute it."),
    "AGPL": (r"Affero General Public License|\bAGPL", WHOLE_PROGRAM),
    "GPL": (r"(?<!Lesser )(?<!Library )(?<!Affero )General Public License|License: (GNU )?GPL", WHOLE_PROGRAM),
    "GPL with GCC runtime exception": (r"GCC Runtime Library Exception", None),
    "GPL with Linux system call exception": (r"Linux-syscall-note|use kernel services by normal system calls", None),
    "LGPL": (r"(Lesser|Library) General Public License|\bLGPL", OWN_CODE),
    "MPL": (r"Mozilla Public License", OWN_CODE),
    "EPL": (r"Eclipse Public License", OWN_CODE),
    "CDDL": (r"Common Development and Distribution License", OWN_CODE),
    "Apple Public Source License": (r"Apple Public Source License", OWN_CODE),
    "Apache 2.0 with LLVM exception": (r"LLVM[- ]exception", None),
    "Apache 2.0": (r"Apache License", None),
    "Zope Public License": (r"Zope Public License", None),
    "BSD": (r"Redistribution and use in source and binary forms|License: BSD", None),
    "MIT or ISC": (r"Permission (is hereby granted, free of charge|to use, copy, modify)", None),
    "zlib": (r"provided .as-is., without any express or implied", None),
    "Python": (r"Python Software Foundation License|PSF License", None),
    "Public domain": (r"public domain", None),
}


def detect(text):
    """Return the licenses that a text mentions, or [NO_LICENSE]."""
    text = re.sub(r"[\s*/#]+", " ", text)
    found = [name for name, (pattern, _) in LICENSES.items() if pattern and re.search(pattern, text, re.I)]
    # "X with an exception" replaces "X".
    replaced = {name.split(" with ")[0] for name in found if " with " in name}
    return [name for name in found if name not in replaced] or [NO_LICENSE]


def components(files):
    """Turn the result of read_licenses into {(part, component): {license: platforms}}."""
    texts, result = {}, {}

    def add(part, component, names, platform):
        for name in names:
            result.setdefault((part, component), {}).setdefault(name, set()).add(platform)

    for path, text in files.items():
        platform, part, component, *_ = path.split("/")
        if component == "darwin-headers.txt":
            for line in text.splitlines():
                names, action, header = line.split(": ")
                if action == "packaged":
                    add(part, DARWIN + header, names.split(", "), platform)
        # Texts that the other files refer to, whether or not we ship anything under them
        elif component != "common-licenses":
            texts[part, component, platform] = texts.get((part, component, platform), "") + text
    for (part, component, platform), text in texts.items():
        add(part, component, detect(text), platform)
    return result


def undecided(found):
    """Return {(part, license): {component: platforms}} for everything that needs a decision."""
    entries = tomllib.loads(ACCEPTED.read_text(encoding="utf-8"))["accepted"]

    def accepted(part, component, name):
        return any(part == entry["part"] and name in entry["licenses"]
                   and any(fnmatchcase(component, pattern) for pattern in entry["components"]) for entry in entries)

    result = {}
    for (part, component), names in found.items():
        for name, platforms in names.items():
            risky = name == NO_LICENSE or (part == "tool" and LICENSES[name][1])
            if risky and not accepted(part, component, name):
                result.setdefault((part, name), {})[component] = platforms
    return result


def main():
    problems = undecided(components(read_licenses(Path(sys.argv[1]))))
    for (part, name), names in problems.items():
        print(f"::error::{name} in the {PARTS[part]}: {', '.join(sorted(names))}. {LICENSES[name][1]}")
    sys.exit(bool(problems))


if __name__ == "__main__":
    main()
