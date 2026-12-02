---
name: gh-stack
description: "Manage stacked pull requests using GitHub's `gh stack` CLI extension. Reach for this skill the moment the user mentions stacking in any form — 'stack this on top', 'stacked on top of', 'follow-on PR stacked on', 'stack on top to tidy up', 'layered PRs', 'chained PRs', 'split this into stacked PRs', 'rebase the stack', or 'gh stack'. Do not default to manual `git` + `gh pr create` when the user is describing a stack; `gh stack` handles branch tracking, cascading rebases, force-pushing with lease, and linked-PR creation. Also applies when planning how to split a feature across multiple PRs that build on each other, adopting existing branches into a stack, navigating between related PRs, or syncing a stack after the bottom PR merges."
---

# gh stack — Stacked Pull Requests

`gh stack` is GitHub's official CLI extension for managing stacked PRs — a chain of branches where each PR targets the one below it, ultimately merging into trunk. It automates the tedious parts: branch tracking, cascading rebases, force-pushing with lease, and PR creation with correct base branches.

## Prerequisites

- GitHub CLI (`gh`) v2.0+, authenticated
- Git 2.20+
- The extension: `gh extension install github/gh-stack`
- Optional alias: `gh stack alias` (creates `gs` shortcut in `~/.local/bin/`)

> **Note:** Stacked PRs is currently in private preview. The CLI won't work unless the feature is enabled for the repository. Waitlist: `gh.io/stacksbeta`.

## Core Mental Model

A **stack** is an ordered list of branches. The **bottom** branches from trunk (`main`); the **top** is furthest from trunk. Each branch represents a discrete, reviewable unit of work. Dependencies flow downward — if code in one layer depends on code in another, the dependency must be in the same branch or a lower one.

```
top     ── frontend         (PR #3, targets api-routes)
         ── api-routes       (PR #2, targets auth-layer)
bottom  ── auth-layer        (PR #1, targets main)
         ── main (trunk)
```

Stack metadata lives in `.git/gh-stack` (JSON, untracked). The CLI enables `git rerere` automatically to remember conflict resolutions.

## Commands Reference

### Starting a Stack

```bash
# Interactive — prompts for branch names
gh stack init

# Explicit branch names
gh stack init auth-layer api-routes frontend

# Custom trunk branch
gh stack init --base develop auth-layer

# Auto-numbered with prefix (creates feat/01, feat/02, ...)
gh stack init -p feat --numbered

# Adopt existing branches into a stack
gh stack init --adopt branch-a branch-b branch-c
```

Flags: `-b/--base <branch>`, `-a/--adopt`, `-p/--prefix <string>`, `-n/--numbered`

### Adding Layers

Run from the topmost branch in the stack:

```bash
# Create a new empty branch on top
gh stack add api-routes

# Stage all changes + commit + create branch in one shot
gh stack add -Am "Add login endpoint"

# Stage tracked files only + commit + branch
gh stack add -um "Fix auth bug" docs-layer
```

Flags: `-A/--all` (stage all, requires `-m`), `-u/--update` (stage tracked, requires `-m`), `-m/--message <string>`

The `-Am` pattern is the fast path: stage everything, commit, branch — one command.

### Build each new layer in a fresh context (required)

Don't write a new layer's code in the session that built the layer below. That session usually carries hundreds of thousands of tokens of history the new layer doesn't need, and every turn re-reads all of it, so a long stack of follow-on turns multiplies the input tokens spent.

The current session does only the stack mechanics: `gh stack add`, labels, `push`, `submit`. Hand the implementation off:

1. Create the layer (`gh stack add <branch>`) and write a brief to a file: `$CLAUDE_JOB_DIR/tmp/<branch>-brief.md` if that variable is set, otherwise `/tmp/<branch>-brief.md`.
2. The brief stands alone. It holds the worktree path and branch, the PR below it (full URL) and what that PR changes in two or three sentences, the goal of this layer, the ticket key, if any, decisions already made that the code doesn't record, the files to start from, the test command, and what to return (commits made, test results, open questions).
3. Small or well-specified layer: dispatch a fresh `general-purpose` agent with the brief as its prompt. Never use `fork`, which inherits the full context. The agent commits on the layer branch and does not push, submit, or touch other layers. Don't touch that worktree while it runs.
4. Large layer, or one that needs back-and-forth with the user (design choices, review rounds): don't implement it here. Give the user the command to start a new session instead: `cd <worktree> && claude "Read <brief path> and implement it."`
5. When the work comes back, run the stack mechanics here: apply the overlay's rules, if it exists, then `gh stack push` or `submit`.

Only a trivial layer (a rename, a one-file tidy-up, a handful of tool calls) stays inline.

### Navigation

```bash
gh stack up [n]       # Move n layers toward top (default 1)
gh stack down [n]     # Move n layers toward trunk (default 1)
gh stack top          # Jump to topmost branch
gh stack bottom       # Jump to bottom branch
```

Navigation clamps to bounds — `up` from top is a no-op. From trunk, `up` goes to the first layer.

### Pushing and Submitting PRs

```bash
# Push all branches (force-with-lease, atomic)
gh stack push

# Push + create/update PRs + link them as a stack on GitHub
gh stack submit

# Skip interactive title prompts
gh stack submit --auto

# Create PRs as drafts
gh stack submit --draft

# Specify remote
gh stack push --remote origin
```

`push` is lightweight — just pushes branches. `submit` does everything: push, create PRs with correct base branches, and link them into a GitHub Stack.

### CI and local rules

If `~/.claude/overlays/gh-stack.md` exists, read it before submitting or pushing a stack. It holds the local CI-label and PR-board rules, and they win over this file.

### Rebasing

When you make changes to a lower branch, rebase cascades the changes upward:

```bash
# Rebase entire stack (fetch + cascade)
gh stack rebase

# Rebase only toward trunk
gh stack rebase --downstack

# Rebase only toward top
gh stack rebase --upstack
```

**Conflict resolution:**
```bash
# Resolve conflicts in files, then:
git add <resolved-files>
gh stack rebase --continue

# Or abort and restore all branches to pre-rebase state:
gh stack rebase --abort
```

The rebase detects squash-merges and safely replays your unique commits on top of the squashed base.

### Syncing After Merges

When a bottom PR merges on GitHub:

```bash
gh stack sync
```

This single command: fetches, fast-forwards trunk, rebases remaining branches, pushes, and syncs PR state. If conflicts arise, it restores original state and tells you to run `gh stack rebase` to resolve interactively.

### Viewing Status

```bash
gh stack view              # Full view: branches, PR links, statuses, recent commits
gh stack view --short      # Compact: branch names only
gh stack view --json       # Machine-readable JSON output
```

### Cleanup

```bash
# Remove stack from GitHub and local tracking
gh stack unstack

# Remove only local tracking, keep remote stack
gh stack unstack --local

# Delete stack entirely
gh stack delete
```

### Checking Out a Remote Stack

```bash
gh stack checkout 42              # By PR number
gh stack checkout feature-auth    # By branch name
gh stack checkout                 # Interactive picker
```

## Common Workflows

### Standard: Init, Build, Submit

```bash
gh stack init auth-layer
# ... write auth code, commit ...
gh stack add api-routes
# ... write API code, commit ...
gh stack add frontend
# ... write frontend code, commit ...
gh stack submit
```

### Fast Path: Prefix + Numbered + Inline Commits

```bash
gh stack init -p feat --numbered          # Creates feat/01
gh stack add -Am "Auth middleware"         # Commits to feat/01, creates feat/02
gh stack add -Am "API routes"             # Commits to feat/02, creates feat/03
gh stack add -Am "Frontend components"    # Commits to feat/03, creates feat/04
gh stack submit --auto
```

### Responding to Review Feedback

```bash
gh stack bottom                    # Navigate to the branch that needs changes
# ... make fixes, commit ...
gh stack rebase                    # Cascade changes upward through the stack
gh stack push                      # Update remote branches
```

### Mid-Stack Edits

```bash
gh stack down 2                    # Navigate to the branch that needs work
# ... make changes, commit ...
gh stack rebase --upstack          # Rebase only the branches above
gh stack top                       # Return to where you were working
```

### Post-Merge Sync

```bash
# After bottom PR merges on GitHub:
gh stack sync                      # Fetch, rebase, push, sync PR state
```

### Fork-based Workflows (OSS contributions)

When contributing to a repo you don't have push access to, you open PRs from your fork against upstream. `gh stack submit` has a limitation here: GitHub requires a PR's base branch to exist on the repo where the PR lives, so the second PR in the stack can't target the first PR's branch on upstream (you can't push that branch there). You'll see an error like `Head sha can't be blank, Base sha can't be blank, No commits between <base> and <head>`.

Workarounds:

- **Target trunk for the follow-up**: open the upper PR against `master`/`main` with a note linking to the lower PR. `gh stack push --remote <fork>` still pushes both branches and `gh stack rebase` / `gh stack sync` still cascade local changes. Just create the second GitHub PR by hand:
  ```bash
  gh stack push --remote <fork>
  gh pr create --base master --head <your-user>:<upper-branch> \
    --title "..." --body "Stacked on #<lower-PR> — merge that one first."
  ```
  After the lower PR merges, `gh stack sync` rebases the upper branch onto master so it's ready to merge.

- **Wait to stack**: if the lower PR is close to merging, it's often simpler to wait, then rebase and open the follow-up as a regular PR.

Either way, the local stack metadata still works for navigation, rebasing, and syncing — it's only `gh stack submit`'s PR creation that hits the cross-repo wall.

### Restructuring a Stack

If you need to reorder or remove branches:

```bash
gh stack unstack                              # Dissolve current stack
git branch -D unwanted-branch                 # Remove branches as needed
git branch -m old-name new-name               # Rename as needed
gh stack init --adopt branch-a branch-c       # Recreate in new order
gh stack submit                               # Existing PRs auto-re-associate
```

## Stack Design Guidance

When planning how to split work across a stack:

- **Foundational changes go at the bottom**: data models, schemas, shared types, config changes. These are the layers everything else depends on.
- **Dependent code goes higher**: API routes above models, UI above API routes, tests can go at any layer alongside the code they test.
- **Create a new branch when**: you switch concerns (backend vs frontend), change reviewer audiences, the current branch is getting too large, or you're moving from implementation to tests/docs.
- **Keep stacks cohesive**: all branches should serve one feature or project. Unrelated work goes in separate stacks.
- **Each branch should be independently reviewable**: a reviewer looking at one PR should understand its changes without needing to read the full stack.

## Merge Behavior

- PRs merge from the bottom up. The GitHub UI enforces this.
- All three merge methods work: merge commit, squash, rebase.
- After a bottom PR merges, remaining branches auto-rebase so the next PR targets trunk.
- You can merge multiple bottom PRs at once if they all have passing CI and approvals.
- Branch protection rules are evaluated against the stack's ultimate target (trunk), not the immediate base branch.

## Exit Codes

| Code | Meaning |
|------|---------|
| 0 | Success |
| 1 | Generic error |
| 2 | Stack not found |
| 3 | Rebase conflict |
| 4 | GitHub API failure |
| 5 | Invalid arguments |
| 6 | Disambiguation required |
| 7 | Rebase already in progress |
| 8 | Stack locked by another process |

## Troubleshooting

- **"Stack not found" (exit 2):** You're not on a branch that belongs to a stack. Use `gh stack checkout` to find and check out a stack, or `gh stack init` to start one.
- **Rebase conflicts (exit 3):** Resolve conflicts in the files, `git add` them, then `gh stack rebase --continue`. Or `gh stack rebase --abort` to undo everything.
- **Locked stack (exit 8):** Another `gh stack` process is running. Wait for it to finish, or check for orphaned lock files in `.git/gh-stack`.
- **sync fails with conflicts:** `sync` restores original state automatically. Run `gh stack rebase` manually to resolve.
