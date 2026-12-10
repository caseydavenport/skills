---
name: design-review
description: Review someone else's design doc or design PR (in any repo) for a simpler architecture, adversarially, with blind alternative architectures, verified critic findings and a judge report; then grill the user on the design until both understand it, and turn the results into pending PR comments reconciled with every existing thread. Use for "review this design", "review designs PR <N>", "simplify this architecture", "what are the alternatives to <design>", "grill me on this design", "help me understand this design", "turn this into pending comments on the design PR". Not for writing your own design and not for code PRs (caseydavenport:pr review mode).
---

# design-review

Three modes, usually run in this order. The user may ask for any one alone.

| Mode | Produces | When |
|---|---|---|
| **review** | A judge's report with alternatives, simplifications and correctness risks | The default for "review this design" |
| **grill** | A shared understanding of the design, its limits and the user's positions, written to a file | "Grill me", "help me understand it", or after a review |
| **ask** | New comments, replies on existing threads, and edits to the user's pending comments, reconciled against every existing thread and left in their pending review | After a review or grill, when the user picks what to send |

`/code-review` is the wrong tool for a design: it hunts for bugs in a diff and never proposes another architecture.

Paths: `$S` is `${CLAUDE_SKILL_DIR}/scripts`. `$T` is scratch: `$CLAUDE_JOB_DIR/tmp` in a background job, otherwise `/tmp/design-review-<slug>`. `$OUT` is `~/designs/<slug>-review/` unless the user names another directory, where `<slug>` is the design's ticket or folder name in lowercase (e.g. `abc-123-pr45`). Everything the user keeps goes in `$OUT`.

## Review mode

Invoking this skill is the user's opt-in to the multi-agent Workflow below. It runs eight agents; on a large multi-cluster design it took about 16 minutes and 1.5M subagent tokens. Say so in one line when you launch it.

1. **Fetch the design without touching any checkout.** For a PR: `gh pr view <N> --repo <repo> --json title,author,headRefName,files,body` to find the folder, then in the repo's checkout `git fetch origin pull/<N>/head`, `git rev-parse FETCH_HEAD`, and `git archive <sha> <folder> | tar -x -C $T/pr`. Record the SHA; every citation is against it. For a local folder, copy it into `$T/pr`.

2. **Write the requirements-only brief** at `$T/brief.md`. The architects read only this, so it decides whether their alternatives are real or variations of the proposal. Take the requirements, scope and non-goals, and the background facts the design verified about external systems. Leave out the solution overview, the sub-design index and the glossary. Then grep the brief for every noun the proposal coins (its CRDs, roles, fields, sub-design names) and rewrite each hit until none remain; a heading like "Widget Sync Protocol" becomes "how widgets sync".

3. **Ground the agents in code.** Write a `codeContext` paragraph naming the local checkouts that hold the code the design changes, and the subsystems to grep, for example the monorepo checkouts that hold the components the design touches. List what architects must not read in `forbidden`: the design folder in `$T`, the design's branch, and any notes repo the author links as supporting material.

4. **Launch the Workflow** with `scriptPath: "$S/review-workflow.js"` (expanded to the absolute path) and `args`:

   ```json
   {"title": "<owner/repo> PR <N> (author <name>): <one line on what the design does>",
    "brief": "<$T>/brief.md",
    "designDir": "<$T>/pr/<folder>",
    "codeContext": "Code you may read to ground claims (read-only): ...",
    "forbidden": "anything under <$T>/pr, the design's branch, or the author's notes repo"}
   ```

   The default lenses are three architects (minimal shared state, single authority, reuse what ships) and two critics (simplification, distributed-systems correctness), each critic followed by an adversarial verifier. They fit a control-plane or multi-cluster design. For another kind of design, pass `architects` and `critics` arrays of `{key, angle}` and `{key, focus}` that name that design's real tensions, and keep the total under ten agents.

5. **Collect** from the task's output file. The return value is under `.result` with `report`, `alternatives` and `findings`; save them to `$OUT/report.md`, `$OUT/alternatives.json` and `$OUT/findings.json` with `jq`. Then print the verdict distribution with `jq -r '.[] | "\(.critic) \(.verdict) \(.impact) | \(.title)"'`. Findings marked `unverified` mean a verifier returned nothing for them; read the run's `journal.jsonl` before trusting the report.

6. **Check what the headline rests on.** Read the code behind every claim in the report's Verdict and its top correctness risks yourself, and link each at a commit SHA that is on GitHub. For each item in "Unverified preconditions" that could change the verdict, dispatch a background agent to settle it from source (a shallow clone of the upstream project at the exact version, into `$T`), and correct your reply when it comes back. In one run the judge said an upstream precondition might break every design; the check showed it held.

7. **Report** with the verdict as the headline. Then cover the recommended architecture as a numbered flow, what it deletes, and what it costs. Follow with the confirmed correctness risks, and say which claims you read yourself. The next step offers grill mode, ask mode, or both.

## Grill mode

Read [references/grill.md](references/grill.md) before the first round. It holds the design-tree order, the selector format, how facts get found, and the decisions file.

## Ask mode

The user floats an alternative architecture as a question, never as a recommendation: they ask the author to add a "why not this model" entry to the design's alternatives, listing the trade-offs to weigh and leaving room for a reason they missed. Suggested changes and open questions follow the same tone.

The user's comments land in their pending review next to other reviewers' threads and their own earlier ones. A comment that repeats a settled thread, or contradicts their own pending one, costs them credibility, so reconcile every item before drafting.

1. **Pick the items** with the user. They come from the report, or from the "Questions for the author" and "Changes to suggest" sections of `$OUT/grilling-decisions.md`.
2. **Load the review state.** Run `${CLAUDE_PLUGIN_ROOT}/pr/scripts/pr_state.py <owner/repo#N> > $T/state.json`. It returns every thread with its replies and its resolved and outdated flags, plus the user's pending review and its threads.
   - Write a digest with `jq`, one block per thread: id, author, open, resolved or outdated, path:line, the first comment, and the replies. Read the whole digest, including the author's replies, because they often say a point was fixed in a later commit.
   - Check the PR head against the SHA the review ran on, with `gh pr view <N> --json headRefOid,commits`. If it moved, re-anchor against the new head.
   - Note any pending comment whose original commit is older than the head. It may already be addressed.
3. **Decide one action per item:**
   - **Covered:** a thread already raised it and the author's reply settles it. Drop the item and list it in the plan.
   - **Reply:** the item builds on an existing thread, whoever started it. Examples are an author's reply that missed a case, or another reviewer's point that the user's finding extends, confirms with evidence, or changes. Reply on that thread so the discussion stays in one place.
   - **Edit:** the user's pending review already makes the point, a weaker version of it, or one whose premise a new finding changes. Keep their text and sharpen it.
   - **New:** a comment anchored inline on the line it challenges. A "why not" question anchors on the principle or rationale line the alternative contradicts. A correctness point anchors on the rule that breaks.

   Also list the user's own open threads that a decision in this session has settled, so they can resolve them.
4. **Write a facts file** at `$OUT/comment-facts.md` with one entry per block. Each entry holds the header (`path:line`, `REPLY PRRT_...` or `EDIT PRRC_...`), the facts, the user's position, and for an edit the comment's current text. Keep every file:line in the entry for checking, but mark the one or two the reader must open as "for the comment" and the rest as "evidence only", since the writer copies whatever the facts present as content. Verify each code claim at a commit that is on GitHub before it goes in.
5. **Draft through `caseydavenport:casey-voice-writer`**, one call for the batch. Give it the facts file, the tone above, and an output path in `$OUT`, and tell it to follow the "Code Review Comments" rules in `${CLAUDE_PLUGIN_ROOT}/casey-voice/references/pr-workflow.md`. Never prescribe labels or layout, and never point it at the user's earlier comments as a style model, because a label or habit from an earlier round gets copied forward. Ask it for the block format in `${CLAUDE_PLUGIN_ROOT}/pr/scripts/draft_to_json.py`'s docstring, and to run that script so each block is linted.
6. **Check every citation** in the draft against the files in `$T/pr`. The writer copies line numbers from the facts file, so a wrong one there lands in the comment.
7. **Show the user the plan and the draft, and wait for their go-ahead.** The plan is a table of item, action, and anchor or thread, followed by the covered items and the threads they can resolve. Public repos never link private ones; summarize inline instead.
8. **Post** with `${CLAUDE_PLUGIN_ROOT}/pr/scripts/post_review.py <pr> <json>`. It adds new comments, replies and edits to the user's pending review, and never submits it.
