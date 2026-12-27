#!/usr/bin/env python3
"""Keep one comment on a pull request that says whether its licenses or sizes need action.

Usage: pr_report.py <archives-dir>

Fails if a license needs a decision. Compares against the latest release, so a change shows
in every pull request until it ships. Needs GH_TOKEN, GH_REPO, PR_NUMBER, HEAD_SHA and RUN_ID.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from archives import NAME, disk_size, read_licenses
from licenses import DARWIN, LICENSES, NO_LICENSE, PARTS, components, undecided

MARKER = "<!-- ci-report run="
# Sizes that grow more than this need an explanation.
GROWTH_LIMIT = 0.10


def format_size(size):
    for unit in ("B", "kB", "MB", "GB"):
        digits = 0 if unit == "B" else 1
        if round(size, digits) < 1000 or unit == "GB":
            return f"{size:.{digits}f} {unit}"
        size /= 1000


def listed(names, limit=10):
    names = [f"`{name.removeprefix(DARWIN)}`" for name in sorted(names)]
    return ", ".join(names[:limit]) + (f" and {len(names) - limit} more" if len(names) > limit else "")


def license_actions(problems):
    """Describe what to do about each license that nobody has decided on."""
    actions = []
    for (part, name), names in problems.items():
        platforms = ", ".join(sorted(set().union(*names.values())))
        what = f"has {'no license that we recognize' if name == NO_LICENSE else f'the {name} license'}"
        fix = ("Find its license. If there is none, stop shipping it" if name == NO_LICENSE
               else "Remove it, or check for an exception or another license to choose")
        actions.append(f"- **{listed(names)} in the {PARTS[part]} {what}** ({platforms}). {LICENSES[name][1]}\n"
                       f"  **To do:** {fix}. If we can ship it, record why in `licenses/accepted.toml`.")
    return actions


def license_changes(old, new):
    """Describe the differences between two results of components() that a reader may care about."""
    changes = []
    for part, title in PARTS.items():
        before = {component: set(names) for (where, component), names in old.items() if where == part}
        after = {component: set(names) for (where, component), names in new.items() if where == part}
        for name in sorted(set().union(*after.values()) - set().union(*before.values())):
            changes.append(f"- First use of the **{name}** license in the {title}: "
                           f"{listed(component for component in after if name in after[component])}.")
        if added := after.keys() - before.keys():
            changes.append(f"- Added to the {title}: {listed(added)}.")
        if removed := before.keys() - after.keys():
            changes.append(f"- Removed from the {title}: {listed(removed)}.")
        for component in sorted(before.keys() & after.keys()):
            if before[component] != after[component]:
                changes.append(f"- {listed([component])} in the {title} went from {', '.join(sorted(before[component]))} "
                               f"to {', '.join(sorted(after[component]))}.")
    return changes


def measure(directory):
    """Return {platform: {is a header package: {"Download": size, "On disk": size}}} for release files."""
    result = {}
    for path in directory.iterdir():
        if name := NAME.fullmatch(path.name):
            result.setdefault(name["platform"], {})[bool(name["includes"])] = {
                "Download": path.stat().st_size, "On disk": disk_size(path)}
    return result


def size_report(old, new, tag):
    """Return what to do about the sizes, and a table of them."""
    actions = []
    rows = [f"| Platform | Size | Executable | Headers | Total | Since {tag} |", "|---|---|---:|---:|---:|---:|"]
    for platform in sorted(old.keys() | new.keys()):
        if platform not in new:
            rows.append(f"| {platform} | | | | | no longer built |")
            continue
        for index, size in enumerate(("Download", "On disk")):
            before = sum(package[size] for package in old.get(platform, {}).values())
            after = sum(package[size] for package in new[platform].values())
            change = f"{(after - before) / before:+.0%}" if before else "new"
            if before and after > before * (1 + GROWTH_LIMIT):
                actions.append(f"- **{platform} grew from {format_size(before)} to {format_size(after)}** "
                               f"({size.lower()}).\n  **To do:** check that this is intended.")
            cells = [format_size(new[platform][kind][size]) if kind in new[platform] else "-" for kind in (False, True)]
            rows.append(f"| {platform if index == 0 else ''} | {size} | {cells[0]} | {cells[1]} "
                        f"| {format_size(after)} | {change} |")
    return actions, "\n".join(rows)


def render(problems, changes, sizes, tag):
    """Return the comment. changes is None if the release has no licenses to compare with."""
    size_actions, table = sizes
    actions = [*license_actions(problems), *size_actions]
    parts = [f"{MARKER}{os.environ['RUN_ID']} -->"]
    if actions:
        parts += ["## 🔴 Action needed", "\n".join(actions)]
        if problems:
            parts.append("The PR report check fails until the licenses are decided.")
    else:
        parts.append("## ✅ No action needed")
    if not problems:
        parts.append("**Licenses:** we can ship everything in the executables and header packages.")
    if changes is None:
        parts.append(f"{tag} did not include its licenses, so this cannot say what changed since then. "
                     "The check above covers everything we ship, not only changes.")
    elif changes:
        parts += [f"**License changes since {tag}:**", "\n".join(changes)]
    else:
        parts.append(f"No licenses changed since {tag}.")
    parts += ["**Sizes:**", table, f"<sub>For {os.environ['HEAD_SHA'][:7]}</sub>"]
    return "\n\n".join(parts)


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
    archives = Path(sys.argv[1])
    tag = json.loads(gh("release", "view", "--json", "tagName"))["tagName"]
    current = components(read_licenses(archives))
    changes = None
    with tempfile.TemporaryDirectory() as directory:
        gh("release", "download", tag, "-D", directory)
        if previous := read_licenses(Path(directory)):
            changes = license_changes(components(previous), current)
        sizes = size_report(measure(Path(directory)), measure(archives), tag)
    problems = undecided(current)
    body = render(problems, changes, sizes, tag)
    print(body)
    publish(body)
    sys.exit(bool(problems))


if __name__ == "__main__":
    main()
