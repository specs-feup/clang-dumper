#!/usr/bin/env python3
"""Stage target headers in search order, keeping the build SDK separate."""
import argparse
import json
import os
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

# Zig 0.16.0. When updating it, check that every header still has an open source license.
ZIG_REPOSITORY = "https://codeberg.org/ziglang/zig"
ZIG_COMMIT = "24fdd5b7a4c1c8b5deb5b56756b9dbc8e08c86a8"
ZIG_DARWIN_HEADERS = "lib/libc/include/any-darwin-any"
# Apple headers in that directory without an open source license
UNLICENSED_DARWIN_HEADERS = ["launch.h", "simd", "xpc"]


def output(*args):
    return subprocess.check_output(args, text=True).strip()


def include_flags(root):
    """Return Clang flags for an extracted package, in entrypoints.json order.

    Shared by package validation and test/run_tests.py.
    """
    root = root.resolve()
    entries = json.loads((root / "entrypoints.json").read_text(encoding="utf-8"))
    if not isinstance(entries, list):
        raise ValueError("entrypoints.json must contain an array")
    flags = []
    for entry in entries:
        match entry:
            case ["-isystem", str(path)] if (
                not Path(path).is_absolute()
                and (root / path).resolve().is_relative_to(root)
                and (root / path).is_dir()
            ):
                flags += ["-isystem", str(root / path)]
            case _:
                raise ValueError(f"Invalid include entrypoint: {entry!r}")
    return flags


def copy_files(paths, root, dest):
    for path in paths:
        if path.is_relative_to(root) and path.is_file():
            target = dest / path.relative_to(root)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)


def installed_dependencies(*roots):
    """Return installed native packages reachable through Depends and Pre-Depends, roots included."""
    # Ignoring the repository lists leaves only installed versions and providers to follow.
    # --installed is not equivalent: it skips virtual packages, losing their providers.
    tree = output("apt-cache", "-o", "Dir::State::lists=/nonexistent/", "depends",
                  "--recurse", "--important", *roots)
    # Packages start a line; their dependencies are indented. "<name>" is a virtual
    # package and "name:arch" a foreign one.
    return [line for line in tree.splitlines() if not line.startswith((" ", "<")) and ":" not in line]


def linux(stage, version):
    clang = f"clang++-{version}"
    # Use the same libstdc++ installation and search order as the driver.
    probe = subprocess.run([clang, "-E", "-x", "c++", "-", "-v"], input="",
                           text=True, capture_output=True, check=True)
    search = probe.stderr.split("#include <...> search starts here:")[1].split("End of search list.")[0]
    usr = Path("/usr/include")
    dirs = [Path(line.strip()).resolve() for line in search.strip().splitlines()]
    gcc = next(p.name for p in dirs if p.parent == usr / "c++")
    packages = installed_dependencies(f"libstdc++-{gcc}-dev", "opencl-clhpp-headers")
    files = output("dpkg-query", "-L", *packages).splitlines()
    copy_files(map(Path, files), usr, stage / "usr")
    resources = Path(output(clang, "-print-resource-dir")) / "include"
    shutil.copytree(resources, stage / "clang")
    # Debian copyright files refer to the full license texts in common-licenses.
    licenses = stage / "licenses"
    shutil.copytree("/usr/share/common-licenses", licenses / "common-licenses")
    for package in [*packages, f"libclang-common-{version}-dev"]:
        shutil.copyfile(Path("/usr/share/doc") / package / "copyright", licenses / package)
    return [("-isystem", "clang" if p == resources else str(Path("usr") / p.relative_to(usr)))
            for p in dirs if p == resources or p.is_relative_to(usr)]


def macos(stage):
    llvm = Path(os.environ["LLVM_PREFIX"])
    libomp = Path(os.environ["LIBOMP_PREFIX"])
    resources = Path(output(llvm / "bin/clang", "-print-resource-dir"))
    shutil.copytree(llvm / "include/c++/v1", stage / "libcxx")
    shutil.copytree(resources / "include", stage / "clang")
    shutil.copytree(libomp / "include", stage / "include")
    # Apple's SDK cannot be redistributed. Zig publishes the headers of its open source parts.
    with tempfile.TemporaryDirectory() as directory:
        zig = Path(directory)
        git = ["git", "-C", zig]
        subprocess.run(["git", "init", "-q", zig], check=True)
        subprocess.run([*git, "sparse-checkout", "set", ZIG_DARWIN_HEADERS], check=True)
        subprocess.run([*git, "fetch", "-q", "--depth=1", "--filter=blob:none", ZIG_REPOSITORY, ZIG_COMMIT],
                       check=True)
        subprocess.run([*git, "-c", "advice.detachedHead=false", "checkout", "-q", "FETCH_HEAD"], check=True)
        shutil.copytree(zig / ZIG_DARWIN_HEADERS, stage / "sdk")
        licenses = stage / "licenses"
        licenses.mkdir()
        shutil.copyfile(zig / "LICENSE", licenses / "zig")
    for name in UNLICENSED_DARWIN_HEADERS:
        path = stage / "sdk" / name
        shutil.rmtree(path) if path.is_dir() else path.unlink()
    shutil.copyfile(Path(__file__).parent.parent / "licenses/APSL-2.0.txt", licenses / "APSL-2.0.txt")
    shutil.copyfile(llvm / "LICENSE.TXT", licenses / "llvm")
    shutil.copyfile(libomp / "LICENSE.TXT", licenses / "libomp")
    return [("-isystem", path) for path in ("libcxx", "clang", "sdk", "include")]


def windows(stage, arch, version):
    repo = "clangarm64" if arch == "arm64" else "clang64"
    sdk = Path(f".deps/msys2-{repo}-{version}") / repo
    headers = sdk / "include"
    files = [sdk.parent / name for name in (sdk.parent / "runtime-headers.txt").read_text().splitlines()]
    copy_files(files, headers, stage / "mingw")
    licenses = sdk / "share/licenses"
    copy_files(files, licenses, stage / "licenses")
    shutil.copytree(licenses / "clang", stage / "licenses/clang")
    shutil.copytree(sdk / "lib/clang" / version / "include", stage / "clang")
    return [("-isystem", path) for path in ("mingw/c++/v1", "clang", "mingw")]


def main():
    parser = argparse.ArgumentParser()
    targets = {"linux": ("x64", "arm64"), "macos": ("arm64",), "windows": ("arm64", "x86_64")}
    parser.add_argument("platform", choices=targets)
    parser.add_argument("arch")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.arch not in targets[args.platform]:
        parser.error(f"Unsupported target: {args.platform}/{args.arch}")
    with tempfile.TemporaryDirectory() as directory:
        package(args, Path(directory))


def package(args, stage):
    version = os.environ["LLVM_VERSION"]
    compiler = [f"clang++-{version}"]
    if args.platform == "linux":
        entries = linux(stage, version)
        compiler.append("-fopenmp")
        native = ["sys/socket.h", "crypt.h", "CL/opencl.hpp"]
    elif args.platform == "macos":
        entries = macos(stage)
        compiler = [Path(os.environ["LLVM_PREFIX"]) / "bin/clang++"]
        native = ["sys/socket.h", "mach/mach.h"]
    else:
        entries = windows(stage, args.arch, version)
        cpu = "aarch64" if args.arch == "arm64" else "x86_64"
        compiler.append(f"--target={cpu}-w64-windows-gnu")
        native = ["windows.h"]

    (stage / "entrypoints.json").write_text(json.dumps(entries) + "\n", encoding="utf-8")
    flags = include_flags(stage)
    # Exercise native APIs that the portable parser fixtures do not cover.
    source = "".join(f"#include <{header}>\n" for header in ["thread", "omp.h", *native])
    subprocess.run([*compiler, "-nostdinc", *flags, "-std=c++17", "-fsyntax-only", "-x", "c++", "-"],
                   input=source, text=True, check=True)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(args.output, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(stage.rglob("*")):
            if path.is_file():
                archive.write(path, path.relative_to(stage))
        unpacked = sum(info.file_size for info in archive.infolist())
    print(f"{args.output.name}: {args.output.stat().st_size:,} bytes compressed, {unpacked:,} unpacked")


if __name__ == "__main__":
    main()
