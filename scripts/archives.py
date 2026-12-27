"""Writes and reads the .tar.xz archives of a release."""
import re
import sys
import tarfile
import zipfile

# Matches the names of earlier releases too, which had bare executables and .zip headers.
NAME = re.compile(r"clang-dumper-(?P<platform>(?:linux|macos|windows)-[^-.]+?)"
                  r"(?P<includes>-includes\.(?:zip|tar\.xz))?(?:\.exe|\.tar\.xz)?")


def write(stage, output):
    """Pack a directory. The same contents always give the same archive."""
    def normalize(member):
        member.mtime = member.uid = member.gid = 0
        member.uname = member.gname = ""
        member.mode = 0o755 if member.isdir() or member.mode & 0o100 else 0o644
        return member

    output.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(output, "w:xz") as archive:
        for path in sorted(stage.iterdir()):
            archive.add(path, path.name, filter=normalize)


def disk_size(path):
    """Return the space that a release file takes once unpacked, in the usual 4 KiB blocks."""
    if path.name.endswith(".tar.xz"):
        with tarfile.open(path) as archive:
            sizes = [member.size for member in archive if member.isfile()]
    elif path.suffix == ".zip":
        with zipfile.ZipFile(path) as archive:
            sizes = [member.file_size for member in archive.infolist()]
    else:
        sizes = [path.stat().st_size]
    return sum(-(-size // 4096) * 4096 for size in sizes)


def read_licenses(directory):
    """Return the license files in the archives of a directory as {<platform>/<part>/<file>: text}."""
    files = {}
    for path in sorted(directory.glob("*.tar.xz")):
        name = NAME.fullmatch(path.name)
        if not name:
            continue
        prefix = f"{name['platform']}/{'includes' if name['includes'] else 'tool'}"
        with tarfile.open(path) as archive:
            found = {f"{prefix}/{member.name.removeprefix('licenses/')}":
                     archive.extractfile(member).read().decode(errors="replace")
                     for member in archive if member.isfile() and member.name.startswith("licenses/")}
        if not found:
            sys.exit(f"{path.name} has no license files")
        files |= found
    return files
