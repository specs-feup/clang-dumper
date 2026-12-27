#!/usr/bin/env python3
"""Write license changes and include package sizes to a pull request's description.

Usage: pr_report.py <packages-dir> <licenses-dir>

Compares against the latest release, so a change shows in every pull request until it
ships. Replaces the section written by the previous run and leaves the rest untouched.
Needs GH_TOKEN, GH_REPO, PR_NUMBER and HEAD_SHA.
"""
import difflib
import io
import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path

START, END = "<!-- ci-report:start -->", "<!-- ci-report:end -->"
LICENSES_ASSET = "clang-dumper-licenses.zip"
# GitHub rejects descriptions over 65536 characters.
BODY_LIMIT = 65000


def format_size(size, sign=""):
    for unit in ("B", "kB", "MB", "GB"):
        digits = 0 if unit == "B" else 2
        if abs(round(size, digits)) < 1000 or unit == "GB":
            return f"{size:{sign}.{digits}f} {unit}"
        size /= 1000


def size_table(previous, current, tag):
    rows = [f"| Include package | {tag} | This PR | Change |", "|---|---:|---:|---:|"]
    for name in sorted(previous | current):
        old, new = previous.get(name), current.get(name)
        if old is None:
            change = "new"
        elif new is None:
            change = "**no longer built**"
        else:
            change = f"{format_size(new - old, '+')} ({(new - old) / old:+.1%})"
        cells = ["-" if size is None else format_size(size) for size in (old, new)]
        rows.append(f"| {name} | {cells[0]} | {cells[1]} | {change} |")
    return "\n".join(rows)


def license_changes(previous, current):
    """Return a summary list and the full diff between two {path: text} maps."""
    summary, diff = [], []
    for name in sorted(previous.keys() | current.keys()):
        old, new = previous.get(name), current.get(name)
        if old == new:
            continue
        kind = "added" if old is None else "removed" if new is None else "changed"
        summary.append(f"- {kind}: `{name}`")
        if kind == "changed":
            diff += difflib.unified_diff(old.splitlines(), new.splitlines(), f"release/{name}", f"pr/{name}",
                                         lineterm="", n=1)
    return summary, diff


def license_section(previous, current, tag):
    if previous is None:
        summary = [f"- `{name}`" for name in sorted(current)]
        return (f"**No baseline: {tag} has no `{LICENSES_ASSET}`, so changes cannot be detected.** "
                f"These {len(summary)} license files would ship:", summary, [])
    summary, diff = license_changes(previous, current)
    if not summary:
        return f"No license changes since {tag}.", [], []
    return f"> [!WARNING]\n> **{len(summary)} license files changed since {tag}.**", summary, diff


def details(title, lines, limit, fence=False):
    """Return a collapsed block of at most limit characters that says when it is cut short."""
    if not lines:
        return ""
    kept, used = [], 0
    for line in lines:
        used += len(line) + 1
        if used > limit:
            break
        kept.append(line)
    text = "\n".join(kept)
    if fence:
        text = f"~~~~~~~~diff\n{text}\n~~~~~~~~"
    if len(kept) < len(lines):
        title += f", first {len(kept)} of {len(lines)} lines"
        text += "\n\n**Cut short.** The workflow's `licenses-*` artifacts have the complete files."
    return f"<details><summary>{title}</summary>\n\n{text}\n\n</details>"


def replace_section(body, section):
    start, end = body.find(START), body.find(END)
    if start != -1 and end > start:
        return body[:start] + section + body[end + len(END):]
    return f"{body.rstrip()}\n\n{section}".lstrip()


def gh(*args, **kwargs):
    return subprocess.run(["gh", *args], stdout=subprocess.PIPE, check=True, **kwargs).stdout


def main():
    packages, licenses = map(Path, sys.argv[1:])
    release = json.loads(gh("release", "view", "--json", "tagName,assets"))
    tag, assets = release["tagName"], {asset["name"]: asset["size"] for asset in release["assets"]}
    previous = None
    if LICENSES_ASSET in assets:
        with zipfile.ZipFile(io.BytesIO(gh("release", "download", tag, "-p", LICENSES_ASSET, "-O", "-"))) as archive:
            previous = {name: archive.read(name).decode(errors="replace")
                        for name in archive.namelist() if not name.endswith("/")}
    current = {path.relative_to(licenses).as_posix(): path.read_text(encoding="utf-8", errors="replace")
               for path in licenses.rglob("*") if path.is_file()}
    sizes = size_table({name: size for name, size in assets.items() if name.endswith("-includes.zip")},
                       {path.name: path.stat().st_size for path in packages.glob("*-includes.zip")}, tag)
    headline, summary, diff = license_section(previous, current, tag)

    endpoint = f"repos/{os.environ['GH_REPO']}/pulls/{os.environ['PR_NUMBER']}"
    body = json.loads(gh("api", endpoint))["body"] or ""

    def render(limit):
        parts = [START, f"## CI report for {os.environ['HEAD_SHA'][:7]}", "### Licenses", headline,
                 details("License files", summary, limit // 3), details("License diff", diff, limit * 2 // 3, True),
                 "### Include package sizes", sizes, END]
        return replace_section(body, "\n\n".join(filter(None, parts)))

    updated = render(max(0, BODY_LIMIT - len(render(0))))
    print(updated)
    gh("api", "-X", "PATCH", endpoint, "--input", "-", "--silent", input=json.dumps({"body": updated}).encode())


if __name__ == "__main__":
    main()
