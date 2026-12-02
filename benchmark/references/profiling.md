# Profiling a benchmark

How to turn a benchmark into a ranked list of hotspots with a cause for each.

## Contents

- [Collecting profiles](#collecting-profiles)
- [Reading CPU](#reading-cpu)
- [Reading allocations](#reading-allocations)
- [From site to cause](#from-site-to-cause)
- [Writing it up](#writing-it-up)
- [Before and after](#before-and-after)

## Collecting profiles

Profile one case at a time, its `mode=time` leaf only (the held leaf spends its time in forced GC), with a `-benchtime` long enough for a few hundred samples, around 3s:

```bash
make -C <component> bench BENCH='BenchmarkFoo/op=bulk/batch=1000/conc=1$$/mode=time' BENCH_COUNT=1 \
  BENCH_FLAGS='-benchtime 3s -cpuprofile bench/out/cpu-bulk.pprof'
make -C <component> bench BENCH='...same...' BENCH_COUNT=1 \
  BENCH_FLAGS='-benchtime 3s -memprofile bench/out/mem-bulk.pprof -memprofilerate 4096'
```

CPU and memory go in separate runs. With `-memprofilerate` low enough to attribute small allocations, the runtime walks a stack for each sampled allocation (`runtime.mProf_Malloc` under `mallocgc`), which inflates CPU by tens of percent and makes ns/op wrong. If a CPU profile shows `runtime.tracebackPCs` or `runtime.pcvalue` near the top, check whether memory profiling was on.

Don't profile through a target that adds `-cover`: coverage counters show up in both profiles.

## Reading CPU

Start from the handler, so harness setup and the fake's client side drop out:

```bash
go tool pprof -top -cum -nodecount=200 -focus='Harness..serve' cpu-bulk.pprof \
  | grep -E '<component>/pkg/(handler|backend|middleware)|<client library>|encoding/json|zstd|compress'
```

Read it as a tree: the handler's cumulative share, then how it splits (decode, backend write, response encode). Then get the garbage collector's share, which runs off the request path:

```bash
go tool pprof -top -cum -nodecount=400 cpu-bulk.pprof | grep 'runtime.gcBgMarkWorker$'
```

A GC share of 15-25% is common in allocation-heavy paths, and every allocation removed also cuts it.

## Reading allocations

`-sample_index=alloc_space -top` names leaf allocators such as `io.ReadAll`. A leaf means nothing until you know who called it, so attribute each sample to the nearest frame in code you own:

```bash
go tool pprof -sample_index=alloc_space -traces -focus='Harness..serve' mem-bulk.pprof > bulk-traces.txt
python3 <benchmark skill dir>/scripts/alloc_sites.py bulk-traces.txt \
  --own 'mysvc/pkg/(handler|backend|middleware)' --top 12
```

Each row is `MB  leaf  <-  nearest own frame`. That turns "387MB in `jsontext.fetch`" into "387MB in `jsontext.fetch` called from `DecodeAndValidateBulkParams`", which is a lead you can read code for.

Also note `alloc_objects` when allocs/op is the concern rather than bytes; small, frequent allocations drive GC cost too.

## From site to cause

For each top site, open the file at the frame and find the line. Typical causes and what they look like:

| Profile shape | Likely cause |
|---|---|
| Decoder buffer (`fetch`, `bufio`) under a per-item loop | A new decoder per item instead of one per stream |
| `io.ReadAll` under the client's response path | The whole response read before decoding |
| `bytes.Clone` or `MakeNoZero` under a marshal or builder | A marshal result copied again, or pieces joined into one string |
| `slices.Grow` under an encoder | The whole response encoded into one buffer before writing |
| `UnmarshalJSON` of a raw message type | Each item copied as raw bytes before a typed decode |
| A big share in a decode whose results are discarded | The request asks the backend for data the handler throws away |

Confirm each cause by reading the line, and quote it in the write-up. Check whether nearby types or other routes share the pattern: on a service that fronts a search backend, the `size` bug sat in one helper used by five backends.

## Writing it up

One table of the profiled cases (time, B/op, allocs/op, GC share), then a section per path naming each hotspot with its share and its `file:line`, then a ranked list of fixes with expected payoff. Keep the profile files (gitignored `bench/out/`) and tell the user where they are and the `go tool pprof -http=:` command to open one.

## Before and after

Run the same family on both commits at `BENCH_COUNT=6`, nothing else running, and compare:

```bash
benchstat base.txt head.txt > bs.txt
grep -E '│ +(sec/op|B/op|allocs/op|held-B/op|held-B/item) |op=bulk/batch=1000/.*/mode=time' bs.txt
```

Quote changes with `p<0.05` and say when a number didn't move, such as held heap on a path where the fix only cut allocation. `~` means no significant change, not zero change.
