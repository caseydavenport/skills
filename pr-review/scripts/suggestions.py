#!/usr/bin/env python3
"""Turns a fix commit on top of a PR's head into GitHub suggestion comments.

standards-reviewer runs in fix mode on a scratch worktree of the PR, and its
commit is the exact text each standards finding wants. Each zero-context hunk
becomes one suggestion over the head lines it replaces. A hunk outside the PR
diff can't carry a suggestion, so it's marked in_diff false for a plain comment.
"""

import argparse
import json
import re
import subprocess

from ghpr import in_range


def git(repo, *args):
    return subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, check=True).stdout


def hunks(repo, base, fix):
    """Lists each zero-context hunk of the base..fix diff as its path, the span
    of base lines it replaces (old_start, old_count), and the lines it adds."""
    path, out = None, []
    for line in git(repo, "diff", "-U0", "--no-color", base, fix).splitlines():
        if line.startswith("+++ "):
            path = None if line == "+++ /dev/null" else line[6:]
        elif line.startswith("@@") and path:
            m = re.match(r"@@ -(\d+)(?:,(\d+))? \+\d+(?:,\d+)? @@", line)
            out.append({"path": path, "old_start": int(m.group(1)), "old_count": int(m.group(2) or "1"), "new": []})
        elif out and line.startswith("+"):
            out[-1]["new"].append(line[1:])
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", required=True, help="scratch worktree holding the fix commit")
    ap.add_argument("--base", required=True, help="PR head SHA the fix sits on")
    ap.add_argument("--fix", default="HEAD", help="fix commit (default HEAD)")
    ap.add_argument("--state", required=True, help="pr_state.py output, for commentable ranges")
    args = ap.parse_args()

    with open(args.state) as f:
        ranges = json.load(f)["commentable"]

    files, out = {}, []
    for h in hunks(args.repo, args.base, args.fix):
        if h["path"] not in files:
            files[h["path"]] = git(args.repo, "show", f"{args.base}:{h['path']}").split("\n")
        head_lines = files[h["path"]]
        start, count = h["old_start"], h["old_count"]

        # A suggestion must replace at least one line, so a pure insertion
        # replaces its neighboring head line with that line plus the new ones.
        if count:
            end = start + count - 1
            replacement = h["new"]
        elif start == 0:
            start = end = 1
            replacement = h["new"] + [head_lines[0]]
        else:
            end = start
            replacement = [head_lines[start - 1]] + h["new"]
        out.append({
            "path": h["path"],
            "start_line": start,
            "line": end,
            "original": head_lines[start - 1:end],
            "suggestion": "```suggestion\n" + "".join(l + "\n" for l in replacement) + "```",
            "in_diff": in_range(ranges, h["path"], start, end),
        })
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
