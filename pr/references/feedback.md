# feedback mode

Address review feedback on the user's own PR: verify each comment against the code, fix what's right, push, resolve what's fixed, and hand the user a short report. The user stays the voice of the PR. Reviewers want to talk to the author, not the author's agent, so this mode never writes a reply to a human reviewer, not even as a draft.

Arguments: a PR (URL, `owner/name#N`, or `N` in the current repo). If the PR's author isn't the viewer, stop: someone else's PR is review mode.

## 1. Gather

1. **Workspace.** Work in a worktree on the PR's head branch, following the user's worktree conventions. Stop and report if the tree has changes you didn't make, or if the branch is behind its remote after a `git fetch`. Each fix commit should hold only its own change.
2. **State.** `$S/pr_state.py <pr> > $T/state.json`.
3. **The list.** Take every unresolved thread in `threads`, outdated ones included, since a moved line doesn't mean the point was addressed. Add every comment in `pending_review.threads`: the user's own pending comments are notes they left for the agent. Skip resolved threads and threads where the user had the last word and nobody replied.

Tag each item with its source, since the source decides what happens to the thread later:

| Source | How to tell | After a fix |
|---|---|---|
| **human** | `started_by` is a person other than the viewer | resolve |
| **bot** | a bot login such as `copilot-pull-request-reviewer` or `github-actions` | resolve |
| **self, submitted** | `started_by` is the viewer, in a submitted review | resolve |
| **self, pending** | in `pending_review.threads` | delete it from the pending review |

## 2. Triage

Read the code at each location before judging; a comment's claim is a hypothesis until the code confirms it. Then give each item one verdict:

- **clear**: the comment is right and the fix is obvious, with no design choice left open. Cheap nits belong here too. So does a fix whose other half lives in another repo or a later PR, such as moving code out to a downstream extension: make this PR's half, and list the other half in the report.
- **disagree**: the comment is wrong, or right in general but not here. Keep the evidence: the line, the test, or the caller that shows it.
- **decision**: the comment is fair but the fix involves a choice the user should own, such as scope, API shape, a behavior change, or deferring work.
- **already fixed**: a later commit or another item covers it.

Group items that touch the same code or concern into one, and flag items that contradict each other so they're decided together. Show the result as one table the user can refer to by number:

| # | Source | Issue | Verdict |
|---|---|---|---|
| 1 | human | `syncIPAM()` returns before the block release finishes. | clear |
| 2 | bot | Suggests a mutex around `cache`, which only one goroutine touches. | disagree |
| 3 | self, pending | Rename `doIt()`. | clear |

## 3. Fix

**Clear items: fix them without waiting.** Work through them in table order. For each one, make the change, run the cheap checks, and commit.

**Disagree and decision items: walk them one at a time** after the clear ones are committed, so the user's attention goes only where judgment is needed. Present each item in one compact message and end with the question:

```
### Item 2/5 - cache.go:88 (bot) - mutex around cache
Problem: <1-2 sentences on what the comment claims>
What the code does: <1-3 sentences, a line or two of code only if it decides it>
Options: A) <fix> B) <other fix> C) no change
My pick: <option>, because <reason>
```

Make no edit on a walked item until the user picks an option. Questions or pushback mean keep discussing. An agreed fix is committed like a clear one. Outcomes other than a fix: **no change** (record the reason for the report), **defer** (record a one-line ticket idea), or **later** (move it to the end).

**Commits.** One new commit per item or group, never an amend, fixup or squash, since reviewers follow the history to see what changed. The subject says what the code now does, like "Release the block before syncIPAM returns", never "Address review feedback" or a reviewer's name. Lint each subject with `${CLAUDE_PLUGIN_ROOT}/casey-voice/scripts/casey_lint.py --type commit`.

**Checks.** Before each commit, build and vet the touched package and run the standards linter inline: `${CLAUDE_PLUGIN_ROOT}/standards-review/scripts/lint.py --repo <worktree> --base <merge base>`. Don't dispatch the standards-reviewer agent for review fixes; it already ran before the branch's first push. Run a package's unit tests when the fix changes behavior or a test was asked for. Leave hour-long suites to CI rather than holding the push for them.

## 4. Push and close threads

1. **Push** once every clear item and every walked item is done. Push without asking, as a plain push to the PR's head remote; never force-push unless the user asks, because reviewers lose their place when history is rewritten. Run the overlay's feedback section first: it may say how to gate CI before a push.
2. **Resolve** every thread whose fix is now pushed, whatever its source: `$S/resolve_threads.py <thread_id>...`. Resolving is reversible from the GitHub UI, so it doesn't wait for approval.
3. **Discard** fixed self-pending comments: `$S/discard_pending.py <comment_id>...`, or `--review <id>` when every comment in the pending review is fixed. Leave unfixed ones in place. Never submit the user's pending review.
4. **Leave open** every thread with a disagree, decision, no-change or defer outcome on a human's comment: those need the user's own words. A bot or self thread with a no-change outcome gets resolved, with the reason in the report.
5. **Body.** If the round changed what the PR does or how, run describe mode's "Updating a PR". The reviewer section describes the PR as it is now; what review changed goes under **Review changes** in the collapsed Agent context block. A round of small fixes leaves the body alone.
6. **Stacks.** If the PR sits under other PRs in a stack, rebase the layers above it with `caseydavenport:gh-stack`.
7. **Overlay hand-offs.** Run whatever the overlay's feedback section lists after a push, such as queuing CI or syncing a ticket.

## 5. Report and re-request

The report leads with what changed and where. Then:

- **Commits pushed**, one line each with its short SHA and the items it fixed.
- **Threads resolved**, as links, and pending comments discarded.
- **Left open for you**, each with the reason: disagreements with the evidence, decisions you deferred, and items marked "later" or "defer".
- **Other halves**: work in another repo or PR that a fix here depends on, one line each.
- **Ticket ideas** for deferred items.

Then ask about re-requesting review. List each human reviewer whose latest review isn't `APPROVED` and whose threads are now resolved or left for the user, and ask whether to re-request them. On a yes: `gh api -X POST repos/<owner>/<name>/pulls/<N>/requested_reviewers -f 'reviewers[]=<login>'`. A reviewer who already approved needs nothing.

## Replies

Post a reply only when the user asks for one, and then only what they ask for. The overlay may narrow what an agent may say on a thread, for example only "Done in <sha>". Replying fails with `user_id can only have one pending review per pull request` while the user has a pending review on the PR. Report that and ask, rather than deleting or submitting their pending review.
