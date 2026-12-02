# GO.md

Conventions for writing Go. Loaded on demand from CLAUDE.md when working with Go.

This file holds only what is expensive to fix after the code is written. Formatting, comment style, and idiom rules are enforced afterward by the `caseydavenport:standards-review` skill (a diff-scoped linter plus a review checklist), so they are deliberately not repeated here. Names are the exception: the reviewer agent skips diffs under 200 lines, and a bad name spreads into tests, docs and the PR body before anyone reads it.

## Names

- Name a type for what the value is, and a function or method for what it does, in words a reader of the call site understands cold. `nodeFilter` with a `keeps(pool)` method reads at the call site; `poolNode` with `relatesTo(pool)` does not.
- Never build a name by jamming together the nouns that happen to be nearby (`poolNode`, `nodeWork`, `blockPools`). If two nouns are needed, the name says how they relate: `poolByBlock`, `nodeBAndItsPools`.
- This holds for test helpers and fixtures too: `poolWithSelector`, not `selectorPool`.
- Before committing, read each name you added aloud as a phrase. If it doesn't say what the thing is or does, rename it then.

## Before handing off

- Run `standards-lint --repo <worktree>` and fix its errors. It ships in this plugin's `bin/`, which Claude Code puts on PATH. Leave warnings and suggestions for the reviewer pass. You don't need to read its rules in advance; the output says what to change.

## Design

- Derive answers from existing state. Don't add a tracking field the struct can already answer; two fields always updated together means neither should exist.
- Give every exported function, method and type a doc comment, and most unexported functions too. Say what it does, what it is for and what a caller needs to know, up to 5 sentences; a one-liner that restates the name is not a doc comment.
- Never write an inline struct or interface type. Every data shape gets a named type at package level, including JSON unmarshal targets and test tables, and every interface gets a named type too, including single-method ones used in a parameter or type assertion. Break nested levels out into their own types.
- Use what already exists: upstream k8s libraries over hand-rolled logic, `ptr.To` from `k8s.io/utils/ptr`, and the API package's exported constants over inline literals.
- Handle every error return, including cleanup, teardown, and cache lookups; at minimum log it. Wrap with `%w`, and match sentinels with `errors.Is`.
- Use two-value type assertions (`v, ok := x.(T)`) and handle the `!ok` case.
- Wrap a mutex and the state it guards in a small named type whose methods take the lock, so callers never see the mutex. A check that must run under the same lock goes in as a function argument.
- When a struct or constructor starts collecting passthrough fields, switch to an options struct, or functional options in `options.go`.

## Tests

- Pair each positive test with a negative case that fails without the specific mechanism, so the positive case can't pass for the wrong reason.
- Test through the public interface. No asserting a constant equals its literal, no reading source files, and no mocks so thorough the test can't fail.
- Back a performance change with a benchmark comparing old and new before pushing it.
- Give every HTTP API handler backend a `bench_test.go` with one benchmark per handler method at realistic data scale, using `b.ReportAllocs()` and `for b.Loop()`.
