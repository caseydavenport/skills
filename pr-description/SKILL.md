---
name: pr-description
description: Use when opening a pull request, rewriting or updating an existing PR's body or title after new pushes or review rounds, setting PR labels or release notes, or checking whether a PR description is any good, in any repo the user opens PRs in.
---

# PR descriptions

A PR body serves a human reviewer and a future agent. The reviewer gets a short justification and a structured breakdown they can read in under a minute. The agent gets a collapsed `<details>` block at the end holding the decisions, rejected alternatives, and code map that the diff doesn't show.

This skill owns the workflow. The `caseydavenport:casey-voice-writer` agent drafts the text from `references/body.md` and `references/template-and-labels.md`, and `scripts/pr_lint.py` checks it. Don't load those references in the main session; the writer reads them.

## Creating a PR

1. **Write the context file.** Only this session knows why the code looks the way it does, and the writer starts with none of it. Write `$CLAUDE_JOB_DIR/tmp/pr-context.md` (or `/tmp/pr-context-<branch>.md` outside a job) with these headings, skipping any that are empty:
   - **Problem**: what was broken or missing, and who sees it.
   - **Decisions**: each design choice and why.
   - **Rejected alternatives**: what was tried or considered, and why it lost.
   - **Constraints and gotchas**: what someone touching this code next must know.
   - **Verification**: commands run and their results.
   - **Follow-ups**: known gaps, deferred work, open questions.
   - **Facts**: repo, base branch, JIRA key, linked issues, whether the change is user-visible, and the session's model name for the AI assistance field.
2. **Dispatch `caseydavenport:casey-voice-writer`** with artifact type "PR description", the repo path and `<base>..HEAD` range, the context file, and an output path. It returns the draft, the labels it chose, and its open questions.
3. **Lint it** and fix every error. Read each warning and either fix it or decide the text is right as written:

   ```bash
   uv run --python 3.12 ${CLAUDE_SKILL_DIR}/scripts/pr_lint.py <draft> --repo <owner/name> --labels <a,b>
   ```

4. **Settle open questions.** Answer them from the repo or the session, and ask the user only for what neither holds (usually whether a change is user-visible, when that's a judgment call).
5. **Open it** with labels in the same call, since a repo's label bot may overwrite labels added afterwards: `gh pr create --title "<title>" --body-file <draft> --label <a> --label <b>`, plus `--draft` if the user asked for a draft.
6. **Lint the live PR** with `pr_lint.py --pr <url>`. GitHub occasionally rewrites line endings or the template.
7. **Hand off** to whatever ticket and PR-board steps the overlay lists.

If `~/.claude/overlays/pr-description.md` exists, read it before step 1. It holds local label-bot rules and hand-offs, and they win over this file. (`pr_lint.py` separately reads `~/.claude/overlays/pr-description/prefs.toml` for per-repo lint settings.)

## Updating a PR

Update the body whenever pushes change what the PR does, a review round changes the approach, or the PR is picked up again and the body no longer matches the diff. A body that describes an earlier version of the PR misleads both readers.

1. Read the current body and labels: `gh pr view <url> --json body,labels,title`.
2. Write the context file with what changed since the body was written, and why.
3. Dispatch `caseydavenport:casey-voice-writer` with artifact type "PR description update", the current body, the context file, and the new range. The reviewer section is rewritten to describe the PR as it is now, not appended to. The agent context block keeps its earlier decisions and gains a **Review changes** heading for approach changes that came out of review.
4. Lint the draft, then apply it: `gh pr edit <url> --body-file <draft>`. Change labels in the same `gh pr edit` call (`--add-label` and `--remove-label` together), never in a later one.
5. Re-run `pr_lint.py --pr <url>`.

Never rewrite text someone else added to the user's PR body; keep it and work around it.

## Checking a PR

`pr_lint.py --pr <url>` lints a live PR's body against its own labels. Errors break the contract or fail CI; warnings are verbosity and style calls. A clean run means the countable rules pass, not that the justification says why.

## Repo and org preferences

`prefs.toml` holds what differs between repos: whether a release-note block is required, kept as `None`, or absent; the docs-* and release-note-* label pair; the AI assistance field and responsibility line; whether an agent context block is expected, optional, or never wanted; whether the repo is public; and free-text `notes`. Lookup goes `[repo."owner/name"]`, then `[org.owner]`, then `[defaults]`, and `notes` accumulate across all three. The linter applies the settings; the writer follows the notes.

```bash
uv run --python 3.12 ${CLAUDE_SKILL_DIR}/scripts/pr_lint.py --show-prefs <owner/name>
```

Record a preference here whenever the user gives guidance about PRs in one repo or org, without being asked: a setting when the linter can check it, a `notes` entry when it's judgment. Org-wide guidance goes in `[org.<owner>]`. A repo with no entry falls to `[defaults]`, which assume someone else's project: no agent context block, and the repo's own template wins. Add an entry the first time the user opens a PR in a new repo of their own.

## Quick reference

| Part | Rule |
|---|---|
| Justification | 1-3 sentences on why the PR exists; no code identifiers |
| Breakdown | A bullet per piece of work, `- **Label.** One or two sentences.`, ending with **Testing.** |
| Reviewer section | About 300 words at most, sentences under 35 words, no hard wraps |
| Links | `Fixes #N` and `Related: [PROJ-N](<jira_url>PROJ-N)` above the template |
| Template | Every field filled, every `<!-- -->` guidance comment deleted |
| Agent context | `<details><summary>Agent context</summary>`, last in the body except for the attribution line from settings.json, identifiers welcome |
| Labels | Per `prefs.toml`; one `docs-*` and one `release-note-*` in projectcalico/calico, set at creation |
| Release note | Per `prefs.toml`; one sentence per fence, `None` only with `release-note-not-required` |

## Common mistakes

- **Writing the body in the main session.** Text under the user's name goes through `caseydavenport:casey-voice-writer`, which loads the voice rules this session must not carry.
- **Dispatching without a context file.** The writer then only has the diff, so the agent context block ends up restating it and the decisions are lost.
- **Investigation story in the justification.** It moves to the agent context block; the reviewer gets the conclusion.
- **Appending to the reviewer section on update.** Rewrite it so it describes the current PR.
- **Leaving the template's `<!-- -->` comments in.** The linter fails them; delete them.
