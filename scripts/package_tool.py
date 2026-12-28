#!/usr/bin/env python3
"""Pack an executable with the license files of the libraries linked into it.

Usage: package_tool.py <linux|macos|windows|wasm> <executable> <output>

The libraries come from the link itself, so a new one cannot go unnoticed: a library
without a license file is an error.
"""
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from package_includes import pack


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


def wasm(build, dest):
    # The executable is the JavaScript loader, which reads the binary next to it.
    shutil.copy(build / "clang-dumper.wasm", dest.parent)
    # Every library comes from LLVM or Emscripten, which keep license files next to the sources.
    cache = (build / "CMakeCache.txt").read_text()
    llvm = Path(re.search(r"^LLVM_DIR:\w+=(.+)/build/lib/cmake/llvm$", cache, re.M)[1]) / "src/llvm"
    emscripten = Path(re.search(r"^CMAKE_TOOLCHAIN_FILE:\w+=(.+)/cmake/Modules/", cache, re.M)[1])
    paths = [llvm / "LICENSE.TXT", emscripten / "LICENSE"]
    for sources in (llvm / "lib", emscripten / "system/lib"):
        paths += [*sources.rglob("LICENSE*"), *sources.rglob("COPYRIGHT*")]
    for path in paths:
        (dest / path.parent.name).mkdir(exist_ok=True)
        shutil.copyfile(path, dest / path.parent.name / path.name)


def main():
    platform, executable, output = sys.argv[1], *map(Path, sys.argv[2:])
    with tempfile.TemporaryDirectory() as directory:
        stage = Path(directory)
        shutil.copy(executable, stage / f"clang-dumper{executable.suffix}")
        (stage / "licenses").mkdir()
        {"linux": linux, "macos": macos, "windows": windows, "wasm": wasm}[platform](executable.parent, stage / "licenses")
        pack(stage, output)


if __name__ == "__main__":
    main()
