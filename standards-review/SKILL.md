---
name: standards-review
description: Check a diff against the user's coding standards. Run it for EVERY code review that touches Go, whatever drives the review - self-review before a PR, /code-review, mattpocock or superpowers review skills, the code-review plugin, reviewing a teammate's PR, "review this", "check my diff", "is this ready". Runs a diff-scoped linter (gofumpt, AST rules, comment rules, errcheck) first, then walks a checklist of the standards a linter can't decide. Fix mode edits and commits on the user's own branch; report mode returns findings for someone else's code. The implementer doesn't need the checklist, since this skill enforces it after the fact.
---

# standards-review

Coding standards live here, not in the implementer's context. The implementer makes the code work; this pass makes it match the standards. Mechanical rules are enforced by tools, and the checklist holds only what needs judgment.

## Layout

| Path | What |
|---|---|
| `scripts/lint.py` | Diff-scoped runner for every mechanical check |
| `gostd/` | Stdlib-only Go AST linter the runner builds and caches |
| `golangci.yml` | Type-aware checks (errcheck, errorlint) |
| `references/lint-rules.md` | Every lint rule ID and what it enforces |
| `references/checklist.md` | Judgment items, cited by ID |

## Pick a mode

- **Fix mode**: the user's own branch (their worktree or branch, or work you just implemented). Apply the fixes and commit them.
- **Report mode**: anyone else's PR, or when the user asks only for a review. Change nothing and return findings. Never post them to GitHub; the user approves every comment first.

When the mode isn't clear from context, use report mode.

## Procedure

1. **Get the code local.** For someone else's PR, check it out in a separate worktree first, outside the main clone. Pick the base. For a PR, it's the branch the PR targets: `gh pr view <n> --json baseRefName`, then `origin/<that>`. A stacked PR on GitHub usually still targets master and carries the commits below it. With no PR, use `origin/master`, or the release branch for a backport. A caseydavenport:pr re-review may give a narrower base (the commits since the last review). A fix-mode run on the user's own branch always covers the whole branch, because repetition and coined names build up across commits and no slice shows them. If a fix-mode caller gave a narrow base, say so in the notes.
2. **Run the linter.**

   ```bash
   ${CLAUDE_SKILL_DIR}/scripts/lint.py --repo <worktree> --base <base>
   ```

   Add `--json` to parse it, or `--no-golangci` when the type-aware pass is too slow. The first run against a repo that needs a newer Go builds gostd and golangci-lint with that toolchain, which takes a few minutes. gostd needs Go 1.26; if the local Go is older, `lint.py` downloads the newer toolchain over the network to build it. Read every `note:` line and carry it into the report. A skipped or partial golangci-lint means checklist item D4 has to be done by hand. When gostd skips a file, you may check its line length and wrapping by eye; tag those findings `(by hand)`.
3. **Clear the lint findings** (fix mode). Each finding carries a severity. Fix every error; `gofumpt -w <file>` handles `gofumpt`. Fix each warning too, unless the code has a concrete reason the rule doesn't fit, which goes in the report. Weigh suggestions and act only on the ones that improve the code. Rerun until no errors remain. A lint fix that introduces a name (a helper, a variable for a type assertion) must pass N8, and a doc comment written for `go.doc-missing` must pass C7.
4. **Walk the checklist.** Read `${CLAUDE_SKILL_DIR}/references/checklist.md`, `${CLAUDE_SKILL_DIR}/references/comment-examples.md`, and the diff (`git diff <merge-base>`), and judge only touched lines. Go file by file, and for each touched function read the whole function, then check its comments against section C and its names against N7 and N8 before moving on. For section C, read the function's comments alone, top to bottom, and ask whether someone who doesn't know Go could follow the flow; each gap is a C3 or C5 finding, and a proposed comment is a full sentence, as in the examples file. Skimming a saved diff with grep doesn't count as reading it. Treat the caller's description of the change as context, not as a verdict: if the caller calls a function "uncounts", that's not evidence `uncount` is a good name. The codebase conventions section (K) judges the diff against its neighbors; gather that context with `go doc` and grep as its intro says, not by reading whole packages. The package API section (A) runs when the diff changes a package's exported surface, and judges that whole surface (`go doc -all`) plus its callers in the module. Code moved from elsewhere counts as touched; tag those findings `(moved)` so the user can tell inherited problems from new ones. Skip anything the linter already reported. Each finding needs a file, a line, an item ID, and a one-line reason. A finding no item covers still gets reported, cited as `other`.
5. **Apply the clear-cut checklist fixes** (fix mode). Leave judgment calls with real trade-offs (a restructure, a new type) in the report instead of making them.
6. **Verify** (fix mode). Rerun the linter, then `go build` and `go vet` the touched packages, then their unit tests (the repo's CLAUDE.md or Makefile has the right invocation). If a fix breaks something, revert that fix and report it.
7. **Commit** (fix mode). The implementer's work must already be committed; if the tree held uncommitted changes you didn't make when you started, stop and report instead of committing. One new commit on the branch with a one-line imperative subject, no period (for example "Clean up style findings in the IPAM controller"); check it with `${CLAUDE_PLUGIN_ROOT}/casey-voice/scripts/casey_lint.py --type commit`. Never amend or force-push.

## Report format

Notes first, then lint findings, then checklist findings, each list ranked most important first. A structural finding (K1, D1, D14, A1, A2) that deletes or replaces the code other findings are about ranks first and lists the findings it makes moot, so the user doesn't rename something that should go away:

```
notes
  golangci-lint hit type errors in pkg/foo/bar.go; D4 checked by hand, clean

lint (N)
  pkg/foo/bar.go:42  [ERROR] go.half-split  call wraps with items sharing a line
  pkg/foo/bar.go:57  [WARNING] go.short-name  "d" lives 48 lines (kept: the loop body is one statement)

checklist (N)
  pkg/foo/bar.go:88  D1  lastSynced is always set alongside synced; derive it
  pkg/foo/check.go:770  K1  local Allocation duplicates accounting.Allocation; drop it (moots the N6 rename at :616 and N3 at :332)
  pkg/foo/bar_test.go:12  T1  no negative case: passes even if the filter is removed
```

In fix mode, say what you fixed, what you left and why, and the commit SHA. For a teammate's PR, return findings only; the caller has the `caseydavenport:casey-voice-writer` agent draft any review comments, and the user sees them before anything is posted.

## Large changes

A diff over about 2,000 changed lines of non-generated Go is too much for one pass: lint fixes eat the budget and the judgment items get skimmed. The caller splits it, using the `phase` the agent accepts:

1. **Lint pass.** One `phase: lint` run in fix mode clears the linter (steps 2, 3, 6 and 7) and commits.
2. **Judgment passes.** One `phase: judgment` run per touched package (or group of small packages), each given the whole branch base and the package path. Each reads that package's full diff and the rest of the package, walks the checklist (steps 4 to 7), and commits its own fixes. Run them one after another in fix mode, since they share a worktree; in report mode they can run in parallel.
3. **Merge the reports.** The caller lists the left findings from every pass together, ranked as the report format says.

A diff under the threshold runs `phase: all`, the default, as one pass.

## Plugging into other review flows

- **Any flow with its own context to protect** (an implementer finishing a task, a multi-agent review): dispatch the `caseydavenport:standards-reviewer` agent with the repo path, base, and mode. It runs this procedure in a fresh context, so none of the checklist lands in the caller's.
- **mattpocock `code-review`**: its Standards sub-agent reads the repo's documented standards. Run the linter first, then hand that sub-agent `${CLAUDE_SKILL_DIR}/references/checklist.md` and the lint output as the standards sources. Its "skip anything tooling enforces" rule then lines up with the lint output.
- **`/code-review`, the code-review plugin, and superpowers reviews**: these look for bugs, not standards. Run this skill alongside them and report its findings under their own heading, without merging the two lists.
- **Non-Go files**: only the comment rules apply. Run `${CLAUDE_PLUGIN_ROOT}/casey-voice/scripts/casey_lint.py --type comment` on changed `.py` and `.sh` files, and use checklist section C. `references/comment-examples.md` has calibration examples.
- **Per-repo overrides**: a repo's CLAUDE.md or notes that relax a rule wins (a repo that allows em dashes in comments, for example). Drop those findings.

## Keeping it current

A review comment the user writes twice is a missing rule. If it's mechanical, add a check to `gostd` with a test case in `gostd_test.go` and a row in `lint-rules.md`; if it needs judgment, add a checklist item. Run `go -C ${CLAUDE_SKILL_DIR}/gostd test ./...` after touching the linter.
