#!/usr/bin/env python3
"""Tracks which commits of a PR the review modes have already run against, so a
second run on the same commit is caught before it spends a review.

  review_history.py check <pr>
      Prints JSON: the head SHA, the PR body's Review history entries, the
      viewer's GitHub reviews (submitted or pending) and which of them sit on
      the head. Exits 3 when the head was already reviewed, 0 otherwise.

  review_history.py record <pr> --mode self-review --sha <sha> --note "<text>"
      Adds "- <sha> <mode>, <date>: <note>" under **Review history** in the
      body's Agent context block. Only on the viewer's own PR; skips an entry
      already there for that SHA and mode.

  review_history.py --self-test
"""

import argparse
import datetime
import json
import re
import subprocess
import sys

from ghpr import graphql, parse_pr

QUERY = """
query($owner: String!, $name: String!, $number: Int!) {
  viewer { login }
  repository(owner: $owner, name: $name) {
    pullRequest(number: $number) {
      body headRefOid
      author { login }
      reviews(last: 100) {
        nodes { state submittedAt url author { login } commit { oid } }
      }
    }
  }
}
"""

MODES = ("review", "re-review", "self-review")
HEADING = "**Review history**"
SHORT = 10
DETAILS = re.compile(r"<details>\s*<summary>\s*Agent context\s*</summary>(?P<body>.*?)</details>", re.S | re.I)
ENTRY = re.compile(r"^- `?(?P<sha>[0-9a-f]{7,40})`? (?P<mode>" + "|".join(MODES) + r")\b.*$", re.M)
EXIT_ALREADY_REVIEWED = 3


def entries(body):
    """Returns the Review history entries in a PR body as dicts of sha, mode and
    line. Entries outside the Agent context block don't count."""
    block = DETAILS.search(body or "")
    if not block:
        return []
    section = block.group("body")
    start = section.find(HEADING)
    if start < 0:
        return []

    # The section runs to the next bold heading, or to the end of the block.
    rest = section[start + len(HEADING):]
    end = re.search(r"^\*\*[^*]+\*\*\s*$", rest, re.M)
    rest = rest[:end.start()] if end else rest
    return [{"sha": m.group("sha"), "mode": m.group("mode"), "line": m.group(0)} for m in ENTRY.finditer(rest)]


def add_entry(body, line):
    """Returns body with line appended to the Review history section, creating
    the section, or the whole Agent context block, when it is missing."""
    body = (body or "").rstrip("\n") + "\n"
    block = DETAILS.search(body)

    # No block yet: append a minimal one, which keeps the block last in the body.
    if not block:
        return f"{body}\n<details>\n<summary>Agent context</summary>\n\n{HEADING}\n\n{line}\n\n</details>\n"

    inner = block.group("body")
    i, j = block.span("body")
    start = inner.find(HEADING)

    # No section yet: it goes last in the block, so later runs append at the bottom.
    if start < 0:
        return body[:i] + inner.rstrip() + f"\n\n{HEADING}\n\n{line}\n\n" + body[j:]

    # Insert after the section's last entry, before any heading that follows it.
    after = start + len(HEADING)
    nxt = re.search(r"^\*\*[^*]+\*\*\s*$", inner[after:], re.M)
    if not nxt:
        return body[:i] + inner.rstrip() + f"\n{line}\n\n" + body[j:]
    cut = after + nxt.start()
    return body[:i] + inner[:cut].rstrip() + f"\n{line}\n\n" + inner[cut:] + body[j:]


def fetch(pr, repo):
    """Returns the owner, name, number and GraphQL data for a PR."""
    owner, name, number = parse_pr(pr, repo)
    data = graphql(QUERY, owner=owner, name=name, number=number)
    return owner, name, number, data


def check(args):
    """Reports earlier runs against the PR's head commit, from the body's
    history and from the viewer's own GitHub reviews, which also cover other
    people's PRs whose body the viewer can't edit."""
    _, _, _, data = fetch(args.pr, args.repo)
    viewer = data["viewer"]["login"]
    pr = data["repository"]["pullRequest"]
    head = pr["headRefOid"]
    history = entries(pr["body"])
    reviews = [{
        "state": r["state"],
        "submitted_at": r["submittedAt"],
        "commit": (r["commit"] or {}).get("oid"),
        "url": r["url"],
    } for r in pr["reviews"]["nodes"] if (r["author"] or {}).get("login") == viewer]
    at_head = [e for e in history if head.startswith(e["sha"])] + [r for r in reviews if r["commit"] == head]
    print(json.dumps({
        "head_sha": head,
        "own_pr": (pr["author"] or {}).get("login") == viewer,
        "history": history,
        "viewer_reviews": reviews,
        "at_head": at_head,
    }, indent=1))
    return EXIT_ALREADY_REVIEWED if at_head else 0


def record(args):
    """Appends one entry to the body's Review history on the viewer's own PR."""
    owner, name, number, data = fetch(args.pr, args.repo)
    pr = data["repository"]["pullRequest"]

    # Another author's body is theirs; their PR's history lives in the viewer's GitHub reviews.
    if (pr["author"] or {}).get("login") != data["viewer"]["login"]:
        print("not the viewer's PR; leaving the body alone")
        return 0
    sha = args.sha[:SHORT]
    if any(e["sha"] == sha and e["mode"] == args.mode for e in entries(pr["body"])):
        print(f"{sha} {args.mode} is already recorded")
        return 0
    line = f"- {sha} {args.mode}, {datetime.date.today().isoformat()}: {args.note}"

    # The REST endpoint takes the body as JSON on stdin, so markdown fences survive intact.
    payload = json.dumps({"body": add_entry(pr["body"], line)})
    subprocess.run(["gh", "api", "-X", "PATCH", f"repos/{owner}/{name}/pulls/{number}", "--input", "-", "--silent"],
                   input=payload, text=True, check=True)
    print(line)
    return 0


BLOCK = "Why.\n\n<details>\n<summary>Agent context</summary>\n\n**Decisions**\n\n- X.\n\n</details>\n"


def self_test():
    """Checks entry parsing and insertion on the body shapes the modes meet."""
    a = "- 1234567890 review, 2026-12-01: 3 findings posted."
    b = "- abcdef1234 self-review, 2026-12-02: 2 findings posted, 2 fixed in 5555555."
    cases = []

    # No block, no section, an existing section, and a section followed by another heading.
    no_block = add_entry("Why.\n", a)
    cases.append(("no block gets a minimal one", [e["sha"] for e in entries(no_block)] == ["1234567890"]))
    one = add_entry(BLOCK, a)
    cases.append(("section added last in the block", one.index(HEADING) > one.index("**Decisions**")
                  and one.rstrip().endswith("</details>")))
    two = add_entry(one, b)
    cases.append(("second entry appended in order", [e["mode"] for e in entries(two)] == ["review", "self-review"]))
    mid = BLOCK.replace("</details>", f"{HEADING}\n\n{a}\n\n**Follow-ups**\n\n- None.\n\n</details>")
    mid2 = add_entry(mid, b)
    cases.append(("insert stops before the next heading", mid2.index(b) < mid2.index("**Follow-ups**")
                  and len(entries(mid2)) == 2))
    cases.append(("blank line kept before </details>", "\n\n</details>" in two))

    # A history-like line outside the block, or under another heading, doesn't count.
    outside = f"{HEADING}\n\n{a}\n\n" + BLOCK
    cases.append(("entries outside the block ignored", entries(outside) == []))
    cases.append(("entries under other headings ignored", entries(BLOCK.replace("- X.", a)) == []))

    failures = [name for name, ok in cases if not ok]
    for name in failures:
        print(f"FAIL: {name}")
    print(f"self-test: {len(cases) - len(failures)}/{len(cases)} passed")
    return 1 if failures else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--self-test", action="store_true")
    sub = ap.add_subparsers(dest="cmd")
    for cmd in ("check", "record"):
        p = sub.add_parser(cmd)
        p.add_argument("pr", help="PR URL, owner/name#N, or N with --repo")
        p.add_argument("--repo", help="owner/name when pr is a bare number")
        if cmd == "record":
            p.add_argument("--mode", required=True, choices=MODES)
            p.add_argument("--sha", required=True, help="the commit the run reviewed")
            p.add_argument("--note", required=True, help="findings posted, and fixed in which commit")
    args = ap.parse_args()
    if args.self_test:
        sys.exit(self_test())
    if args.cmd == "check":
        sys.exit(check(args))
    if args.cmd == "record":
        sys.exit(record(args))
    ap.print_help()
    sys.exit(2)


if __name__ == "__main__":
    main()
