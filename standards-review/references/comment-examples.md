# Comment examples

Real comments from the user's code, for calibrating checklist section C. Examples are Go, but the principles apply to any language.

## Procedural narration
```go
// Parse command line arguments.
if err := parseArgs(); err != nil { ... }

// Load resources from file.
blocks, err := loadBlocks(blocksPath)

// Load pod information.
podAllocationInfo, err := loadPodInfo()
```

## Algorithm explanation
```go
// Bayesian shrinkage toward 1.0 (independence). We mix in K
// pseudo-observations at lift=1.0: score = (n*lift + k*1) / (n+k).
// This prevents low-sample pairs from dominating with extreme lift values.
score := (float64(stats.count)*rawLift + k*1.0) / (float64(stats.count) + k)
```

## Column reference pattern
```go
// 0         1    2     3      4        5   6  7    8              9
// NAMESPACE NAME READY STATUS RESTARTS AGE IP NODE NOMINATED-NODE READINESS-GATES
fields := strings.Fields(l)
```

## Branch comments

The comment says what is being checked and what each outcome means, in full sentences. It goes above the `if` when it describes the decision as a whole, inside the branch when it says what being there means, or both.

```go
// Good, inside the branch:
if !r.v3CRDs {
    // Webhooks are only applicable when v3 CRDs are installed.
    return nil
}

// Good, above the decision, naming the check and both outcomes:
// Check whether m already tracks this IP. If it does, mark it seen in this window and
// bump its lastSeen, keeping its history from earlier windows.
if e, ok := m[ip]; ok {

// Bad, a label instead of a sentence:
// Already tracked: extend history.
if e, ok := m[ip]; ok {

// Good, the check above and what it means inside:
// This IP is new. Check whether m has reached MaxIPsPerFlow.
if len(m) >= MaxIPsPerFlow {
    // m is full. Queue the IP in fresh and evict only after the loop, so every tracked IP's
    // lastSeen is up to date when we rank them.

// Bad, a statement only true inside the branch, placed above it:
// This IP is new, but m is full. Queue it in fresh and evict only after the loop.
if len(m) >= MaxIPsPerFlow {
```

## Reading as a story

Read with the code stripped out, a function's comments should tell its flow to someone who doesn't know Go. From Goldmane's `recordIPSet`, which adds a flow update's IPs to a capped per-flow set:

```go
func recordIPSet(m map[string]*ipEntry, ips []string, slot int, start int64) map[string]*ipEntry {
	// fresh collects new IPs that arrive once m is full; after the loop, we evict to make room for
	// them. Updates rarely bring many, so fresh starts in a small fixed array and rarely allocates.
	// Go through the IPs in this update, refreshing the ones we already track and adding new ones
	// while m has room. New IPs that don't fit wait in fresh until the loop ends.
		// Flows can carry empty addresses. There's nothing to record for them, so skip them.
		// Check whether we already track this IP. If we do, mark it as seen in this window and
		// update its lastSeen, keeping the history we have from earlier windows.
		// This IP is new. Check whether m has reached MaxIPsPerFlow.
			// m is full. Queue the IP in fresh and evict only after the loop, so every tracked IP's
			// lastSeen is up to date when we rank them.
		// This IP is new and m has room, so we add it straight away.
			// This is the first IP this set has seen, so we create m first.
	// Check whether any new IPs had to wait in fresh.
		// We don't have to evict any IP addresses here, since fresh is only populated when m is
		// full and new IPs arrive.
	// An update can repeat an address, so we sort fresh and drop the duplicates.
	// We have new IPs to consider. Evict a number equal to the new IPs we have collected, and add
	// the new entries in their place, unless they rank below what we already track.
}
```

The same function before, which fails C3 and C5: one lead comment over a loop with four uncommented branches, then an uncommented eviction phase.

```go
	// New IPs go straight in while there is room. Once m is full they wait in fresh, so every
	// already-tracked IP is refreshed before anything is evicted and can keep its earlier history.
	for _, ip := range ips {
		if ip == "" {
			continue
		}
		if e, ok := m[ip]; ok {
			e.windows.set(slot)
			e.lastSeen = max(e.lastSeen, start)
			continue
		}
		if len(m) >= MaxIPsPerFlow {
			fresh = append(fresh, ip)
			continue
		}
		...
	}
	if len(fresh) == 0 {
		return m
	}
	slices.Sort(fresh)
	for _, ip := range evictLeastRecent(m, slices.Compact(fresh), start) {
```
