#!/usr/bin/env python3
"""PostToolUse hook: enforce the comment length and layout rules on code Claude just wrote.

Reads the hook payload on stdin, lints the edited file with casey_lint.py
--type comment, and reports only findings on lines the working tree has
changed since HEAD. Exit 2 feeds the findings back to Claude to fix.
"""

import json
import os
import re
import subprocess
import sys

LINTER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "casey_lint.py")

# Languages where the linter's line-comment rules apply cleanly.
EXTENSIONS = (".go", ".py", ".sh")


def changed_lines(path):
    """Line numbers added to path vs HEAD, or None if the whole file counts."""
    repo = os.path.dirname(os.path.abspath(path))
    try:
        diff = subprocess.run(
            ["git", "diff", "-U0", "HEAD", "--", os.path.abspath(path)],
            cwd=repo, capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    if diff.returncode != 0:
        return None
    if not diff.stdout.strip():
        # Untracked, or no diff: fall back to linting everything.
        return None
    lines = set()
    for hunk in re.finditer(r"^@@ -\S+ \+(\d+)(?:,(\d+))? @@", diff.stdout, re.M):
        start = int(hunk.group(1))
        count = 1 if hunk.group(2) is None else int(hunk.group(2))
        lines.update(range(start, start + count))
    return lines


def main():
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return 0

    path = (payload.get("tool_input") or {}).get("file_path")
    if not path or not path.endswith(EXTENSIONS) or not os.path.isfile(path):
        return 0

    try:
        run = subprocess.run(
            [sys.executable, LINTER, "--type", "comment", "--json", path],
            capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return 0
    if run.returncode == 0 or not run.stdout.strip():
        return 0
    try:
        findings = json.loads(run.stdout)
    except (json.JSONDecodeError, ValueError):
        return 0

    # Only rule 6 hits: prose rules on source files are too noisy to block on.
    findings = [f for f in findings if f["rule"].startswith("6.")]
    touched = changed_lines(path)
    if touched is not None:
        findings = [f for f in findings if f["line"] in touched]
    if not findings:
        return 0

    print(f"standards-review: comment violations in {path}", file=sys.stderr)
    for f in findings:
        print(f"  line {f['line']}  rule {f['rule']}: {f['text']}", file=sys.stderr)
        print(f"    -> {f['fix']}", file=sys.stderr)
    print("These are hard gates: comments are 1-3 sentences and 35 words max (a doc comment on a "
          "func or type gets 5 sentences and 80 words), "
          "sit on their own line with a blank line above, and wrapped call arguments "
          "go one per line. Fix these, then continue.", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
