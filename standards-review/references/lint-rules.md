# Lint rules

What `scripts/lint.py` enforces, by rule ID. Errors must be fixed and make the runner exit 1. Warnings get fixed unless the code has a reason the rule doesn't fit, which the report states. Suggestions are heuristics to weigh. `--strict` makes warnings exit 1 too. The tool decides errors, so the reviewer fixes them without judging them again; a warning is the one place it decides whether the rule fits. A rule that belongs in this table but has no row is a gap: add it to `gostd` rather than to the checklist.

| Rule | Source | Severity | Enforces |
|---|---|---|---|
| `gofumpt` | gofumpt | error | gofumpt-clean, including its blank-line, composite-literal, and octal rules |
| `go.line-length` | gostd | error | Past 180 chars (tabs count 1), fully expand |
| `go.half-split` | gostd | error | A call or signature that wraps with items sharing a line. Hugging a trailing func or composite literal is fine, as is `append(x,` with the rest one per line (calls only) |
| `go.fits-one-line` | gostd | warning | A split call, signature, or logrus chain that fits in 180 chars (tabs count 4) |
| `go.map-split` | gostd | warning | Map literals with more than one entry go one per line |
| `go.elem-same-line` | gostd | warning | No `}, {` between multi-line elements |
| `go.imports` | gostd | warning | Three groups, stdlib, third-party, internal (the file's module path), in that order |
| `go.naming` | gostd | warning | Declared names use MixedCaps with consistent initialisms (`userID`, `parseURL`, `HTTPServer`), no underscores; test entry points exempt |
| `go.short-name` | gostd | warning | A 1-2 letter local (except `ok`, `id`, `wg`, `mu`, loop and type-switch vars) whose last use is more than 15 lines past its declaration |
| `go.placeholder-type-name` | gostd | warning | A multi-word type name ending in `Entry`, `Detail`, `Details`, `Item`, `Info`, `Data` or `Wrapper` (`nodeEntry`, `NodeDetail`); checklist N7 judges the rest of the name |
| `go.count-name` | gostd | warning | A map of int values is named as counts (`numAllocationsByNode`), not as the things counted |
| `go.success-return-first` | gostd | warning | A function body returns early on `err == nil` and handles the error after |
| `go.ginkgo-suite-hook` | gostd | error | `BeforeSuite`/`AfterSuite` inside a container; ginkgo v2 rejects it at runtime |
| `comment.cel-empty-string` | gostd | error | An `XValidation` rule compares to `''`; use `size(self.x) == 0`, since goimports rewrites the quotes |
| `path.generated` | lint.py | error | A change edits a generated or transient path (`hack/test/kind/infra/operator/`, `*_versioned_docs/`, plus any the overlay adds) |
| `path.deleted-chart-crd` | lint.py | error | A change deletes `charts/**/crds/*.yaml`; helm would uninstall the CRD and its resources on upgrade |
| `path.semaphore-brace` | lint.py | error | A `.semaphore` list item with `\|\| {`, which YAML parses as a map |
| `go.receiver` | gostd | warning | Receivers are 1-2 letters (or `idx`) and consistent across the package |
| `go.errorf-wrap` | gostd | error | `fmt.Errorf` wraps errors with `%w` |
| `go.error-string` | gostd | warning | Error strings start lowercase |
| `go.error-compare` | gostd | error | `err == ErrX` or `io.EOF` becomes `errors.Is` |
| `go.logrus-witherror` | gostd | error | Errors go through `WithError(err)`, not the message or `WithField("error", ...)` |
| `go.logrus-alias` | gostd | warning | `logrus` is imported unaliased |
| `go.type-assert` | gostd | error | Two-value type assertions only |
| `go.anon-struct` | gostd | error | No inline struct types anywhere: test tables, vars, fields, parameters, JSON targets. `struct{}` is exempt |
| `go.anon-interface` | gostd | error | No inline interface types anywhere: parameters, type assertions, fields, constraints. `interface{}` is exempt (use `any`) |
| `go.multi-field` | gostd | warning | One struct field per line |
| `go.embedded-first` | gostd | warning | Embedded fields at the top of the struct |
| `go.loopvar-copy` | gostd | warning | No `x := x` loop variable copies, and no first-statement `y := x` alias when `x` isn't used again |
| `go.ptr-helper` | gostd | warning | `ptr.To`, not a pointer helper or `func() *T { ... }()` |
| `go.var-define` | gostd | warning | `:=` for locals with an initializer |
| `go.named-return` | gostd | warning | No named returns |
| `go.one-line-func` | gostd | warning | Function bodies go on their own lines |
| `go.doc-missing` | gostd | error | Exported functions, methods and types have a doc comment (test entry points exempt). A doc comment written only to clear this rule must still pass C7; when nothing outside the package uses the name, unexport it instead (A2) |
| `go.doc-name` | gostd | warning | Exported doc comments start with the name (test entry points exempt) |
| `go.gomega-dot` | gostd | warning | Tests dot-import gomega |
| `comment.separator` | gostd | warning | No decorative separator comments |
| `comment.change-words` | gostd | warning | No "now", "no longer", or history-sense "used to" |
| `comment.todo` | gostd | warning | `TODO(PROJ-123):` or a personal follow-up marker like `TODO: ALEX:` |
| `comment.dash` | gostd | warning | No emdashes or ` -- ` in comments |
| `comment.repeated` | gostd | warning | A caveat phrase (`without`, `unless`, `until`, `once`, `when`, `if` and the like, plus two content words, such as "without Calico IPAM") that 4 or more non-test comments in the package repeat. Checklist C2 decides which copy stays |
| `code.home-path` | gostd | error | No paths under the home directory of whoever runs the linter |
| `copyright` | gostd | error | Tigera header ends in the current year; new files get one when their neighbors have one. The rule only fires in files that already carry a Tigera copyright header, so it is inert elsewhere |
| `comment.6.1` | casey_lint | error | Comments are 1-3 sentences, 35 words max (doc comments on a func, type, def or class: 5 sentences, 80 words), in Go and in `#` comments of changed YAML, shell, Python, Makefiles, and Dockerfiles. Per-parameter bullet lines in a godoc don't count |
| `comment.6.4` | casey_lint | error | No trailing comments, no `/* */` in Go |
| `comment.6.7` | casey_lint | error | Blank line before a comment that follows code |
| `comment.4.11` | casey_lint | warning | American spelling in comment text (`initialize`, `behavior`, `canceled`), in Go and in `#` comments of changed scripts and YAML. Code is not scanned, so an existing British identifier like `Normalise()` keeps its name |
| `6.8` | casey_lint | hook only | Half-split calls, reported only by the per-edit comment hook; the runner uses `go.half-split` instead |
| `errcheck` | golangci-lint | error | No unchecked or blank-assigned error returns |
| `errorlint` | golangci-lint | error | `%w`, `errors.Is`, and `errors.As` where the types say it's an error |

## Known gaps

- `REPO_EXEMPTIONS` in `lint.py` turns rules off per repo, and `GENERATED_PATHS` names generated directories. Add an entry there when a public repo's CLAUDE.md relaxes a rule; private repos go in `~/.claude/overlays/standards-review/lint.json`, as `{"repo_exemptions": {"<origin substring>": ["<rule>"]}, "generated_paths": [["<path marker>", "<message>"]]}`.

- When the repo's `go.mod` wants a newer Go than the local one, the runner builds gostd and its pinned golangci-lint with that toolchain and caches them under `~/.cache/standards-review`. The first build needs network and takes a few minutes; if it fails, the runner falls back to the local tools and prints a note.
- The runner pins golangci-lint v2.14.0, since v2.12.2 (and possibly later releases before it) bundles an x/tools that loses generic methods from export data. If a future syntax change breaks type checking again, the runner turns the `typecheck` errors into a note and errcheck coverage for those files falls to checklist item D4.
- `go.logrus-witherror` spots logrus chains by name (`logrus`, `log*`, `*logger`), not by type.
- Only `//` comments get the gostd comment checks.
