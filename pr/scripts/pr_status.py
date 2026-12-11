#!/usr/bin/env python3
"""Sorts the viewer's open PRs by what they need from the viewer, as JSON.

Each PR lands in one group: needs_you_fresh, needs_you_stalled, ready,
bot_only or waiting. A PR in a needs_you group lists its open asks: unresolved
threads where someone else spoke last, plus reviews and top-level comments
newer than the viewer's last reply or non-merge commit. The script only finds
candidates; status mode judges whether each one is a real ask."""

import argparse
import json
import subprocess
from datetime import datetime, timezone

from ghpr import graphql

BATCH = 10
BODY_CHARS = 400

# Services that post as plain user accounts rather than GitHub Apps.
USER_BOTS = {"CLAassistant", "codecov-commenter", "netlify"}

FIELDS = """
  number title url isDraft reviewDecision mergeable updatedAt
  repository { nameWithOwner }
  commits(last: 40) {
    nodes { commit {
      oid committedDate messageHeadline
      parents { totalCount }
      author { user { login } }
      statusCheckRollup { state }
    } }
  }
  reviews(last: 30) { nodes { author { __typename login } authorAssociation state submittedAt body url } }
  comments(last: 30) { nodes { author { __typename login } authorAssociation createdAt body url } }
  reviewThreads(first: 100) {
    nodes {
      isResolved isOutdated path
      comments(last: 20) { nodes { author { __typename login } authorAssociation createdAt body url } }
    }
  }
"""


def open_prs(author, repos):
    """Lists (owner/name, number) for every open PR by author, optionally only
    in the given repos."""
    args = ["gh", "search", "prs", f"--author={author}", "--state=open",
            "--limit", "200", "--json", "repository,number"]
    for r in repos:
        args += ["--repo", r]
    out = subprocess.run(args, capture_output=True, text=True, check=True).stdout
    return [(p["repository"]["nameWithOwner"], p["number"]) for p in json.loads(out)]


def fetch(prs):
    """Fetches the review state of every PR, BATCH at a time, each PR as an
    aliased field of one GraphQL query."""
    out = []
    for i in range(0, len(prs), BATCH):
        chunk = prs[i:i + BATCH]
        parts = []
        for j, (repo, number) in enumerate(chunk):
            owner, name = repo.split("/", 1)
            parts.append(f'p{j}: repository(owner: "{owner}", name: "{name}") '
                         f'{{ pullRequest(number: {number}) {{ {FIELDS} }} }}')
        data = graphql("query {" + "\n".join(parts) + "}")
        out += [data[f"p{j}"]["pullRequest"] for j in range(len(chunk))]
    return out


def login(node):
    return (node.get("author") or {}).get("login")


def is_bot(node, ignore):
    """Treats GitHub App accounts and any login the caller listed as bots, since
    some CI and CLA services post from plain user accounts."""
    a = node.get("author") or {}
    return a.get("__typename") == "Bot" or a.get("login") in ignore


def clip(text):
    text = " ".join((text or "").split())
    return text if len(text) <= BODY_CHARS else text[:BODY_CHARS] + "..."


def age_days(ts, now):
    return (now - datetime.fromisoformat(ts.replace("Z", "+00:00"))).days


def summarize(pr, me, ignore, fresh_days, now):
    """Finds the open asks on one PR and picks its group."""
    commits = [n["commit"] for n in pr["commits"]["nodes"]]
    head = commits[-1] if commits else {}

    # The viewer's own commits, without merges from the base branch, since a
    # merge from master answers nobody.
    mine = [c for c in commits
            if c["parents"]["totalCount"] == 1 and ((c["author"] or {}).get("user") or {}).get("login") == me]

    # The viewer's last word is their latest real commit, comment, review or
    # thread reply. Reviews and comments older than it count as answered.
    times = [c["committedDate"] for c in mine]
    times += [c["createdAt"] for c in pr["comments"]["nodes"] if login(c) == me]
    times += [r["submittedAt"] for r in pr["reviews"]["nodes"] if login(r) == me and r["submittedAt"]]
    for t in pr["reviewThreads"]["nodes"]:
        times += [c["createdAt"] for c in t["comments"]["nodes"] if login(c) == me]
    last_word = max(times, default="")

    asks = []

    # An unresolved thread is open until the viewer replies in it, however old.
    # Outdated bot threads are dropped, since the code they flagged has moved.
    for t in pr["reviewThreads"]["nodes"]:
        cs = t["comments"]["nodes"]
        if t["isResolved"] or not cs or login(cs[-1]) == me:
            continue
        last, bot = cs[-1], is_bot(cs[-1], ignore)
        if bot and t["isOutdated"]:
            continue
        asks.append({"kind": "thread", "by": login(last), "bot": bot, "at": last["createdAt"],
                     "path": t["path"], "outdated": t["isOutdated"], "replies": len(cs) - 1,
                     "url": last["url"], "role": last.get("authorAssociation"), "body": clip(last["body"])})

    # A person's review counts when it postdates the viewer's last word and
    # requests changes or leaves a comment body. Approvals and bot summaries
    # ask nothing; a bot's real points arrive as threads.
    for r in pr["reviews"]["nodes"]:
        if login(r) == me or is_bot(r, ignore) or not r["submittedAt"] or r["submittedAt"] <= last_word:
            continue
        if r["state"] == "CHANGES_REQUESTED" or (r["state"] == "COMMENTED" and r["body"].strip()):
            asks.append({"kind": "review", "state": r["state"], "by": login(r), "bot": False,
                         "at": r["submittedAt"], "url": r["url"], "role": r.get("authorAssociation"),
                         "body": clip(r["body"])})

    # A top-level comment counts only from a person, since bot comments here
    # are previews, CI reports and CLA checks.
    for c in pr["comments"]["nodes"]:
        if login(c) == me or is_bot(c, ignore) or c["createdAt"] <= last_word:
            continue
        asks.append({"kind": "comment", "by": login(c), "bot": False, "at": c["createdAt"],
                     "url": c["url"], "role": c.get("authorAssociation"), "body": clip(c["body"])})

    asks.sort(key=lambda a: a["at"])
    human = [a for a in asks if not a["bot"]]

    # Commits after the oldest human ask may already answer it; status mode
    # reads their headlines before calling the ask open.
    since = human[0]["at"] if human else None
    after = [{"sha": c["oid"][:9], "at": c["committedDate"], "headline": c["messageHeadline"]}
             for c in mine if since and c["committedDate"] > since]

    # Latest review per person, so a reviewer who approved after requesting
    # changes no longer counts as blocking.
    latest = {}
    for r in pr["reviews"]["nodes"]:
        if login(r) != me and r["state"] in ("APPROVED", "CHANGES_REQUESTED", "DISMISSED"):
            latest[login(r)] = r["state"]
    blocking = sorted(k for k, v in latest.items() if v == "CHANGES_REQUESTED")

    # Human asks decide the group first, split by the age of the newest one.
    # Then an approval, then bot-only threads; everything else waits on others.
    if human:
        newest = age_days(human[-1]["at"], now)
        group = "needs_you_fresh" if newest <= fresh_days else "needs_you_stalled"
    elif pr["reviewDecision"] == "APPROVED" and not pr["isDraft"]:
        group = "ready"
    elif asks:
        group = "bot_only"
    else:
        group = "waiting"

    out = {
        "group": group,
        "repo": pr["repository"]["nameWithOwner"],
        "number": pr["number"],
        "title": pr["title"],
        "url": pr["url"],
        "draft": pr["isDraft"],
        "review_decision": pr["reviewDecision"],
        "ci": (head.get("statusCheckRollup") or {}).get("state"),
        "mergeable": pr["mergeable"],
        "updated_days_ago": age_days(pr["updatedAt"], now),
    }

    # Waiting PRs stay small, since status mode only counts them.
    if group != "waiting":
        out.update({"last_word": last_word or None, "changes_requested_by": blocking,
                    "asks": asks, "commits_after_first_ask": after})
    return out


def fake_pr(threads=(), reviews=(), comments=(), commits=(), decision=None, draft=False):
    """Builds a PR record shaped like the GraphQL result, for the self-test.
    Each item is a tuple: threads are (author, at, resolved, outdated, bot),
    reviews and comments are (author, at, state or body), commits are
    (author, at, parents)."""
    def who(name, bot=False):
        return {"__typename": "Bot" if bot else "User", "login": name}

    return {
        "number": 1, "title": "t", "url": "u", "isDraft": draft, "reviewDecision": decision,
        "mergeable": "MERGEABLE", "updatedAt": "2026-01-10T00:00:00Z",
        "repository": {"nameWithOwner": "o/r"},
        "commits": {"nodes": [{"commit": {
            "oid": "abcdef1234", "committedDate": at, "messageHeadline": "h",
            "parents": {"totalCount": parents}, "author": {"user": {"login": a}},
            "statusCheckRollup": {"state": "SUCCESS"}}} for a, at, parents in commits]},
        "reviews": {"nodes": [{"author": who(a), "state": s, "submittedAt": at,
                               "body": "please change" if s != "APPROVED" else "lgtm", "url": "u"}
                              for a, at, s in reviews]},
        "comments": {"nodes": [{"author": who(a), "createdAt": at, "body": b, "url": "u"}
                               for a, at, b in comments]},
        "reviewThreads": {"nodes": [{
            "isResolved": res, "isOutdated": out, "path": "f.go",
            "comments": {"nodes": [{"author": who(a, bot), "createdAt": at, "body": "x", "url": "u"}]}}
            for a, at, res, out, bot in threads]},
    }


def self_test():
    """Checks the grouping rules on fake PRs, at a fixed time with a 7-day
    freshness window."""
    now = datetime(2026, 1, 10, tzinfo=timezone.utc)
    cases = [
        ("open human thread, recent", fake_pr(threads=[("rev", "2026-01-09T00:00:00Z", False, False, False)]),
         "needs_you_fresh"),
        ("open human thread, old", fake_pr(threads=[("rev", "2025-12-01T00:00:00Z", False, False, False)]),
         "needs_you_stalled"),
        ("resolved thread", fake_pr(threads=[("rev", "2026-01-09T00:00:00Z", True, False, False)]),
         "waiting"),
        ("viewer spoke last", fake_pr(threads=[("me", "2026-01-09T00:00:00Z", False, False, False)]),
         "waiting"),
        ("approval with a body", fake_pr(reviews=[("rev", "2026-01-09T00:00:00Z", "APPROVED")],
                                         decision="APPROVED"), "ready"),
        ("approved draft", fake_pr(decision="APPROVED", draft=True), "waiting"),
        ("changes requested after a real commit",
         fake_pr(reviews=[("rev", "2026-01-09T00:00:00Z", "CHANGES_REQUESTED")],
                 commits=[("me", "2026-01-08T00:00:00Z", 1)]), "needs_you_fresh"),
        ("review answered by a later commit",
         fake_pr(reviews=[("rev", "2026-01-08T00:00:00Z", "COMMENTED")],
                 commits=[("me", "2026-01-09T00:00:00Z", 1)]), "waiting"),
        ("a master merge answers nobody",
         fake_pr(reviews=[("rev", "2026-01-08T00:00:00Z", "COMMENTED")],
                 commits=[("me", "2026-01-09T00:00:00Z", 2)]), "needs_you_fresh"),
        ("live bot thread", fake_pr(threads=[("bot", "2026-01-09T00:00:00Z", False, False, True)]),
         "bot_only"),
        ("outdated bot thread", fake_pr(threads=[("bot", "2026-01-09T00:00:00Z", False, True, True)]),
         "waiting"),
        ("comment from an ignored login", fake_pr(comments=[("CLAassistant", "2026-01-09T00:00:00Z", "cla")]),
         "waiting"),
    ]
    failed = 0
    for name, pr, want in cases:
        got = summarize(pr, "me", USER_BOTS, 7, now)["group"]
        if got != want:
            failed += 1
            print(f"FAIL {name}: got {got}, want {want}")
    print(f"self-test: {len(cases) - failed}/{len(cases)} passed")
    raise SystemExit(1 if failed else 0)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--self-test", action="store_true", help="check the grouping rules and exit")
    ap.add_argument("--author", default="@me", help="PR author; default the viewer")
    ap.add_argument("--repo", action="append", default=[], help="limit to owner/name; repeatable")
    ap.add_argument("--fresh-days", type=int, default=7,
                    help="asks newer than this many days are fresh; default 7")
    ap.add_argument("--ignore", action="append", default=[],
                    help="login to treat as a bot, for services that post as users; repeatable")
    args = ap.parse_args()
    if args.self_test:
        self_test()

    me = graphql("query { viewer { login } }")["viewer"]["login"]
    author = me if args.author == "@me" else args.author
    now = datetime.now(timezone.utc)
    prs = fetch(open_prs(author, args.repo))
    ignore = USER_BOTS | set(args.ignore)
    rows = [summarize(p, author, ignore, args.fresh_days, now) for p in prs]

    order = ["needs_you_fresh", "needs_you_stalled", "ready", "bot_only", "waiting"]
    rows.sort(key=lambda r: (order.index(r["group"]), r["updated_days_ago"]))
    counts = {g: sum(r["group"] == g for r in rows) for g in order}
    print(json.dumps({"viewer": author, "total": len(rows), "counts": counts, "prs": rows}, indent=1))


if __name__ == "__main__":
    main()
