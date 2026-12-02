#!/usr/bin/env python3
"""Resolves review threads by GraphQL thread ID (PRRT_...). Resolving is
reversible from the GitHub UI, so re-review runs it on threads it judged
addressed and reports the list."""

import argparse
import json

from ghpr import graphql_input

RESOLVE = """
mutation($input: ResolveReviewThreadInput!) {
  resolveReviewThread(input: $input) { thread { id isResolved } }
}
"""


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("thread_ids", nargs="+")
    args = ap.parse_args()
    done = []
    for tid in args.thread_ids:
        t = graphql_input(RESOLVE, {"threadId": tid})["resolveReviewThread"]["thread"]
        done.append(t)
    print(json.dumps(done, indent=1))


if __name__ == "__main__":
    main()
