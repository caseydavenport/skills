"""Shared GitHub helpers for the pr-review scripts: PR ref parsing, GraphQL calls,
and the commentable line ranges of a PR diff."""

import json
import re
import subprocess
import sys


def parse_pr(ref, repo=None):
    """Splits a PR URL, owner/name#N, or a bare number plus repo into
    (owner, name, number). Exits with a usage message when ref matches none."""
    m = re.match(r"https://github\.com/([^/]+)/([^/]+)/pull/(\d+)", ref)
    if m:
        return m.group(1), m.group(2), int(m.group(3))
    m = re.match(r"([^/\s]+)/([^#\s]+)#(\d+)$", ref)
    if m:
        return m.group(1), m.group(2), int(m.group(3))
    if ref.isdigit() and repo:
        owner, name = repo.split("/", 1)
        return owner, name, int(ref)
    sys.exit(f"can't parse PR ref {ref!r}; pass a URL, owner/name#N, or N with --repo")


def graphql(query, **variables):
    """Runs a query through gh and returns its data object. Int variables go as
    typed -F fields and None ones are left out. Raises RuntimeError on any gh or
    GraphQL error."""
    args = ["gh", "api", "graphql", "-f", f"query={query}"]
    for k, v in variables.items():
        if v is None:
            continue
        args += ["-F" if isinstance(v, int) else "-f", f"{k}={v}"]
    out = subprocess.run(args, capture_output=True, text=True)
    data = json.loads(out.stdout or "{}")
    if out.returncode != 0 or data.get("errors"):
        raise RuntimeError(json.dumps(data.get("errors") or out.stderr))
    return data["data"]


def graphql_input(mutation, payload):
    """Runs a mutation whose single $input variable is a JSON object, which -f
    fields can't express, and returns its data object. Raises RuntimeError on any
    gh or GraphQL error."""
    body = json.dumps({"query": mutation, "variables": {"input": payload}})
    out = subprocess.run(["gh", "api", "graphql", "--input", "-"], input=body,
                         capture_output=True, text=True)
    data = json.loads(out.stdout or "{}")
    if out.returncode != 0 or data.get("errors"):
        raise RuntimeError(json.dumps(data.get("errors") or out.stderr))
    return data["data"]


def commentable_ranges(owner, name, number):
    """Maps each file to the RIGHT-side line ranges a review comment may target:
    the new-file span of every hunk in the PR diff. Reads per-file patches,
    since GitHub refuses a whole-PR diff past 20,000 lines."""
    out = subprocess.run(["gh", "api", "--paginate", f"repos/{owner}/{name}/pulls/{number}/files",
                          "--jq", ".[] | {filename, patch}"],
                         capture_output=True, text=True, check=True).stdout
    ranges = {}
    for line in out.splitlines():
        f = json.loads(line)
        for m in re.finditer(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@", f.get("patch") or "", re.M):
            start, count = int(m.group(1)), int(m.group(2) or "1")
            if count:
                ranges.setdefault(f["filename"], []).append([start, start + count - 1])
    return ranges


def in_range(ranges, path, start, end):
    """Reports whether lines start to end of path sit inside one hunk, since
    GitHub rejects a multi-line comment that spans two."""
    return any(lo <= start and end <= hi for lo, hi in ranges.get(path, []))
