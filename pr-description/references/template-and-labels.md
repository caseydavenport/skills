# Template, labels, and release notes

## Which rules apply where

Each repo's rules come from `prefs.toml` in this skill: whether it takes a release-note block, the label pairs, the AI assistance field, the responsibility line, the agent context block, and free-text `notes`. Read them with `pr_lint.py --show-prefs <owner/name>` (the command is in this skill's SKILL.md) and follow the `notes`; they override this file where the two disagree. The rest of this file describes the projectcalico/calico template; repos that copy it follow the same rules.

## The template

The calico template is the release-note block, the AI assistance field, and the responsibility line, each preceded by an `<!-- -->` guidance comment. Fill each field, delete every guidance comment (including the opening "Describe your changes" one, which the justification and breakdown replace), and keep the responsibility line verbatim. The justification, breakdown, and link lines go above `**Release note:**`; the agent context block goes after the responsibility line.

### AI assistance field

AI_POLICY.md asks for one line saying what AI helped with. Use this shape, filled with the truth for the PR at hand:

```
**AI assistance:** Claude Code (<model>) <what it did>; I reviewed <what the user reviewed>.
```

- "Claude Code (Claude Opus 5.5) wrote the fix and tests; I reviewed every change."
- "Claude Code (Claude Opus 5.5) planned the change, wrote the code and tests, and drafted this description; I reviewed every change."
- "None" when no AI tool touched the change.

Take the model, what it did, and what the user reviewed from the caller's facts; the examples show the shape, not the wording to copy. Never write AI attribution anywhere else (no `Co-Authored-By`, no "Generated with"); the policy bans co-author trailers because they block the CLA check.

## Labels

Pass labels in the `gh pr create --label` call. The project's label bot, if it has one, adds `docs-pr-required` and `release-note-required` to any PR without a `docs-*` or `release-note-*` label, and removes the "required" label when the matching "not-required" or "completed" one is present. Removing a label without adding its replacement in the same edit brings the default back.

Pick one of each pair:

| Change | Docs label | Release-note label |
|---|---|---|
| Tests, CI, refactor, build, internal tooling | `docs-not-required` | `release-note-not-required` |
| User-visible fix that needs no doc change | `docs-not-required` | `release-note-required` |
| New or changed behavior, field, flag, or default | `docs-pr-required` | `release-note-required` |
| Docs PR for this change already merged | `docs-completed` | `release-note-required` |

Optional labels, set when they apply:

- `cherry-pick-candidate`: a bug fix that should be backported to release branches.
- `needs-operator-pr`: the change needs follow-on operator work.
- `skip-bot-cherry-pick`: the merge bot should not auto-pick this into downstream repos.
- `merge-when-ready`, `squash-commits`, `delete-branch`: the label bot merges once approved and green. Only when the user asks.

The CI check `label` (tigera/check-release-notes) runs on projectcalico/calico. Under `release-note-required` it fails a missing or empty block, a placeholder (TBD, TODO, FIXME, XXX, WIP, PENDING), and a negation (None, N/A, No, Not required). So "None" pairs only with `release-note-not-required`.

## Release notes

The release-note generator turns each ` ```release-note ` fence into one entry in the published notes, joins a fence's lines into one line, and falls back to the PR title when the body has no fence. It does not strip HTML comments, so a fence inside `<!-- -->` still gets published.

Write each note for a cluster operator reading the release notes for the version they are upgrading to:

- **One sentence, one change.** Two distinct user-facing changes get two fences. Never a bulleted list inside one fence.
- **What the user sees, not what the code does.** No function, struct, or filter names. Config keys, CRD field paths, metric names, and CLI flags are fine, since users type them; give the full field path a user would set (`spec.istiodDeployment.spec.template.spec.resources`) when the short name is ambiguous.
- **Bug fixes start with "Fixes"** and name the symptom and the scenario: "Fixes repetitive "Network is unreachable" messages when WireGuard is enabled in conjunction with BGP in some setups."
- **Behavior changes say what is different now**, and what a user must do if anything: "The tigera-operator pod no longer schedules onto cordoned nodes by default; clusters that run the operator on nodes with custom taints must add those to the chart's tolerations value."
- **Scope it** when not everyone is affected: "in some setups", "when using the eBPF dataplane", "on clusters with more than 1000 nodes".
- **Give the numbers**: limits, thresholds, defaults.
- **Prefix a subsystem** when the change lives in one: `eBPF:`, `Windows:`, `Helm:`, `networking-calico:`, `Application layer policy:`.

Good notes from merged calico PRs:

- "eBPF: a pod reaching itself through a service is policed by its own ingress policy again."
- "IP pools now carry an AddressSpaceNearlyFull status condition when at least 80% of their addresses are in use or reserved."
- "networking-calico: a resync no longer creates a stale workload endpoint when a port is unbound or rebound while the resync is in progress."
- "calicoctl now accepts Calico policy names with more than one dot, matching what the API server already accepts."

Notes to avoid: "fix: calico node status" (says nothing), "no feature change" (a negation the CI check misses; use `None` with `release-note-not-required`), and several notes packed into one fence.

## Title

The title becomes the merge commit subject. Write it like a commit subject: imperative, sentence case, no trailing period, no `feat:`-style prefix, under about 70 characters, and saying what changes rather than where ("Apply the Istio resources override to istiod, CNI, and ztunnel"). Backports and picks carry the prefix their workflow sets, like `[v3.32]`.
