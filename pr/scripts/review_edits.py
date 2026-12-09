#!/usr/bin/env python3
"""Keeps a log of how the user changes the review comments this skill posts
before submitting them, as evidence for where the review modes need work.

  review_edits.py harvest
      Compares every tracked pending review that has since been submitted or
      discarded against what the skill posted, appends one record per review
      to log.jsonl, and drops its snapshot. Reviews still pending are left.

  review_edits.py note <pr> --reason "<why>" [--comment PRRC_...]
      Attaches the user's reason for an in-session change to the PR's tracked
      pending review, so the harvested edit carries it.

  review_edits.py report [--since YYYY-MM-DD]
      Prints a markdown digest of the log: outcome counts by review pass and
      comment kind, then every edit as a diff, every deletion and every
      comment the user added by hand.

  review_edits.py --self-test

post_review.py --track writes the snapshots. Everything lives under
$PR_REVIEW_EDITS_DIR, default ~/.claude/state/pr-review-edits, outside the
skill's repo because comment text can quote private code.
"""

import argparse
import datetime
import difflib
import glob
import json
import os
import subprocess
import sys
import tempfile

from ghpr import parse_pr

DEFAULT_DIR = os.path.expanduser("~/.claude/state/pr-review-edits")
NIT_PREFIX = "this is a nit"

REVIEW_QUERY = """
query($id: ID!) {
  node(id: $id) {
    ... on PullRequestReview {
      state submittedAt url body
      comments(first: 100) {
        pageInfo { hasNextPage }
        nodes { id body path line startLine replyTo { id } }
      }
    }
  }
}
"""


def log_dir(override=None):
    """Returns the directory holding snapshots and the log, creating it."""
    d = override or os.environ.get("PR_REVIEW_EDITS_DIR") or DEFAULT_DIR
    os.makedirs(os.path.join(d, "pending"), exist_ok=True)
    return d


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def norm(text):
    """Normalizes a comment body for comparison, since GitHub may hand back
    CRLF line endings and trailing whitespace the skill never wrote."""
    return "\n".join(line.rstrip() for line in (text or "").replace("\r\n", "\n").strip().split("\n"))


def write_json(path, data):
    """Writes JSON through a temp file and a rename, so a crash mid-write
    never leaves a half-written snapshot for harvest to choke on."""
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), suffix=".tmp")
    with os.fdopen(fd, "w") as f:
        json.dump(data, f, indent=1)
    os.replace(tmp, path)


def snapshot_path(d, review_id):
    return os.path.join(d, "pending", f"{review_id}.json")


def track(pr, review_id, url, mode, sha, preexisting, body, comments, edits, d=None):
    """Records what the skill just posted into a pending review. The first text
    the skill writes for a comment is its baseline; a later edit through
    post_review.py is kept as an in-session edit, not a new baseline."""
    d = log_dir(d)
    path = snapshot_path(d, review_id)

    # The first post into a review creates its snapshot, noting the comments the user already had there.
    if os.path.exists(path):
        with open(path) as f:
            snap = json.load(f)
    else:
        snap = {"pr": pr, "review_id": review_id, "url": url, "modes": [], "sha": sha, "posted_at": now(),
                "preexisting": sorted(preexisting), "body": "", "comments": {}, "session_edits": [], "notes": []}
    if mode not in snap["modes"]:
        snap["modes"].append(mode)
    snap["url"] = snap.get("url") or url
    if body:
        snap["body"] = f"{snap['body']}\n\n{body}".strip()
    for c in comments:
        snap["comments"].setdefault(c["id"], {**c, "posted_at": now()})

    # An edit to a comment the skill posted is a correction; an edit to the user's own comment makes it skill text.
    for e in edits:
        if e["id"] in snap["comments"]:
            snap["session_edits"].append({"id": e["id"], "body": e["body"], "at": now()})
        else:
            snap["comments"][e["id"]] = {"id": e["id"], "kind": "edit", "source": "pending-check",
                                         "body": e["body"], "posted_at": now()}
    write_json(path, snap)
    return path


def fetch_review(review_id):
    """Returns the review node, or None when GitHub no longer has it, which
    means the user discarded the pending review. Raises on any other error."""
    out = subprocess.run(["gh", "api", "graphql", "-f", f"query={REVIEW_QUERY}", "-f", f"id={review_id}"],
                         capture_output=True, text=True)
    data = json.loads(out.stdout or "{}")
    errors = data.get("errors") or []
    if errors and all(e.get("type") == "NOT_FOUND" for e in errors):
        return None
    if out.returncode != 0 or errors:
        raise RuntimeError(json.dumps(errors or out.stderr))
    return data["data"]["node"]


def diff(before, after):
    return "\n".join(difflib.unified_diff(norm(before).split("\n"), norm(after).split("\n"),
                                          "posted", "submitted", lineterm=""))


def compare(snap, review):
    """Builds the log record for one tracked review: each posted comment's
    outcome (kept, edited or deleted), the comments the user added by hand,
    and the review body before and after."""
    rec = {k: snap.get(k) for k in ("pr", "review_id", "url", "modes", "sha", "posted_at", "notes")}
    rec["harvested_at"] = now()
    edited_in_session = {e["id"] for e in snap.get("session_edits", [])}

    def entry(c, outcome):
        out = {k: c.get(k) for k in ("id", "kind", "source", "path", "line", "start_line", "thread_id")}
        out.update(posted=c["body"], outcome=outcome, edited_in_session=c["id"] in edited_in_session)
        return out

    # A review GitHub no longer has was discarded whole, so every comment in it counts as deleted.
    if review is None:
        rec.update(state="DISCARDED", submitted_at=None)
        rec["comments"] = [entry(c, "deleted") for c in snap["comments"].values()]
        rec["added"] = []
        return rec

    rec.update(state=review["state"], submitted_at=review["submittedAt"], url=review["url"] or rec["url"])
    if review["comments"]["pageInfo"]["hasNextPage"]:
        rec["truncated"] = True
    final = {n["id"]: n for n in review["comments"]["nodes"]}

    # Each posted comment is gone, changed or untouched; compare from the skill's first text.
    rec["comments"] = []
    for cid, c in snap["comments"].items():
        n = final.get(cid)
        if n is None:
            rec["comments"].append(entry(c, "deleted"))
        elif norm(n["body"]) == norm(c["body"]):
            rec["comments"].append(entry(c, "kept"))
        else:
            rec["comments"].append({**entry(c, "edited"), "submitted": n["body"], "diff": diff(c["body"], n["body"])})

    # Comments neither the skill posted nor the user had before it ran are ones the user wrote while reviewing its draft.
    known = set(snap["comments"]) | set(snap.get("preexisting", []))
    rec["added"] = [{"id": n["id"], "path": n["path"], "line": n["line"], "start_line": n["startLine"],
                     "reply": n["replyTo"] is not None, "body": n["body"]}
                    for n in review["comments"]["nodes"] if n["id"] not in known]
    if snap.get("body") or review["body"]:
        rec["body"] = {"posted": snap.get("body", ""), "submitted": review["body"] or "",
                       "changed": norm(snap.get("body", "")) not in norm(review["body"] or "")}
    return rec


def harvest(args):
    """Logs every tracked review that is no longer pending and removes its
    snapshot. Prints a one-line count for the caller's report."""
    d = log_dir(args.dir)
    done, waiting, failed = [], 0, []
    for path in sorted(glob.glob(os.path.join(d, "pending", "*.json"))):
        with open(path) as f:
            snap = json.load(f)
        try:
            review = fetch_review(snap["review_id"])
        except RuntimeError as e:
            failed.append(f"{snap['pr']}: {e}")
            continue

        # The user hasn't submitted it yet, so there is nothing final to compare.
        if review is not None and review["state"] == "PENDING":
            waiting += 1
            continue
        rec = compare(snap, review)
        with open(os.path.join(d, "log.jsonl"), "a") as f:
            f.write(json.dumps(rec) + "\n")
        os.remove(path)
        done.append(rec)

    edited = sum(1 for r in done for c in r["comments"] if c["outcome"] != "kept")
    print(json.dumps({"harvested": len(done), "comments_changed": edited, "added_by_user":
                      sum(len(r["added"]) for r in done), "still_pending": waiting, "errors": failed}, indent=1))
    return 1 if failed else 0


def note(args):
    """Attaches a reason to the newest tracked pending review on the PR."""
    owner, name, number = parse_pr(args.pr, args.repo)
    pr = f"{owner}/{name}#{number}"
    d = log_dir(args.dir)
    snaps = []
    for path in glob.glob(os.path.join(d, "pending", "*.json")):
        with open(path) as f:
            s = json.load(f)
        if s["pr"] == pr:
            snaps.append((s["posted_at"], path, s))
    if not snaps:
        sys.exit(f"no tracked pending review for {pr}")
    _, path, snap = max(snaps)
    snap["notes"].append({"id": args.comment, "reason": args.reason, "at": now()})
    write_json(path, snap)
    print(f"noted on {snap['review_id']}")
    return 0


def kinds(c):
    """Returns the buckets a posted comment counts in for the report."""
    body = norm(c.get("posted", "")).lower()
    out = [f"pass: {c.get('source') or 'untagged'}", f"kind: {c.get('kind') or 'comment'}"]
    if body.startswith(NIT_PREFIX):
        out.append("nit")
    if "```suggestion" in body:
        out.append("has suggestion")
    return out


def render(records, pending):
    """Formats harvested records as the markdown digest report prints."""
    lines = ["# Review edit log", ""]
    comments = [(r, c) for r in records for c in r["comments"]]
    discarded = sum(1 for r in records if r["state"] == "DISCARDED")
    added = [(r, a) for r in records for a in r["added"]]
    lines.append(f"{len(records)} reviews harvested ({discarded} discarded whole), {pending} still pending. "
                 f"{len(comments)} comments posted, {len(added)} added by hand.")
    lines.append("")

    # Outcome counts per bucket show which pass or comment style gets rewritten or dropped most.
    table = {}
    for _, c in comments:
        for k in ["all"] + kinds(c):
            row = table.setdefault(k, {"kept": 0, "edited": 0, "deleted": 0})
            row[c["outcome"]] += 1
    lines += ["| Bucket | Posted | Kept | Edited | Deleted |", "|---|---|---|---|---|"]
    for k in sorted(table, key=lambda k: (k != "all", k)):
        row = table[k]
        lines.append(f"| {k} | {sum(row.values())} | {row['kept']} | {row['edited']} | {row['deleted']} |")

    def where(r, c):
        loc = f"{c.get('path')}:{c.get('line')}" if c.get("path") else c.get("kind", "comment")
        return f"{r['pr']} {loc} ({c.get('source') or 'untagged'}) {r.get('url') or ''}".rstrip()

    def reasons(r, c):
        return [f"Reason: {n['reason']}" for n in r.get("notes") or [] if n.get("id") in (None, c.get("id"))]

    # Edits and deletions in full, each with any reason the user gave in-session.
    for title, outcome in (("Edited", "edited"), ("Deleted", "deleted")):
        hits = [(r, c) for r, c in comments if c["outcome"] == outcome]
        if not hits:
            continue
        lines += ["", f"## {title}"]
        for r, c in hits:
            lines += ["", f"### {where(r, c)}"]
            if r["state"] == "DISCARDED":
                lines.append("Whole review discarded.")
            lines += reasons(r, c)
            lines += ["", "```diff", c["diff"], "```"] if outcome == "edited" else ["", "```", c["posted"], "```"]
    if added:
        lines += ["", "## Added by hand"]
        for r, a in added:
            loc = f"{a['path']}:{a['line']}" + (" (reply)" if a["reply"] else "")
            lines += ["", f"### {r['pr']} {loc} {r.get('url') or ''}".rstrip(), "", "```", a["body"], "```"]
    changed = [r for r in records if (r.get("body") or {}).get("changed")]
    if changed:
        lines += ["", "## Review body changed"]
        for r in changed:
            lines += ["", f"### {r['pr']} {r.get('url') or ''}".rstrip(), "",
                      "```diff", diff(r["body"]["posted"], r["body"]["submitted"]), "```"]
    return "\n".join(lines) + "\n"


def report(args):
    d = log_dir(args.dir)
    records = []
    path = os.path.join(d, "log.jsonl")
    if os.path.exists(path):
        with open(path) as f:
            records = [json.loads(line) for line in f if line.strip()]
    if args.since:
        records = [r for r in records if (r.get("submitted_at") or r["harvested_at"]) >= args.since]
    pending = len(glob.glob(os.path.join(d, "pending", "*.json")))
    sys.stdout.write(render(records, pending))
    return 0


def self_test():
    """Checks tracking, comparison and the report on a synthetic review."""
    cases = []
    with tempfile.TemporaryDirectory() as d:

        # Two posts into one review: the second adds a comment and edits the first in-session.
        c1 = {"id": "C1", "kind": "comment", "source": "correctness", "path": "a.go", "line": 3, "body": "Bug here."}
        c2 = {"id": "C2", "kind": "comment", "source": "standards", "path": "a.go", "line": 9,
              "body": "This is a nit / personal preference: rename.\n\n```suggestion\nx\n```"}
        c3 = {"id": "C3", "kind": "reply", "source": "re-review", "thread_id": "T1", "body": "Still open."}
        track("o/n#1", "R1", "u", "review", "abc", ["OLD"], "Doesn't build.", [c1], [], d=d)
        track("o/n#1", "R1", "u", "re-review", "abc", ["IGNORED"], "", [c2, c3], [{"id": "C1", "body": "Bug."}], d=d)
        with open(snapshot_path(d, "R1")) as f:
            snap = json.load(f)
        cases.append(("baseline kept on in-session edit", snap["comments"]["C1"]["body"] == "Bug here."))
        cases.append(("preexisting set only on create", snap["preexisting"] == ["OLD"]))
        cases.append(("modes accumulate", snap["modes"] == ["review", "re-review"]))

        # The submitted review drops C2, rewrites C1, keeps C3 and gains a comment the user wrote.
        review = {"state": "COMMENTED", "submittedAt": "2026-12-09T00:00:00Z", "url": "https://x", "body": "Doesn't build.",
                  "comments": {"pageInfo": {"hasNextPage": False}, "nodes": [
                      {"id": "C1", "body": "Bug, see below.", "path": "a.go", "line": 3, "startLine": None, "replyTo": None},
                      {"id": "C3", "body": "Still open.\r\n", "path": "a.go", "line": None, "startLine": None, "replyTo": {"id": "Z"}},
                      {"id": "OLD", "body": "mine", "path": "b.go", "line": 1, "startLine": None, "replyTo": None},
                      {"id": "NEW", "body": "missed this", "path": "b.go", "line": 7, "startLine": None, "replyTo": None}]}}
        rec = compare(snap, review)
        out = {c["id"]: c["outcome"] for c in rec["comments"]}
        cases.append(("outcomes", out == {"C1": "edited", "C2": "deleted", "C3": "kept"}))
        cases.append(("session edit flagged", [c["id"] for c in rec["comments"] if c["edited_in_session"]] == ["C1"]))
        cases.append(("added excludes preexisting", [a["id"] for a in rec["added"]] == ["NEW"]))
        cases.append(("body unchanged", rec["body"]["changed"] is False))
        gone = compare(snap, None)
        cases.append(("discarded review deletes all", {c["outcome"] for c in gone["comments"]} == {"deleted"}))
        cases.append(("discarded review renders", "Whole review discarded." in render([gone], 0)))

        # The digest counts per bucket and shows the diff.
        md = render([rec], 0)
        cases.append(("report table", "| all | 3 | 1 | 1 | 1 |" in md and "| nit | 1 | 0 | 0 | 1 |" in md))
        cases.append(("report diff", "+Bug, see below." in md and "## Added by hand" in md))

    failures = [name for name, ok in cases if not ok]
    for name in failures:
        print(f"FAIL: {name}")
    print(f"self-test: {len(cases) - len(failures)}/{len(cases)} passed")
    return 1 if failures else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--dir", help="log directory (default $PR_REVIEW_EDITS_DIR or ~/.claude/state/pr-review-edits)")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("harvest")
    p = sub.add_parser("note")
    p.add_argument("pr", help="PR URL, owner/name#N, or N with --repo")
    p.add_argument("--repo", help="owner/name when pr is a bare number")
    p.add_argument("--comment", help="the comment's node ID (PRRC_...); omit for a note on the whole review")
    p.add_argument("--reason", required=True, help="why the user changed it, in their words")
    p = sub.add_parser("report")
    p.add_argument("--since", help="only reviews submitted on or after this date (YYYY-MM-DD)")
    args = ap.parse_args()
    if args.self_test:
        sys.exit(self_test())
    handlers = {"harvest": harvest, "note": note, "report": report}
    if args.cmd not in handlers:
        ap.print_help()
        sys.exit(2)
    sys.exit(handlers[args.cmd](args))


if __name__ == "__main__":
    main()
