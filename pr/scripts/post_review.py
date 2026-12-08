#!/usr/bin/env python3
"""Adds comments and thread replies to the viewer's PENDING review on a PR,
creating that review if none exists. It never submits the review; the user
does that from the GitHub UI.

Input JSON:
  {"body": "...",                                   # appended to the review body
   "comments": [{"path": "...", "line": N, "start_line": M, "body": "..."}],
   "replies": [{"thread_id": "PRRT_...", "body": "..."}],
   "edits": [{"comment_id": "PRRC_...", "body": "..."}]}   # rewrite a pending comment

A comment whose lines fall outside the PR diff is skipped and listed under
"rejected" rather than failing the batch.
"""

import argparse
import json
import sys

from ghpr import commentable_ranges, graphql, graphql_input, in_range, parse_pr

PENDING_QUERY = """
query($owner: String!, $name: String!, $number: Int!) {
  viewer { login }
  repository(owner: $owner, name: $name) {
    pullRequest(number: $number) {
      id headRefOid
      reviews(last: 50, states: PENDING) { nodes { id body author { login } } }
    }
  }
}
"""

ADD_REVIEW = """
mutation($input: AddPullRequestReviewInput!) {
  addPullRequestReview(input: $input) { pullRequestReview { id url } }
}
"""

ADD_THREAD = """
mutation($input: AddPullRequestReviewThreadInput!) {
  addPullRequestReviewThread(input: $input) { thread { id } }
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
    args = ap.parse_args()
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
    else:
        for c in comments:
            graphql_input(ADD_THREAD, {"pullRequestReviewId": pending["id"], **draft_thread(c)})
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
        graphql_input(ADD_REPLY, {"pullRequestReviewId": result["review_id"],
                                  "pullRequestReviewThreadId": r["thread_id"], "body": r["body"]})
        result["replies_added"] += 1

    for e in edits:
        graphql_input(UPDATE_COMMENT, {"pullRequestReviewCommentId": e["comment_id"], "body": e["body"]})
        result["edits_applied"] += 1

    print(json.dumps(result, indent=1))
    if rejected:
        sys.exit(2)


if __name__ == "__main__":
    main()
