# review and re-review modes

The user's PR review. It wraps the built-in /code-review at high effort, runs the `caseydavenport:standards-reviewer` agent alongside it, and adds a `caseydavenport:architecture-reviewer` pass when a gate script finds architectural implications. It applies the user's growing checklist and writes the findings in the user's voice into a PENDING GitHub review, with suggestion blocks for every standards fix and any concrete code fix.

Two modes: **review** (the default) and **re-review** ("re-review", "did they address my comments", "check the follow-ups"). Both end with comments in the user's PENDING review on GitHub. Nothing is ever submitted: the user reads the pending review and submits it from the GitHub UI.

Arguments: a PR (URL, `owner/name#N`, or `N` in the current repo), optionally an effort level for `/code-review` (default `high`).

`$S` and `$T` are as SKILL.md defines them. `$C` means the repo's main local clone: the current directory when it is that repo, otherwise ask the user where it is.

## Setup (both modes)

1. **State.** `$S/pr_state.py <pr> > $T/state.json`. It holds the PR's refs and head SHA, the user's pending review with its threads, every other thread with replies, their submitted reviews, and the line ranges a comment may target.
   **Earlier runs.** `$S/review_history.py check <pr> > $T/history.json`. Exit 3 means the head commit was already reviewed: an entry in the body's Review history, or one of the user's own GitHub reviews (submitted or pending) on that commit. Stop before any pass, tell the user which run covered it (its entry line or review URL), and go on only if they ask for another pass. A pending review the user started by hand matches too, so name it rather than assuming it came from this skill. Keep the head SHA from `$T/state.json` for the record step at the end; fixes pushed during the run don't change which commit was reviewed.
   **Edit log.** `$S/review_edits.py harvest`. It compares every review an earlier run posted with what the user submitted, or notes that they discarded it, and logs the difference. When it harvested any, give its counts in one line of the report.
2. **Checklist.** Read `${CLAUDE_SKILL_DIR}/checklist.md`, and the review section of `~/.claude/overlays/pr.md` if it exists, now, so it is in context before `/code-review` forks. Every pass in this run applies it. When the overlay names another skill to load for PRs that touch certain paths, match those paths against the files under `commentable` in `$T/state.json` and invoke the skill here, for the same reason: the fork only inherits what is already in context.
3. **Worktrees.** Fetch the PR into the main clone without trusting any remote name, then add two worktrees under `$T`:

   ```bash
   git -C $C fetch git@github.com:<owner>/<name>.git \
     +refs/pull/<N>/head:refs/pr-review/<N>/head +refs/heads/<base>:refs/pr-review/<N>/base
   git -C $C worktree add --detach $T/review-<N> refs/pr-review/<N>/head
   git -C $C worktree add --detach $T/review-<N>-std refs/pr-review/<N>/head
   ```

   The `-std` copy is for the standards fix commit, so it never edits the tree `/code-review` is reading. If a worktree already exists, `git -C <it> checkout --detach refs/pr-review/<N>/head` instead. Remove both at the end of the run.

## Review mode

4. **Gate the architecture pass, then run the passes in parallel.** First run `$S/arch_gate.py --repo $T/review-<N> --base refs/pr-review/<N>/base > $T/arch_gate.json`. It diffs from the merge base and prints `run`, the `reasons` it fired, and the touched `packages`. It fires on a new package, a new interface or exported type, a changed exported surface in a package other packages import, or source changes across three or more packages. Then start every pass that applies and wait for all their notifications (don't poll):
   - **Correctness**: the `code-review` skill with args `<PR URL> <effort>`. It forks from this context, so it sees these instructions. **To the code-review fork:** review the code in `$T/review-<N>`, apply checklist.md and cite its items as `[P<n>]`, and return findings only. Don't run the standards pass (this skill does), and don't post, draft voice text, or touch GitHub. Those steps belong to the main session.
   - **Standards**: when the diff touches `.go`, `.py` or `.sh` files, dispatch the `caseydavenport:standards-reviewer` agent in **fix** mode on `$T/review-<N>-std` with base `refs/pr-review/<N>/base`. Tell it this is a scratch copy of someone else's PR: make every finding that can be fixed by editing the touched lines (judgment items included), commit once, and report each finding with its file and line *at the PR head*, marked fixed or left.
   - **Architecture**: only when `$T/arch_gate.json` says `"run": true`. Dispatch the `caseydavenport:architecture-reviewer` agent with the worktree `$T/review-<N>` (it only reads, so it can share with `/code-review`), base `refs/pr-review/<N>/base`, the path to `$T/arch_gate.json`, and the PR title and body from `$T/state.json`. It returns findings, each with a strength, an origin of `pr` or `pre-existing`, and an anchor. It covers checklist P9, so the code-review fork can skip P9 when this pass runs.
5. **Suggestions from the standards commit.** `$S/suggestions.py --repo $T/review-<N>-std --base <head_sha> --state $T/state.json`. Match each hunk to its standards finding by file and line. Every standards finding whose hunk is `in_diff` gets that suggestion block verbatim. A finding with no hunk, or a hunk outside the diff, becomes a plain comment. On someone else's PR, group cosmetic findings by kind first, per checklist P10: one comment per kind, not per instance.
6. **Suggestions for correctness findings.** When a fix is a concrete replacement of lines inside the diff, write the suggestion block yourself, over the exact lines it replaces. Read the surrounding code first; a suggestion that doesn't compile is worse than none. Design-level findings stay prose.
   Architecture findings stay prose too. Only those with origin `pr` rated Strong or Worth exploring become comments, on their anchor line. Speculative and pre-existing findings go in the report instead, since the author shouldn't be asked to fix code they didn't write or a cost nobody has shown.
7. **Dedupe.** Drop findings already raised in another reviewer's open thread (P3) or already covered by one of the user's pending comments. Merge a correctness and a standards finding on the same line into one comment. When an architecture finding and a correctness finding describe the same problem, keep the correctness one and add the architecture alternative to it.
8. **Check the existing pending comments.** For each thread in `pending_review.threads`, judge it against the code at the head SHA: is it still correct, still on the right line, not already fixed, not duplicated by another reviewer, and clean under casey-voice? For each problem, propose the fix: new wording for an `=== EDIT` block, a move, or a delete. Don't apply any of these yet; they go in the report for the user to approve.
9. **Draft.** Dispatch `caseydavenport:casey-voice-writer` with artifact type "code review comments", the output path `$T/draft.md`, and every surviving finding (file, line or range, the finding, its evidence, and any suggestion block). Tell it:
   - Use the block format in `$S/draft_to_json.py`'s docstring: one `=== path:line` or `=== path:start-end` block per comment, plus at most one `=== BODY` block, used only for a verdict worth stating up front (for example "doesn't build").
   - Each comment follows the "Code Review Comments" rules in `${CLAUDE_PLUGIN_ROOT}/casey-voice/references/pr-workflow.md`: one point per comment, the phrasing matched to how much it matters, then its suggestion block copied verbatim. Never edit inside a suggestion block. Mark each finding you pass as must-fix, minor, or nit. A minor one gets an out for the author. A nit (a style or taste point, usually from the standards pass) opens with "This is a nit / personal preference from my standards reviewer, so feel free to ignore: " and must carry a suggestion block, so write one for any nit that lacks a hunk.
   - Lead each finding in the brief with its design-level reason: what the system guarantees, or what breaks and for whom. Pass function names and `file:line` separately, marked as evidence the writer may link, so the comment argues from the design rather than tracing code.
   - Mark architecture findings minor. Each asks "why not this?": it names the cost the reviewer sees and the alternative, then asks whether the author weighed it, leaving room for a reason the reviewer missed. Pass the agent's problem, alternative and evidence, never its `term` field, so the comment stays in plain Go terms. They carry no suggestion block.
   - End each comment header with the pass that found it, `[correctness]`, `[standards]` or `[architecture]`, or the overlay's tag such as `[e2e]`. Pass the tag with each finding; it feeds the review edit log and never reaches GitHub.
   - Run `$S/draft_to_json.py $T/draft.md $T/review.json` and fix every lint hit it reports before returning.
10. **Post.** `$S/post_review.py <pr> $T/review.json --track review --sha <head SHA>`. It appends to the user's pending review, or creates a pending one, and never submits. It lists comments whose lines fall outside the diff under `rejected`; put those in the report instead. `--track` saves what it posted, so a later harvest can show what the user changed before submitting.
11. **Record.** `$S/review_history.py record <pr> --mode review --sha <head SHA> --note "<n> comments posted"`. On the user's own PR it adds the entry to the body's Review history. On anyone else's PR it leaves the body alone, since the pending review already records the commit it was made on.

## Re-review mode

4. **Find the user's open threads**: entries in `threads` with `started_by` equal to `viewer` and `resolved` false. Also note their latest submitted review's `commit`, the last code they reviewed.
5. **Judge each thread** against the head SHA. Read every reply. Diff the file from the comment's `original_commit` to the head (`git -C <worktree> diff <original_commit> HEAD -- <path>`); if that commit is gone after a force-push, read the current code at the location instead. Pick one verdict:
   - **addressed**: the code now does what the comment asked, or something equivalent.
   - **answered**: no code change, but a reply that gives reasons. Say whether the reasons hold.
   - **partial**: some of it was done.
   - **open**: neither changed nor answered.
6. **Resolve the addressed threads**: `$S/resolve_threads.py <thread_id>...`. Resolving can be undone in the UI, so it doesn't wait for approval. Every other verdict stays open for the user.
7. **Review what's new.** Run step 4 of review mode on the new code. When the last-reviewed commit is still an ancestor of the head, tell the code-review fork to focus on `git diff <last reviewed>..HEAD`, and give caseydavenport:standards-reviewer that commit as its base. Run `arch_gate.py` with that commit as `--base` too, so a delta that only applies review suggestions skips the architecture pass. After a force-push, review the whole PR. Then do steps 5-7 of review mode.
8. **Blockers.** A blocker is an open or partial thread, or a new finding, that breaks correctness, security, the build or compatibility, or that leaves a bug fix or feature without tests (P5). Answered threads whose reasons don't hold count as open.
9. **Draft and post.** As in review-mode steps 9-10, with `--track re-review`. Partial and open threads, and answered ones whose reasons don't hold, get a short follow-up as an `=== REPLY <thread_id>` block. New findings get comment blocks.
10. **Record** as in review-mode step 11, with `--mode re-review` and a note giving the threads resolved and the new comments posted.

## Report to the user

Lead with the link to the pending review and the verdict (re-review: "no blockers" or the blocker count). Then, as applicable:

- New comments added, one line each (`path:line`, the point, whether it carries a suggestion).
- Problems found in the user's existing pending comments, each with its proposed edit, move, or delete. Apply approved edits with `=== EDIT` blocks through `post_review.py`, with the run's `--track` and `--sha`; a delete is `deletePullRequestReviewComment` through `gh api graphql`.
- Re-review: threads resolved (with links), then answered, partial and open threads, each with its verdict and a one-line reason.
- Comments rejected because they fall outside the diff, and standards findings that couldn't be turned into suggestions.
- Whether the standards pass ran, or why it didn't (no matching files).
- Whether the architecture pass ran, with the gate's reasons, or that the gate skipped it. When it ran, list its Speculative and pre-existing findings, each with its anchor and one line on the problem. Pre-existing ones are candidates for a follow-up issue, not PR comments.

Never reply to another reviewer's thread or submit the review. The pending review is the user's to edit and send.

When the user asks to reword, move or drop a comment this run posted, make the change, then log why in their words: `$S/review_edits.py note <pr> --comment <PRRC_ id> --reason "<why>"`. Leave out `--comment` for a reason about the whole review. The reason is the part of the edit log a diff can't show.

## Self-review mode

Review the user's own PR, then fix what the review found in the same run. The findings go into the user's pending review first, so whatever isn't fixed stays there as a to-do they can read in the GitHub UI. Stop if the PR's author isn't the viewer.

1. **Review.** Run Setup and review-mode steps 4-8 as usual. Every pass still applies; the user wants the same bar their reviewers hold.
2. **Draft the notes yourself.** Skip the casey-voice-writer, since these comments are notes for the agent and the user, not text a reviewer reads. Write one block per finding in `$S/draft_to_json.py`'s format: the problem and its evidence in a sentence or two, tagged must-fix, minor or nit, then any suggestion block verbatim. Convert with `$S/draft_to_json.py --no-lint $T/draft.md $T/review.json`.
3. **Post** with `$S/post_review.py <pr> $T/review.json`, without `--track`: these notes are for the agent, so the review edit log skips them. It appends to the user's existing pending review if there is one. Never submit it.
4. **Fix.** Refresh the state with `$S/pr_state.py <pr> > $T/state.json`, then run feedback mode (`references/feedback.md`). Its workspace check still applies, since the fixes land on the PR branch rather than in the review worktrees. The list is the user's pending comments, both the new ones and any already there. Leave other reviewers' threads alone unless the user asked to address those too. A suggestion block or a must-fix with one obvious fix counts as clear.
5. **Record** after feedback mode has pushed and updated the body, so a body rewrite can't drop the entry: `$S/review_history.py record <pr> --mode self-review --sha <head SHA from Setup> --note "<n> findings posted, <m> fixed in <short SHA of the last fix commit>"`. With nothing fixed, the note says so. The next self-review then runs on the fix commits' head, which has no entry yet.
6. **Report** once, at the end. Lead with how many findings the review posted and how many were fixed and discarded, then follow feedback mode's report. Ask about re-requesting review only when another reviewer's threads were part of the run.
