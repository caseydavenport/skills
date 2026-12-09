# PR body contract

A PR body has two readers. The reviewer skims it once before opening the diff, and stops reading when it stops being useful. A future agent session reads the raw body when it picks the PR up again, touches the same code, or chases a regression back to it, and it wants every decision that isn't visible in the diff. The body serves both by splitting them: a short reviewer section on top, and a collapsed agent context block at the bottom.

## Order

1. **Justification.** One paragraph, 1-3 sentences.
2. **Breakdown.** One bullet per piece of work, ending with **Testing.**
3. **Links.** `Fixes #N`, `Related: [PROJ-N](<jira_url>PROJ-N)` (`jira_url` from prefs), each on its own line.
4. **Template.** Release note, AI assistance, and the responsibility line, filled in per `template-and-labels.md`, with the template's `<!-- -->` guidance comments deleted.
5. **Agent context.** A `<details>` block, last in the body. The only thing after it is the attribution line Claude Code appends from `attribution.pr` in `~/.claude/settings.json`.

No `## Summary`, `## Description`, or `## Test plan` header. The justification opens the body.

## Justification

Why this PR should exist, in at most three sentences. A reviewer who reads only this paragraph knows what problem is solved and what the PR does about it.

- **Bug fix.** The symptom a user or developer sees, then the cause in a clause. "This PR fixes benign BIRD warnings that appear when both IPIP and VXLAN pools exist. Confd rendered one filter per pool, so a shared CIDR produced duplicate filters."
- **Feature.** The capability and who needs it. "Tier names now have to be a DNS label, since policy lookup by tier goes through a label value and a dotted name doesn't fit."
- **Refactor or cleanup.** What it unblocks or what cost it removes, never "cleans up X".
- **Follow-on or part of a series.** Name the parent work in the first sentence, with a link.

Describe behavior in domain terms. A function, struct, or variable name never appears here; CRD field names, config keys, and product names are fine.

## Breakdown

One bullet per piece of work a reviewer would look at separately: a behavior change, an API or CRD change, a migration, a refactor the change depends on, docs, tests. Each bullet opens with a bold label naming the piece, followed by one or two full sentences:

```markdown
- **Filter rendering.** Confd now de-duplicates filters by CIDR before rendering the BIRD template.
- **Upgrade path.** Existing pools keep their filters until the next resync, which rewrites them without a restart.
- **Testing.** A new confd template test covers an IPIP and a VXLAN pool sharing a CIDR.
```

- Order the pieces the way a reviewer should read the diff, with **Testing.** last.
- A mechanical change the reviewer will see in the diff (renames, extracted constants, moved files) gets one short bullet, so it doesn't surprise them. Its details go in the agent context block.
- **Testing.** says what covers the change: new or changed tests, and which existing suites exercise it. When something is untested, say so and why.
- A PR spanning several components groups its bullets under `### Component` headings. A table fits when three or more pieces are compared on the same attributes, like a set of new validation rules by resource.
- Each bullet stays under about 60 words, and the whole reviewer section, justification included, under about 300.

## What goes where

| Reviewer section | Agent context block |
|---|---|
| What changed, in domain terms | Function, type, and file names |
| The chosen approach, in one clause | Why it was chosen, and what was rejected |
| What tests cover it | Commands run and their results |
| Known limits a reviewer must judge | Gotchas found along the way, follow-ups, open questions |

Investigation narrative, alternatives considered, and answers to questions nobody asked go in the agent context block. They are useful later and noise to the reviewer now.

## Agent context block

```markdown
<details>
<summary>Agent context</summary>

**Decisions**

- Re-dirty failed nodes after syncComplete() rather than retrying inline, so one stuck node can't stall the pass.

**Rejected alternatives**

- Raising the GC worker count (#10333): more throughput, but the ordering bug between tunnel IP GC and affinity release remains.

**Constraints and gotchas**

- ReleaseHostAffinities fails while a block still holds tunnel IPs; the GC pass must run first.

**Verification**

- `go test ./kube-controllers/pkg/controllers/node/...` passes; the scale-down FV ran 20 times without a stall.

**Code map**

- kube-controllers/pkg/controllers/node/ipam.go: syncIPAM, releaseNodes.

**Follow-ups**

- None.

</details>
```

- The summary text is exactly `Agent context`, and a blank line follows `</summary>` and precedes `</details>`, or GitHub renders the markdown inside as plain text.
- **Code map** lists each changed file that matters, then the functions or types in it, each with a few words on its role in the change.
- **Verification** holds only commands the caller says were run. When the context file records none, drop the heading rather than guessing.
- Leave the block out entirely where the repo's prefs say `agent_context = "never"`, which is the default for other people's projects.
- Include only the headings that have content. A trivial PR (typo, version bump, regenerated files) can drop the block entirely.
- Write for a reader with no session history: full sentences, exact identifiers and paths, PR and issue links. State facts, not the story of finding them: "the Felix side and the KDD backend were ruled out" goes under **Constraints and gotchas**, and how the bug reproduces goes under **Verification**, but not the order things were tried or how long it took.
- A review round that changes the approach adds a **Review changes** heading saying what changed and why.
- **Review history** is the last heading in the block, one line per review-mode run: `- <short SHA> <mode>, <date>: <note>`. `scripts/review_history.py` writes it, and the review modes read it to avoid reviewing the same commit twice. Never write, reword or reorder these lines; a body update carries the section over byte-for-byte.
- The block is collapsed, not secret. Everyone can expand it, so the same rules apply as anywhere in the body: no customer names, no credentials, and no links to private repos from a public one.
- Never put a ` ```release-note ` fence inside it; the release-note generator reads every fence in the body.

## Full example

````markdown
This PR fixes the IPAM GC controller freezing during rapid node scale-down. A failed host affinity release aborted the whole sync, so dirty nodes piled up and each pass got slower until the controller stopped making progress.

- **Partial failure handling.** Releasing a node's affinities can now fail without aborting the sync; the controller marks that node for retry and continues.
- **Sync completion.** Every pass now completes, so progress made on other nodes is kept even when some fail.
- **Testing.** New unit tests cover a release failure mid-sync and the retry on the next pass.

Fixes #8643
Related: [PROJ-12345](https://example.atlassian.net/browse/PROJ-12345)

**Release note:**
```release-note
Fixes the IPAM garbage collector stalling when many nodes are removed at once.
```

**AI assistance:** Claude Code (Claude Opus 5.5) wrote the fix and tests; I reviewed every change.

By opening this PR you take responsibility for every line in it, and you agree to explain the change yourself during review rather than routing review comments back through an agent. See [AI_POLICY.md](../AI_POLICY.md).

<details>
<summary>Agent context</summary>

**Decisions**

- releaseNodes() returns the failed nodes instead of an error, and syncIPAM() re-dirties them after syncComplete().

**Rejected alternatives**

- More GC workers (#10333) raised throughput but left the ordering bug in place.

**Code map**

- kube-controllers/pkg/controllers/node/ipam.go: syncIPAM, releaseNodes, syncComplete.

</details>
````
