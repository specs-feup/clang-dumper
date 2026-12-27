#!/usr/bin/env python3
"""Keep one comment on a pull request with its license changes and include package sizes.

Usage: pr_report.py <packages-dir> <licenses-dir>

Compares against the latest release, so a change shows in every pull request until it
ships. Needs GH_TOKEN, GH_REPO, PR_NUMBER, HEAD_SHA and RUN_ID.
"""
import difflib
import io
import json
import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path

from licenses import LICENSES, NO_LICENSE, detect

MARKER = "<!-- ci-report run="
LICENSES_ASSET = "clang-dumper-licenses.zip"
PARTS = {"tool": "executables", "includes": "header packages"}
DARWIN = "Darwin header "
# GitHub rejects comments over 65536 characters.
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


def components(files):
    """Turn a {path: text} map into {(part, component, platform): licenses, most restrictive first}.

    Paths are <platform>/<part>/<component>, optionally with a file below the component.
    """
    texts, found = {}, {}
    for path, text in files.items():
        platform, part, component, *_ = path.split("/")
        if component == "darwin-headers.txt":
            for line in text.splitlines():
                names, action, header = line.split(": ")
                if action == "packaged":
                    found[part, DARWIN + header, platform] = names.split(", ")
        # Texts that the other files refer to, whether or not we ship anything under them
        elif component != "common-licenses":
            texts[part, component, platform] = texts.get((part, component, platform), "") + text
    return found | {key: detect(text) for key, text in texts.items()}


def describe(names):
    """Return a short list of components, counting the Darwin headers instead of naming them."""
    headers = sum(name.startswith(DARWIN) for name in names)
    others = [f"`{name}`" for name in sorted(names) if not name.startswith(DARWIN)]
    return ", ".join(others + [f"{headers} Darwin header{'s' * (headers > 1)}"] * bool(headers)) or "-"


def license_table(files):
    """List each component once, under the most restrictive license that it mentions."""
    rows, sources = {}, {}
    for path, text in sorted(files.items()):
        sources.setdefault(tuple(path.split("/")[1:3]), text)
    for (part, component, _), names in components(files).items():
        rows.setdefault((min(names, key=list(LICENSES).index), part), set()).add(component)
    lines = ["| Most restrictive license | In the executables | In the header packages |", "|---|---|---|"]
    for name, (_, risk) in LICENSES.items():
        cells = []
        for part in PARTS:
            # Packages built from the same source share one license file, so name only the first.
            shared = {}
            for component in sorted(rows.get((name, part), ())):
                shared.setdefault(sources.get((part, component), DARWIN), []).append(component)
            named = [describe(group) if group[0].startswith(DARWIN) or len(group) < 3
                     else f"`{group[0]}` and {len(group) - 1} more with the same file" for group in shared.values()]
            cells.append(", ".join(named) or "-")
        if cells != ["-", "-"]:
            lines.append(f"| {'⚠️ ' if risk else ''}{name} | {cells[0]} | {cells[1]} |")
    return "\n".join(lines)


def license_warnings(previous, current):
    """Describe licenses that are new, and new components under a license that needs attention."""
    old, new = components(previous), components(current)
    warnings = []
    for name, (_, risk) in LICENSES.items():
        for part, title in PARTS.items():
            before = {key[1] for key, names in old.items() if key[0] == part and name in names}
            added = {key[1:]: names for key, names in new.items()
                     if key[0] == part and name in names and key[1] not in before}
            if not added or (before and not risk):
                continue
            platforms = ", ".join(sorted({platform for _, platform in added}))
            what = "more code" if before else "**new license**"
            named = sorted({component for component, _ in added})
            listed = ", ".join(f"`{item}`" for item in named[:20]) if name == NO_LICENSE else describe(named)
            if name == NO_LICENSE and len(named) > 20:
                listed += f" and {len(named) - 20} more"
            warnings.append(f"- **{name}** in the {title}, {what}: {listed} ({platforms}). {risk or ''}".rstrip())
    return warnings


def file_changes(previous, current):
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


def alert(kind, lines):
    return "\n".join(f"> {line}" for line in [f"[!{kind}]", *lines])


def license_section(previous, current, tag):
    """Return the headline, the changed files and their diff."""
    if previous is None:
        return alert("WARNING", [f"**New licenses cannot be detected:** {tag} has no `{LICENSES_ASSET}` "
                                 "to compare with."]), [], []
    summary, diff = file_changes(previous, current)
    warnings = license_warnings(previous, current)
    if warnings:
        headline = f"**Check these licenses before merging.** New since {tag}:"
        return alert("CAUTION", [headline, "", *warnings]), summary, diff
    if summary:
        return f"No new licenses since {tag}, but {len(summary)} license files changed.", summary, diff
    return f"No license changes since {tag}.", [], []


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


def gh(*args, **kwargs):
    return subprocess.run(["gh", *args], stdout=subprocess.PIPE, check=True, **kwargs).stdout


def publish(body):
    """Create or update the only report comment, unless a newer run already covers the pull request."""
    repository, number = f"repos/{os.environ['GH_REPO']}", os.environ["PR_NUMBER"]
    pages = json.loads(gh("api", f"{repository}/issues/{number}/comments", "--paginate", "--slurp"))
    comment = next((comment for page in pages for comment in page
                    if comment["user"]["login"] == "github-actions[bot]" and comment["body"].startswith(MARKER)), None)
    # Runs can finish out of order. A push moves the head before its run starts, so check it last.
    if comment and int(re.match(rf"{MARKER}(\d+)", comment["body"])[1]) > int(os.environ["RUN_ID"]):
        print("::notice::A newer run already reported on this pull request.")
        return
    if json.loads(gh("api", f"{repository}/pulls/{number}"))["head"]["sha"] != os.environ["HEAD_SHA"]:
        print("::notice::The pull request has newer commits, whose run will report instead.")
        return
    method, endpoint = (("PATCH", f"{repository}/issues/comments/{comment['id']}") if comment
                        else ("POST", f"{repository}/issues/{number}/comments"))
    gh("api", "-X", method, endpoint, "--input", "-", "--silent", input=json.dumps({"body": body}).encode())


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

    def render(limit):
        return "\n\n".join(filter(None, [
            f"{MARKER}{os.environ['RUN_ID']} -->", f"## CI report for {os.environ['HEAD_SHA'][:7]}",
            "### Licenses", headline, license_table(current),
            "⚠️ needs attention: conditions beyond keeping the notices, or no known license. Licenses are recognized "
            "by their text, and the warnings also cover the less restrictive ones that a component mentions.",
            details("Changed license files", summary, limit // 3), details("Diff", diff, limit * 2 // 3, True),
            "### Include package sizes", sizes]))

    body = render(max(0, BODY_LIMIT - len(render(0))))
    print(body)
    publish(body)


if __name__ == "__main__":
    main()
