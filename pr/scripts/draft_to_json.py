#!/usr/bin/env python3
"""Converts a review draft into post_review.py input and lints each block on its own.

Draft format, one block per header line:
  === BODY                     review summary, appended to the pending review body
  === path/to/file.go:42       comment on one line
  === path/to/file.go:40-42    comment spanning lines 40-42
  === REPLY PRRT_xxx           reply to an existing thread
  === EDIT PRRC_xxx            replacement text for a pending comment

A comment header may end in a review-pass tag, `=== path/to/file.go:42 [standards]`,
which becomes the comment's "source" so the review edit log can say which pass
wrote each comment the user changed.

Linting the whole draft at once trips the per-artifact budget, since a review
holds many short comments, so each block is linted on its own: comments and
replies as `--type review`, the BODY block as `--type pr`.
"""

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile

# The voice linter ships in the same plugin, two levels up from this script's folder.
PLUGIN = os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
LINT = os.path.join(PLUGIN, "casey-voice", "scripts", "casey_lint.py")
HEADER = re.compile(r"^=== (.+)$")


def parse(text):
    """Splits a draft into (header, body) pairs with each body trimmed. Text
    before the first header is dropped."""
    blocks, head, buf = [], None, []
    for line in text.splitlines():
        m = HEADER.match(line)
        if m:
            if head:
                blocks.append((head, "\n".join(buf).strip()))
            head, buf = m.group(1).strip(), []
        elif head:
            buf.append(line)
    if head:
        blocks.append((head, "\n".join(buf).strip()))
    return blocks


def lint(head, body):
    """Lints one block and returns its findings under a "--- head" line, or ""
    when clean. A comment or reply is linted as a review comment (no severity
    label, short paragraphs, few file:line references); the BODY block as a PR
    artifact. Rule 7.3 bans identifiers in PR descriptions, but an inline
    comment has to name the code it's on, so 7.3 hits are dropped outside BODY."""
    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False) as f:
        f.write(body)
    try:
        kind = "pr" if head == "BODY" else "review"
        out = subprocess.run([sys.executable, LINT, "--type", kind, f.name], capture_output=True, text=True)
    finally:
        os.unlink(f.name)
    if out.returncode == 0:
        return ""
    kept, skip_hint = [], False
    for line in out.stdout.splitlines():
        m = re.match(r"\s+\d+\s+(\S+)\s", line)
        if m:
            skip_hint = m.group(1) == "7.3" and head != "BODY"
            if not skip_hint:
                kept.append(line)
        elif line.strip().startswith("->"):
            if not skip_hint:
                kept.append(line)
    return f"--- {head}\n" + "\n".join(kept) + "\n" if kept else ""


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("draft")
    ap.add_argument("out")
    ap.add_argument("--no-lint", action="store_true")
    args = ap.parse_args()

    with open(args.draft) as f:
        blocks = parse(f.read())

    req = {"body": "", "comments": [], "replies": [], "edits": []}
    problems = []
    for head, body in blocks:
        if head == "BODY":
            req["body"] = body
        elif head.startswith("REPLY "):
            req["replies"].append({"thread_id": head.split()[1], "body": body})
        elif head.startswith("EDIT "):
            req["edits"].append({"comment_id": head.split()[1], "body": body})
        else:
            m = re.match(r"(.+?):(\d+)(?:-(\d+))?(?:\s+\[([\w-]+)\])?$", head)
            if not m:
                sys.exit(f"bad block header: === {head}")
            path, first, last = m.group(1), int(m.group(2)), m.group(3)
            c = {"path": path, "line": int(last) if last else first, "body": body}
            if last:
                c["start_line"] = first
            if m.group(4):
                c["source"] = m.group(4)
            req["comments"].append(c)
        if not args.no_lint and body:
            problems.append(lint(head, body))

    with open(args.out, "w") as f:
        json.dump(req, f, indent=1)
    report = "".join(p for p in problems if p)
    print(report or "lint clean")
    sys.exit(1 if report else 0)


if __name__ == "__main__":
    main()
