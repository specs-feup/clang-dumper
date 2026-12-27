"""Recognizes licenses by the text of a license file or source header."""
import re

STRONG = ("Can require everything linked with it to use the same license. "
          "Check for an exception or another license to choose before it goes into an executable.")
WEAK = "Changes to this code must stay under the same license."
UNKNOWN = "Nobody has confirmed that we may redistribute this."
NO_LICENSE = "No known license"

# Name: (pattern, why it needs attention), most restrictive first. A text can match several.
LICENSES = {
    NO_LICENSE: (None, UNKNOWN),
    "AGPL": (r"Affero General Public License|\bAGPL", STRONG),
    "GPL": (r"(?<!Lesser )(?<!Library )(?<!Affero )General Public License|License: (GNU )?GPL", STRONG),
    "GPL with GCC runtime exception": (r"GCC Runtime Library Exception", None),
    "GPL with Linux system call exception": (r"Linux-syscall-note|use kernel services by normal system calls", None),
    "LGPL": (r"(Lesser|Library) General Public License|\bLGPL", WEAK),
    "MPL": (r"Mozilla Public License", WEAK),
    "EPL": (r"Eclipse Public License", WEAK),
    "CDDL": (r"Common Development and Distribution License", WEAK),
    "Apple Public Source License": (r"Apple Public Source License", WEAK),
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
    """Return the licenses that a text mentions, most restrictive first, or [NO_LICENSE]."""
    text = re.sub(r"[\s*/#]+", " ", text)
    found = [name for name, (pattern, _) in LICENSES.items() if pattern and re.search(pattern, text, re.I)]
    # "X with an exception" replaces "X".
    replaced = {name.split(" with ")[0] for name in found if " with " in name}
    return [name for name in found if name not in replaced] or [NO_LICENSE]
