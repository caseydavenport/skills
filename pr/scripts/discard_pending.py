#!/usr/bin/env python3
"""Deletes the user's own pending review comments once feedback mode has fixed
them. Pass comment node IDs (PRRC_...) to drop single comments, or --review
with the pending review's ID (PRR_...) when every comment in it is fixed."""

import argparse
import json

from ghpr import graphql_input

DELETE_COMMENT = """
mutation($input: DeletePullRequestReviewCommentInput!) {
  deletePullRequestReviewComment(input: $input) { clientMutationId }
}
"""

DELETE_REVIEW = """
mutation($input: DeletePullRequestReviewInput!) {
  deletePullRequestReview(input: $input) { clientMutationId }
}
"""


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("comment_ids", nargs="*", help="pending comment node IDs (PRRC_...)")
    ap.add_argument("--review", help="pending review node ID (PRR_...) to delete whole")
    args = ap.parse_args()
    if not args.comment_ids and not args.review:
        ap.error("pass comment IDs, --review, or both")

    # Single comments go first, so a run that also names the review still
    # reports each comment it removed before the review disappears with the rest.
    deleted = []
    for cid in args.comment_ids:
        graphql_input(DELETE_COMMENT, {"id": cid})
        deleted.append(cid)
    if args.review:
        graphql_input(DELETE_REVIEW, {"pullRequestReviewId": args.review})
        deleted.append(args.review)
    print(json.dumps({"deleted": deleted}, indent=1))


if __name__ == "__main__":
    main()
