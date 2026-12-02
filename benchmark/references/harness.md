# Building the harness

How to build a benchmark harness whose numbers match what production pays. The examples come from a suite for a service that fronts a search backend, with the harness in one package and the benchmarks beside the code they measure.

## Contents

- [Layout](#layout)
- [Production wiring, shared not copied](#production-wiring-shared-not-copied)
- [The fake dependency](#the-fake-dependency)
- [Auth and other middleware](#auth-and-other-middleware)
- [Document generators](#document-generators)
- [The two leaves](#the-two-leaves)
- [Concurrency](#concurrency)
- [Cases and naming](#cases-and-naming)
- [Make targets](#make-targets)
- [Real-backend mode](#real-backend-mode)
- [Unit tests for the harness](#unit-tests-for-the-harness)

## Layout

- The harness, the fake, generators and heap sampling go in `<component>/pkg/bench/`, a non-test package, so other packages can reuse them.
- Benchmarks go in a test-only package at `<component>/bench/` (`bench_test`): one file per route family, plus `main_test.go` with `TestMain`.
- A README beside them says how to run, compare, profile, and switch to a real backend.

## Production wiring, shared not copied

The harness must build the component with the code production runs. Typical small refactors, each behavior-preserving:

- Extract server construction from the command's `run` function into an exported constructor that both call.
- Expose the router as an `http.Handler`, so requests skip TLS and the network stack.
- Give the backend client constructor a transport hook (`wrap func(http.RoundTripper) http.RoundTripper`), so the harness can sample heap at the outgoing request without replacing the client.

Keep any config the harness needs (defaults minus the fields that only exist in a pod, like a CA path) in one exported constructor next to the real config, so the harness and the component's own tests can't drift apart.

## The fake dependency

Run it in a child process: `TestMain` re-executes the test binary when an env var like `<COMPONENT>_BENCH_FAKE=serve` is set, the child prints its URL, and the parent points the client at it. In-process, the fake's allocations would land in the heap samples, which hides exactly what the suite measures.

A benchmark fake is not a test fake. Test fakes record every request and copy every document for assertions; a benchmark fake retains nothing and answers from precomputed bytes:

- Pick response shapes from headers the harness transport sets (`X-Bench-Hits`, `X-Bench-Fixture`, `X-Bench-Conflicts`). A real backend ignores them, so the same harness runs in both modes.
- Answer aggregations from fixtures recorded once against a real backend, trimmed and scaled to the requested bucket count. Hand-built shapes miss fields the client decodes.
- Generate only what a request is served. A fake that builds every possible hit up front for each request makes the first request slow and costs memory for nothing.
- Return what the real backend returns even when it's wasteful (hits alongside aggregations), so the benchmark shows the waste.

## Auth and other middleware

Run the real authenticator and authorizer over a fake clientset (`k8s.io/client-go/kubernetes/fake` with reactors that approve), with production cache TTLs. Steady state then includes the cache-hit cost a pod pays on almost every request. Add one `cache=miss` case with a fresh token per iteration, and assert the review count in each, so a cache regression fails the benchmark instead of moving a number.

## Document generators

Deterministic from a seed, prefix-stable (the first k of n are the same whatever n is), and sized by class (small, typical, large) so document size can be a dimension. Make "typical" match what production clients actually send. Reuse existing test builders where they exist.

If writes and reads share a backend in real mode, keep write-benchmark documents out of the read data set: give the write path its own time window or tenant. Otherwise seeding counts the writes and skips documents it never stored.

## The two leaves

Each case runs as two sub-benchmarks:

- `mode=time`: plain `b.Loop()`, `b.ReportAllocs()`, plus `items/s` when the case moves a known number of items. No sampling.
- `mode=held`: each iteration starts a sampler, sends the request, and records the peak live heap above the pre-request baseline. Report `held-B/op` and `held-B/item`.

Sample at fixed points, not with a background poller, so the numbers are deterministic: in the transport just before each backend request, and in the response writer on the handler's first write. Each sample runs `runtime.GC()` then reads `HeapAlloc`. Drain any pools the harness owns before sampling, and allocate inputs before the baseline so they aren't counted. Expect held numbers to repeat within about 0.1% across runs; more spread than that means something nondeterministic is in the request.

Know what the sample points can't see: a decode that finishes before the first write and isn't alive at the outgoing request won't show in held heap, only in B/op.

## Concurrency

Concurrent cases run exactly N requests together per iteration, so ns/op and B/op are per round and `items/s` stays comparable. In the held leaf, a barrier at each sample point holds all N requests until every one arrives, then takes one sample, so the number really is "N in flight". Give the barrier a timeout that fails the benchmark rather than hanging it.

## Cases and naming

`Benchmark<Family>/op=<op>/<key>=<value>/.../mode=<time|held>`, with a stable key order, so `benchstat` matches rows across commits. One base case per op, and one variation per dimension. A full run at `-count 6` should finish in under 30 minutes; trim variations on rarely used routes first.

## Make targets

- `bench`: runs `go test ./bench/... -run '^$' -bench "$(BENCH)" -count $(BENCH_COUNT) -timeout $(BENCH_TIMEOUT) -benchmem $(BENCH_FLAGS)` and tees to `bench/out/<short-sha>.txt` (gitignored). `BENCH_COUNT` defaults to 6 for benchstat, `BENCH_TIMEOUT` to 0 since a full run outlasts Go's 10 minutes, and `BENCH_FLAGS` carries profile flags.
- `bench-smoke`: `-benchtime 1x` with a smoke env var that keeps only base cases. Wire it into `ut`.
- When the build runs in a container, pass env through with `-e NAME` in the docker args (set before any `include` that evaluates them) and set the values with target-specific `export NAME = $(VAR)`. A `NAME=x` prefix on a recipe line only reaches the first command of a `cmd1 && docker run ...` chain. Prove it with `make -n` and by checking that smoke mode actually runs fewer cases.

## Real-backend mode

One env var (`<COMPONENT>_BENCH_ELASTIC_URL` or similar) swaps the child fake for a real backend. Seed read cases through the component's own write path, outside the timed region, and skip seeding when the data is already there. Skip fake-only cases (forced conflicts, injected errors) with `b.Skip`. Add an option to record the backend's answers as the fake's fixtures. Verify a real-mode run by querying the backend afterwards: count what was seeded and what the write cases stored, and check that they landed where you expected.

## Unit tests for the harness

The harness is code, so it gets unit tests in `ut` like everything else. Test every piece a benchmark trusts without checking, above all the checks that make a benchmark fail on an error path, such as a bulk write that stores fewer items than it sent.
