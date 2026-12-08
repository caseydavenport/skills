# review checklist

Extra instructions every review-mode run applies on top of `/code-review` and the standards pass. Add an item whenever a review comment comes up twice. Give each item the next free ID; findings cite it as `[P<n>]`. Items for private repos go in the local overlay, the review section of `~/.claude/overlays/pr.md`, with the same IDs.

## Verify, don't read

- **P1** Build or run what the PR changes to the build when it's feasible locally (Dockerfiles, Makefile targets, scripts). A file that reads fine can still fail to build.
- **P2** Check every factual claim in docs, comments and PR descriptions against the code: paths exist, named functions do what the text says, versions match their source of truth.
- **P13** When a PR says a bug only shows up with a specific dependency version, reproduce it on that version, not only on the repo's pin. Check renamed module paths too (cel-go moved to `cel.dev/cel-go`). On [PR 14458](https://github.com/projectcalico/calico/pull/14458) (peerIP CEL cost fix), the first review said the cost bug didn't reproduce, based on the pinned cel-go v0.30.0. It was real on v0.33.1.

## Scope

- **P3** Drop any finding another reviewer already raised in an open thread.
- **P10** On someone else's PR, post at most one comment per kind of cosmetic standards finding (blank line before a comment, em dashes, short variable names, anonymous test structs, ignored errors in tests, calls split across lines that fit on one, and so on). Put it on the clearest instance, open it with the nit prologue ("This is a nit / personal preference from my standards reviewer, so feel free to ignore: "), and always include a suggestion block, writing one when the standards commit has no hunk for it. When the kind recurs, say it should be applied throughout the PR. One comment per instance proved too nitty, and none at all hid real patterns. Two kinds stay dropped: doc comments on trivial methods such as `Error()`, `Status()` and `RoundTrip()`, and rewrapping an overlong comment line. Findings about naming the API surface, structure or tests aren't cosmetic and get their own comments.
- **P11** On someone else's PR, drop findings that a code comment is over the word or sentence limit. A comment that is wrong or that repeats a doc comment can still be raised.
- **P5** A bug fix needs a test that reproduces the bug, and a feature needs tests that exercise it. Flag "tested manually" or "tests in a follow-up" as a finding.

## Calico repos

- **P6** No `FIt`, `FDescribe` or `FContext` left in the diff.
- **P7** Generated files change together with their sources (CRDs, deepcopy, `manifests/` from `charts/`, `*.pb.go`, `.semaphore/semaphore.yml`).
- **P8** No customer names in code, comments, commit messages or the PR description.

## Library design

- **P9** (The architecture-reviewer agent owns this when `arch_gate.py` fires, which it does for every Go change this item covers. The code-review fork still applies it to other languages.) Flag a change that widens a shared library's surface with shallow pieces, such as a new exported method, Spec field or identity struct that hands callers raw parts (tokens, users, groups, the mode) to assemble themselves. Ask whether an existing method can cover the case, or whether one narrow method can hide the work (for example, returning a ready client rather than the credentials to build one).
