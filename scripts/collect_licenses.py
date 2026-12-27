#!/usr/bin/env python3
"""Collect the license files of everything one platform's release assets redistribute.

Usage: collect_licenses.py <include-package> <build-dir> <output>

Writes <output>/<platform>-<arch>/includes, taken from the include package, and
<output>/<platform>-<arch>/tool, for the libraries linked into the executable.
The libraries come from the link itself, so a new one cannot go unnoticed: a library
without a license file is an error.
"""
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path


def linux(build, dest):
    # The linker lists every input, including the static libstdc++ and libgcc.
    inputs = (build / "tool.d").read_text().replace("\\\n", " ").split()
    paths = {Path(name.rstrip(":")).resolve() for name in inputs if name.startswith("/")}
    paths = [path for path in paths if path.exists() and not path.is_relative_to(build.resolve())]
    owners = subprocess.run(["dpkg-query", "-S", *paths], text=True, capture_output=True, check=True).stdout
    for package in {line.split(":")[0] for line in owners.splitlines()}:
        shutil.copyfile(Path("/usr/share/doc") / package / "copyright", dest / package)
    shutil.copytree("/usr/share/common-licenses", dest / "common-licenses")


def macos(build, dest):
    command = (build / "CMakeFiles/tool.dir/link.txt").read_text()
    for archive in set(re.findall(r"/[^\s,\"]+\.a\b", command)):
        # Homebrew installs a package and its license files in Cellar/<name>/<version>.
        prefix = re.match(r".*/Cellar/([^/]+)/[^/]+", str(Path(archive).resolve()))
        if not prefix:
            sys.exit(f"{archive} does not belong to a Homebrew package")
        licenses = [p for p in Path(prefix[0]).iterdir() if p.name.startswith(("LICENSE", "COPYING"))]
        if not licenses:
            sys.exit(f"{prefix[0]} has no license file")
        (dest / prefix[1]).mkdir(exist_ok=True)
        for path in licenses:
            shutil.copyfile(path, dest / prefix[1] / path.name)


def windows(build, dest):
    # Every library comes from the MSYS2 SDK, which keeps the license files of its packages.
    cache = (build / "CMakeCache.txt").read_text()
    llvm = Path(re.search(r"^LLVM_DIR:\w+=(.+)$", cache, re.M)[1])
    shutil.copytree(llvm.parents[2] / "share/licenses", dest, dirs_exist_ok=True)


def main():
    package, build, output = map(Path, sys.argv[1:])
    platform, arch = re.fullmatch(r"clang-dumper-(\w+?)-(\w+)-includes\.zip", package.name).groups()
    root = output / f"{platform}-{arch}"
    (root / "tool").mkdir(parents=True)
    {"linux": linux, "macos": macos, "windows": windows}[platform](build, root / "tool")
    with zipfile.ZipFile(package) as archive:
        for name in archive.namelist():
            if name.startswith("licenses/") and not name.endswith("/"):
                target = root / "includes" / name.removeprefix("licenses/")
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(archive.read(name))
    for part in ("tool", "includes"):
        if not any(path.is_file() for path in (root / part).rglob("*")):
            sys.exit(f"No license files found for {root.name}/{part}")


if __name__ == "__main__":
    main()
