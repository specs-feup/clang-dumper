#!/usr/bin/env python3
"""Pack an executable with the license files of the libraries linked into it.

Usage: package_tool.py <executable> <build-dir> <output>

The libraries come from the link itself, so a new one cannot go unnoticed: a library
without a license file is an error.
"""
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from archives import NAME, write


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
    sdk = Path(re.search(r"^MINGW_SYSROOT:\w+=(.+)$", cache, re.M)[1])
    shutil.copytree(sdk / "share/licenses", dest, dirs_exist_ok=True)


def main():
    executable, build, output = map(Path, sys.argv[1:])
    platform = NAME.fullmatch(output.name)["platform"].split("-")[0]
    with tempfile.TemporaryDirectory() as directory:
        stage = Path(directory)
        shutil.copy(executable, stage / f"clang-dumper{executable.suffix}")
        (stage / "licenses").mkdir()
        {"linux": linux, "macos": macos, "windows": windows}[platform](build, stage / "licenses")
        write(stage, output)
    print(f"{output.name}: {output.stat().st_size:,} bytes, {executable.stat().st_size:,} unpacked")


if __name__ == "__main__":
    main()
