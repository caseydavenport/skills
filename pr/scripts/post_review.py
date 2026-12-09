#!/usr/bin/env python3
"""Adds comments and thread replies to the viewer's PENDING review on a PR,
creating that review if none exists. It never submits the review; the user
does that from the GitHub UI.

Input JSON:
  {"body": "...",                                   # appended to the review body
   "comments": [{"path": "...", "line": N, "start_line": M, "body": "...",
                 "source": "correctness"}],             # source is optional
   "replies": [{"thread_id": "PRRT_...", "body": "..."}],
   "edits": [{"comment_id": "PRRC_...", "body": "..."}]}   # rewrite a pending comment

A comment whose lines fall outside the PR diff is skipped and listed under
"rejected" rather than failing the batch.

--track <mode> --sha <sha> snapshots what this call posted for
review_edits.py, which later compares it with the review the user submits.
"""

import argparse
import json
import sys

import review_edits
from ghpr import commentable_ranges, graphql, graphql_input, in_range, parse_pr

PENDING_QUERY = """
query($owner: String!, $name: String!, $number: Int!) {
  viewer { login }
  repository(owner: $owner, name: $name) {
    pullRequest(number: $number) {
      id headRefOid
      reviews(last: 50, states: PENDING) { nodes { id url body author { login } comments(first: 100) { nodes { id } } } }
    }
  }
}
"""

ADD_REVIEW = """
mutation($input: AddPullRequestReviewInput!) {
  addPullRequestReview(input: $input) {
    pullRequestReview { id url comments(first: 100) { nodes { id path body } } }
  }
}
"""

ADD_THREAD = """
mutation($input: AddPullRequestReviewThreadInput!) {
  addPullRequestReviewThread(input: $input) { thread { id comments(first: 1) { nodes { id } } } }
}
"""

ADD_REPLY = """
mutation($input: AddPullRequestReviewThreadReplyInput!) {
  addPullRequestReviewThreadReply(input: $input) { comment { id } }
}
"""

UPDATE_COMMENT = """
mutation($input: UpdatePullRequestReviewCommentInput!) {
  updatePullRequestReviewComment(input: $input) { pullRequestReviewComment { id } }
}
"""

UPDATE_REVIEW = """
mutation($input: UpdatePullRequestReviewInput!) {
  updatePullRequestReview(input: $input) { pullRequestReview { id } }
}
"""


def draft_thread(c):
    """Converts a draft comment into a DraftPullRequestReviewThread on the RIGHT
    side, adding the start fields only for a multi-line range."""
    t = {"path": c["path"], "line": c["line"], "side": "RIGHT", "body": c["body"]}
    if c.get("start_line") and c["start_line"] != c["line"]:
        t["startLine"] = c["start_line"]
        t["startSide"] = "RIGHT"
    return t


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pr", help="PR URL, owner/name#N, or N with --repo")
    ap.add_argument("input", help="JSON file of comments and replies")
    ap.add_argument("--repo", help="owner/name when pr is a bare number")
    ap.add_argument("--dry-run", action="store_true", help="validate and print the plan only")
    ap.add_argument("--track", choices=("review", "re-review"), help="snapshot the posted text for review_edits.py")
    ap.add_argument("--sha", help="with --track, the head commit the run reviewed")
    args = ap.parse_args()
    if args.track and not args.sha:
        ap.error("--track needs --sha")
    owner, name, number = parse_pr(args.pr, args.repo)

    with open(args.input) as f:
        req = json.load(f)
    body = (req.get("body") or "").strip()
    replies = req.get("replies") or []
    edits = req.get("edits") or []

    ranges = commentable_ranges(owner, name, number)
    comments, rejected = [], []
    for c in req.get("comments") or []:
        start = c.get("start_line") or c["line"]
        if in_range(ranges, c["path"], start, c["line"]):
            comments.append(c)
        else:
            rejected.append({**c, "reason": "lines are outside the PR diff"})

    data = graphql(PENDING_QUERY, owner=owner, name=name, number=number)
    viewer = data["viewer"]["login"]
    pr = data["repository"]["pullRequest"]
    pending = next((r for r in pr["reviews"]["nodes"]
                    if (r["author"] or {}).get("login") == viewer), None)

    result = {"review_id": pending and pending["id"], "created_review": False,
              "comments_added": 0, "replies_added": 0, "edits_applied": 0, "rejected": rejected}
    if args.dry_run:
        result.update(dry_run=True, would_add_comments=len(comments), would_add_replies=len(replies),
                      would_apply_edits=len(edits), would_create_review=pending is None)
        print(json.dumps(result, indent=1))
        return

    # Every comment this call writes, with its new ID, so --track can snapshot exactly the skill's own text.
    posted = []

    def keep(cid, c, kind):
        posted.append({"id": cid, "kind": kind, "source": c.get("source"), "path": c.get("path"),
                       "line": c.get("line"), "start_line": c.get("start_line"),
                       "thread_id": c.get("thread_id"), "body": c["body"]})

    if pending is None:
        if not (comments or replies or body):
            print(json.dumps(result, indent=1))
            return
        created = graphql_input(ADD_REVIEW, {
            "pullRequestId": pr["id"],
            "commitOID": pr["headRefOid"],
            "body": body,
            "threads": [draft_thread(c) for c in comments],
        })["addPullRequestReview"]["pullRequestReview"]
        result.update(review_id=created["id"], created_review=True, comments_added=len(comments), url=created["url"])

        # The new review returns its comments unordered, so match each back to its draft by path and text.
        unmatched = list(created["comments"]["nodes"])
        for c in comments:
            n = next((n for n in unmatched if n["path"] == c["path"]
                      and review_edits.norm(n["body"]) == review_edits.norm(c["body"])), None)
            if n:
                unmatched.remove(n)
                keep(n["id"], c, "comment")
    else:
        for c in comments:
            thread = graphql_input(ADD_THREAD, {"pullRequestReviewId": pending["id"], **draft_thread(c)})
            keep(thread["addPullRequestReviewThread"]["thread"]["comments"]["nodes"][0]["id"], c, "comment")
            result["comments_added"] += 1
        if body and body not in (pending["body"] or ""):
            merged = f"{pending['body'].rstrip()}\n\n{body}" if pending["body"] else body

            # GitHub refuses to edit a pending review created with an empty body, so the body waits for submit.
            if pending["body"]:
                graphql_input(UPDATE_REVIEW, {"pullRequestReviewId": pending["id"], "body": merged})
                result["body_updated"] = True
            else:
                result["body_not_set"] = "pending review has no body; GitHub only accepts one at submit"

    for r in replies:
        reply = graphql_input(ADD_REPLY, {"pullRequestReviewId": result["review_id"],
                                          "pullRequestReviewThreadId": r["thread_id"], "body": r["body"]})
        keep(reply["addPullRequestReviewThreadReply"]["comment"]["id"], {**r, "source": "re-review"}, "reply")
        result["replies_added"] += 1

    for e in edits:
        graphql_input(UPDATE_COMMENT, {"pullRequestReviewCommentId": e["comment_id"], "body": e["body"]})
        result["edits_applied"] += 1

    # A failed snapshot costs one review's evidence, so it is reported rather than failing a post that landed.
    if args.track and result["review_id"]:
        try:
            result["tracked"] = review_edits.track(
                f"{owner}/{name}#{number}",
                result["review_id"],
                result.get("url") or (pending or {}).get("url"),
                args.track,
                args.sha,
                [n["id"] for n in ((pending or {}).get("comments") or {}).get("nodes", [])],
                body if result["created_review"] or result.get("body_updated") else "",
                posted,
                [{"id": e["comment_id"], "body": e["body"]} for e in edits],
            )
        except Exception as err:
            result["track_error"] = str(err)

    print(json.dumps(result, indent=1))
    if rejected:
        sys.exit(2)


if __name__ == "__main__":
    main()
