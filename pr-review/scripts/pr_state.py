#!/usr/bin/env python3
"""Dumps what a review needs to know about a PR as JSON: its refs, the viewer's
pending review and its comments, every review thread with its replies, and the
line ranges a new comment may target."""

import argparse
import json

from ghpr import commentable_ranges, graphql, parse_pr

QUERY = """
query($owner: String!, $name: String!, $number: Int!, $cursor: String) {
  viewer { login }
  repository(owner: $owner, name: $name) {
    pullRequest(number: $number) {
      id number title url state isDraft
      author { login }
      baseRefName headRefName headRefOid
      headRepository { nameWithOwner }
      reviews(last: 50) {
        nodes { id databaseId state submittedAt author { login } body url commit { oid } }
      }
      pending: reviews(last: 10, states: PENDING) {
        nodes { id databaseId state submittedAt author { login } body url commit { oid } }
      }
      reviewThreads(first: 100, after: $cursor) {
        pageInfo { hasNextPage endCursor }
        nodes {
          id isResolved isOutdated path line startLine originalLine diffSide
          comments(first: 50) {
            nodes {
              id databaseId body createdAt url state
              author { login }
              commit { oid }
              originalCommit { oid }
              pullRequestReview { id state }
            }
          }
        }
      }
    }
  }
}
"""


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("pr", help="PR URL, owner/name#N, or N with --repo")
    ap.add_argument("--repo", help="owner/name when pr is a bare number")
    args = ap.parse_args()
    owner, name, number = parse_pr(args.pr, args.repo)

    threads, cursor = [], None
    while True:
        data = graphql(QUERY, owner=owner, name=name, number=number, cursor=cursor)
        pr = data["repository"]["pullRequest"]
        page = pr["reviewThreads"]
        threads += page["nodes"]
        if not page["pageInfo"]["hasNextPage"]:
            break
        cursor = page["pageInfo"]["endCursor"]

    viewer = data["viewer"]["login"]
    pending = next((r for r in pr["pending"]["nodes"]
                    if (r["author"] or {}).get("login") == viewer), None)

    out_threads, pending_comments = [], []
    for t in threads:
        comments = [{
            "id": c["id"],
            "database_id": c["databaseId"],
            "author": (c["author"] or {}).get("login"),
            "body": c["body"],
            "created_at": c["createdAt"],
            "url": c["url"],
            "pending": (c["pullRequestReview"] or {}).get("state") == "PENDING",
            "original_commit": (c["originalCommit"] or {}).get("oid"),
        } for c in t["comments"]["nodes"]]
        if not comments:
            continue
        entry = {
            "thread_id": t["id"],
            "path": t["path"],
            "line": t["line"],
            "start_line": t["startLine"],
            "original_line": t["originalLine"],
            "side": t["diffSide"],
            "resolved": t["isResolved"],
            "outdated": t["isOutdated"],
            "started_by": comments[0]["author"],
            "comments": comments,
        }
        if all(c["pending"] for c in comments) and comments[0]["author"] == viewer:
            pending_comments.append(entry)
        else:
            out_threads.append(entry)

    print(json.dumps({
        "viewer": viewer,
        "pr": {
            "id": pr["id"],
            "repo": f"{owner}/{name}",
            "number": pr["number"],
            "title": pr["title"],
            "url": pr["url"],
            "state": pr["state"],
            "draft": pr["isDraft"],
            "author": (pr["author"] or {}).get("login"),
            "base": pr["baseRefName"],
            "head": pr["headRefName"],
            "head_sha": pr["headRefOid"],
            "head_repo": (pr["headRepository"] or {}).get("nameWithOwner"),
        },
        "pending_review": pending and {
            "id": pending["id"],
            "database_id": pending["databaseId"],
            "body": pending["body"],
            "commit": (pending["commit"] or {}).get("oid"),
            "threads": pending_comments,
        },
        "submitted_reviews": [{
            "id": r["id"],
            "author": (r["author"] or {}).get("login"),
            "state": r["state"],
            "submitted_at": r["submittedAt"],
            "commit": (r["commit"] or {}).get("oid"),
            "body": r["body"],
            "url": r["url"],
        } for r in pr["reviews"]["nodes"] if r["state"] != "PENDING"],
        "threads": out_threads,
        "commentable": commentable_ranges(owner, name, number),
    }, indent=1))


if __name__ == "__main__":
    main()
