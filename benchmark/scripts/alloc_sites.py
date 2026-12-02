#!/usr/bin/env python3
"""Attribute allocation samples to the nearest frame in code you own.

Reads the output of `go tool pprof -sample_index=alloc_space -traces <profile>` and sums each sample's bytes by
(leaf function, nearest frame matching --own). A leaf like io.ReadAll says nothing on its own; paired with the
caller in your code it names a line to read.
"""

import argparse
import collections
import re
import sys

SEPARATOR = "-----------+-------------------------------------------------------"
UNITS = {"B": 1e-6, "kB": 1e-3, "MB": 1.0, "GB": 1e3, "TB": 1e6}
SAMPLE = re.compile(r"\s*([\d.]+)(B|kB|MB|GB|TB)\s+(\S+)")


def parse_args():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("traces", help="file holding `go tool pprof -traces` output")
    p.add_argument("--own", required=True, help="regex matching frames in code you own, e.g. 'myapp/pkg/'")
    p.add_argument("--top", type=int, default=15, help="rows to print (default 15)")
    return p.parse_args()


GO_SHAPE = re.compile(r"\[go\.shape\.[^\]]*\]")


def short(frame, width):
    return GO_SHAPE.sub("[...]", frame.rsplit("/", 1)[-1])[:width]


def attribute(text, own):
    """Return a Counter of (leaf, site) to megabytes."""
    totals = collections.Counter()
    for block in text.split(SEPARATOR):
        lines = [l for l in block.strip().splitlines() if l.strip() and not l.strip().startswith("bytes:")]
        if not lines:
            continue
        m = SAMPLE.match(lines[0])
        if not m:
            continue
        mb = float(m.group(1)) * UNITS[m.group(2)]
        frames = [m.group(3)] + [l.split()[0] for l in lines[1:]]
        site = next((f for f in frames if own.search(f)), "(no owned frame)")
        totals[(short(frames[0], 60), short(site, 110))] += mb
    return totals


def main():
    args = parse_args()
    with open(args.traces) as f:
        text = f.read()
    totals = attribute(text, re.compile(args.own))
    if not totals:
        sys.exit("no samples found; was the file made with `go tool pprof -traces`?")
    grand = sum(totals.values())
    for (leaf, site), mb in totals.most_common(args.top):
        print(f"{mb:9.1f}MB {100 * mb / grand:5.1f}%  {leaf}  <-  {site}")
    print(f"{grand:9.1f}MB total")


if __name__ == "__main__":
    main()
