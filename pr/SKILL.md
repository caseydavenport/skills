---
name: pr
description: The user's pull request workflow, one mode per job. describe - open a PR, rewrite its body, title, labels or release note after pushes or a review round, or check a body. review - review a PR into a PENDING GitHub review with /code-review, standards and architecture passes and a checklist; re-review checks whether earlier comments were addressed. feedback - address review comments on the user's own PR, fixing, pushing, resolving threads and updating the body. self-review - review the user's own PR, then fix what it found. status - check all of the user's open PRs and group the ones that need them: unanswered review feedback, approved PRs ready to merge, bot-only comments. Use for "which of my PRs need attention", "status of my PRs", "what feedback is waiting on me", "go through my open PRs", "open a PR", "update the PR description", "review <PR>", "re-review", "did they address my comments", "address the feedback", "fix the comments on my PR", "see pending feedback", "self-review", "what do I change in your reviews", and after any push that changes what a PR does. Never submits a review or replies to a human reviewer.
---

# pr

One skill for every job on a pull request. Each mode lives in its own reference file; read only the one this run needs.

| Mode | Use it when | Read |
|---|---|---|
| `describe` (alias `create`) | Opening a PR, updating its body, title, labels or release note, or linting a body | `references/describe.md` |
| `review` | Reviewing a PR, someone else's or the user's own, into a pending review | `references/review.md` |
| `re-review` | Checking whether the user's earlier review comments were addressed | `references/review.md`, re-review mode |
| `feedback` | Addressing review comments, or the user's own pending comments, on the user's own PR | `references/feedback.md` |
| `self-review` | Reviewing the user's own PR and fixing what the review finds, in one run | `references/review.md`, self-review mode, then `references/feedback.md` |
| `status` | Checking all of the user's open PRs for unanswered feedback, approvals and stalls, read-only | `references/status.md` |

## Picking the mode

An explicit first argument (`/caseydavenport:pr feedback 14799`) wins. Otherwise pick from the request and the PR's author:

- Comments on a PR the user wrote mean `feedback`, whether a reviewer, a bot or the user left them. "See pending feedback" on the user's own PR is `feedback` too: their pending comments are notes for the agent.
- "Self-review", "review and fix my PR", or a review request that also asks for fixes on the user's own PR means `self-review`.
- "Review" with no other cue means `review`, even on the user's own PR. The findings land in their pending review for them to read, and nothing is fixed.
- A push that changes what an open PR does means `describe`, to bring the body back in line.
- A question about the user's PRs as a set, with no single PR named ("which PRs need me", "anything waiting on me"), means `status`. Status only reports; following up on one of its PRs is `feedback`.

`pr_state.py` reports the PR's author and the viewer, so check it when the request is ambiguous rather than asking.

## Shared pieces

- `$S` means `${CLAUDE_SKILL_DIR}/scripts`. `$T` means a scratch directory for this run: `$CLAUDE_JOB_DIR/tmp` in a background job, otherwise `/tmp/pr-<N>`.
- `$S/pr_state.py <pr> > $T/state.json` dumps everything a mode needs about a PR's review state: the viewer, the author, the user's pending review with its comments, every other thread with its replies, submitted reviews, and the commentable line ranges.
- `$S/review_history.py check <pr>` reports whether the review modes already ran on the PR's head commit, from the body's Review history and the user's own GitHub reviews; `record` adds a run to that history on the user's own PR.
- `$S/review_edits.py` keeps the review edit log: how the user changed the comments review and re-review posted before submitting them. `post_review.py --track` snapshots each post, `harvest` compares the snapshots with submitted reviews, `note` adds the user's reason for an in-session change, and `report` prints a digest by review pass and comment kind. It lives in `~/.claude/state/pr-review-edits` (or `$PR_REVIEW_EDITS_DIR`). Run `harvest` then `report` when the user asks what they keep changing, and before changing `checklist.md` or the review brief.
- Text under the user's name goes through the `caseydavenport:casey-voice-writer` agent. The main session never drafts it.
- Modes hand off to each other. Feedback runs describe when a round changes what the PR does, and self-review is review followed by feedback.

## Local overlay

If `~/.claude/overlays/pr.md` exists, read it after picking the mode. It holds rules for the user's own org, in a section per mode, and they win over the reference file. `pr_lint.py` separately merges `~/.claude/overlays/pr/prefs.toml` over `prefs.toml`.
