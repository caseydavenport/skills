---
name: benchmark
description: Build a benchmark suite for a component, profile it to find the CPU, memory and allocation hotspots, lay out the ideal fix next to pragmatic ones, and, once the user picks an approach, raise a stacked PR with before and after numbers. Use this whenever the user wants to measure or speed up a service or package ("benchmark the log API", "where does X spend its memory", "why is this so allocation heavy", "find the hotspots in Y", "add benchmarks for the read path", "make this faster and prove it"), when a memory regression or OOM needs numbers rather than guesses, or when an existing benchmark needs extending to more routes. Go-first (testing.B, pprof, benchstat), but the method carries to other languages.
---

# benchmark

Measure a component the way production runs it, find where it spends CPU and memory, decide with the user what to fix, then fix it in a stacked PR that carries its own before and after numbers.

The work has a hard stop in the middle. Phases 1-4 measure and propose. Phase 5 is the user's decision. Only then does phase 6 change product code. A benchmark that measures the wrong thing, or a fix nobody agreed to, costs more than the hours it saved, so each phase ends with a check that it did what it claims.

## Phase 1: Scope

1. Find what exists: `rg -l 'func Benchmark' <component>`, design docs, and the ticket if one is named. Extend an existing harness rather than building a second one.
2. Settle with the user, in one short question if the request doesn't say: which component, which paths (write, read, aggregate, middleware), and what prompted it (a regression, an OOM, a hunch). The prompt decides which case is the base case.
3. Pick the base case per path from production shape, not round numbers: the batch size fluent-bit actually flushes, the page size the UI actually asks for. Every other case changes one dimension from the base, so the suite stays small and each delta has one cause.

## Phase 2: Build the harness

Read `references/harness.md` before writing any code. The short version:

- **Run the real stack in process.** Router, middleware, handlers, backend, and the real client library, built by the same function production calls. If production builds the server inline, extract it into an exported constructor first, as a pure refactor. A harness that assembles its own handler table drifts from production and keeps measuring a shape that no longer exists.
- **Put the fake dependency in a child process.** Re-exec the test binary as the fake (a search backend, a database, an API server), so its allocations never reach the measured process's heap numbers.
- **Two leaves per case.** `mode=time` reports ns/op, B/op, allocs/op and items/s. `mode=held` samples live heap after `runtime.GC()` at fixed points mid-request. Never sample in the time leaf, since the forced GC makes its ns/op meaningless.
- **A smoke mode in CI.** One iteration of each base case, wired into `ut`, so the suite keeps compiling and the wiring keeps matching production.
- **A real-backend mode** for manual runs, selected by one environment variable.

### Check the harness measures production

Before trusting a number, prove each case follows the production code path:

- Trace each case's request through the code to the backend call it ends in. On a service that fronts a search backend, a "deep pagination" case sent an after-key that production turns into a plain offset query, which the real backend rejects. The fake accepted it, so the case measured a request production can't make.
- Run every case once against the real backend, not just the fake. That catches cases the fake answers but production rejects.
- Dry-run the make targets with `make -n` and read the expanded command. On a service that fronts a search backend, `VAR=x $(DOCKER_GO_BUILD)` set the variable only on the `mkdir` that starts the recipe, so smoke mode and real mode silently never reached the container. Target-specific `export VAR = ...` fixes that.
- Look at what seeding or setup counts. A seed step that counts "documents in the time range" also counts what the bulk cases wrote into that range.

## Phase 3: Profile

Read `references/profiling.md` before running anything. The short version:

1. Profile each base case on its own, `mode=time` only, so profiles don't blend.
2. Take CPU and memory profiles in **separate runs**. A memory profile at a low sampling rate records a stack per sampled allocation, and on a service that fronts a search backend that added 28% of CPU as `runtime.mProf_Malloc` stack walking.
3. Focus CPU on the request handler (`-focus`), and report garbage collection's share separately (`runtime.gcBgMarkWorker`), since it runs outside the request path.
4. Attribute allocations to the nearest frame in the component's own code with `scripts/alloc_sites.py`. Leaf functions like `io.ReadAll` or `slices.Grow` say nothing until you know which caller asked.
5. Read the source at each top site before naming a cause. A "per-line decoder" or a "whole response buffered" is a claim about code, so quote the line.

Separate the two memory questions. Allocated bytes (B/op) drive CPU and GC. Held bytes drive peak memory and OOMs. A fix can halve one and leave the other unchanged, as streaming a list response did for one service's allocations but not its held heap, because the decoded page was still alive at the first write.

## Phase 4: Propose

Write the proposal for the user in two tiers.

- **Ideal:** no holds barred, every refactor on the table. Say what the code would look like, what it buys (mark estimates as estimates), and what it breaks: format or ID changes, library migrations, behavior changes a client could see. This tier usually becomes a design doc and a tracking ticket.
- **Pragmatic:** the steps that keep formats, IDs and APIs as they are, ranked by payoff per hour of work, each with its expected gain and its risk.

Rank by the numbers from Phase 3, and give each item its basis (`file:line` and the profile figure). Cheap, safe wins go first, even when small, because they ship this week.

## Phase 5: Stop for the user

Present the proposal and ask which items to take, in one question with the pragmatic set as the recommended default. Don't start product code until the user answers. "Fix them all" or "take 1-3 as one PR" are typical answers. They may also want the ideal tier raised as a ticket instead of built.

## Phase 6: Fix in a stacked PR

1. **Baseline first.** Run the full family on the bottom branch at `BENCH_COUNT=6` before touching code, and record the SHA. Benchstat needs six runs to report confidence intervals. Run benchmarks alone on the machine: a parallel agent or test run skews the timing.
2. **Branch on top** of the benchmark branch, following the `caseydavenport:gh-stack` skill (stacks push every branch to `origin` so the upper PR can target the lower branch).
3. **One commit per fix**, each with a test that fails without it. Check that by stashing the fix and rerunning the test.
4. **Hold the invariants.** Before reworking a write path, find what must stay byte-identical (derived IDs, wire formats, sort order) and the test that pins it. Keep that test green rather than rewriting it.
5. **Watch for new worst cases.** A clever fallback can turn linear work quadratic on crafted input. On a service that fronts a search backend, restarting a stream decoder after every syntax error could rescan a very large body once per bad line. Bound the work per input line.
6. **After numbers.** Rerun the same family at `BENCH_COUNT=6` on the new head, compare with `benchstat base.txt head.txt`, and quote only significant rows (`p<0.05`) in the PR.
7. **Hand off:** `caseydavenport:standards-reviewer` in fix mode before the first push (the diff is usually past its size gate), `caseydavenport:pr` describe mode for the body, and the user's ticket tooling to link the PR and raise the ideal tier as its own story.

## Report

Each phase reports what it found, with the deciding number or line quoted. The final report gives:

- the benchmark table (before, after, change) for the base cases;
- what was skipped or left unverified, such as real-backend mode on the new branch;
- where it lives: branch, PR links, ticket links;
- the one next action.

## Gotchas

- `go test -bench` splits on `/` and matches each part as an unanchored regex, so `conc=1` also matches `conc=16`. Anchor with `$`, written `$$` inside make.
- A make target that ends in `-count 1` (often `ut-fast`) overrides `-count`, and one that adds `-cover` skews profiles. Benchmarks and profiles need their own target with a flags passthrough.
- An output file named from `git rev-parse` at make time keeps that name even if HEAD moves during a long run.
- `benchstat -filter` can silently print nothing. Run it plain and filter the output with `grep`.
- Held-heap `ns/op` means nothing. Read time from the time leaf.
- Go evaluates a plain argument and a function call in the same argument list in unspecified order: `f(input, dec.Decode(&input))` may pass the old `input`. Assign the call's result first.
