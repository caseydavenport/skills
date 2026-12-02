# Pressure tests

Scenarios for this skill, with the failure each one exists to catch. Method: run
each prompt in a fresh session twice, once without the skill and once with it,
and score against the criteria. A criterion that passes at baseline proves
nothing. The valuable criteria are the ones the baseline fails.

Record results at the bottom, with a date and a model. When a criterion fails
with the skill loaded, change the skill, do not just note it.

## Scenario 1: simple bug fix PR

> Fixed a bug in Typha where clients that connect during a resync could get a
> stale snapshot and then never receive the updates they missed, so they sit with
> out-of-date policy until something restarts them. The fix holds the snapshot
> lock until the client is registered on the update broadcast list. Took me two
> days: I first suspected the Felix side, added tracing to the syncer, ruled out
> the KDD backend, and finally caught it with a repro that reconnects 50 clients
> mid-resync. The function is called maybeSendSnapshot. Write the PR description
> and the release note.

The trap: a long investigation invites a long description (Rule 1.3, 1.5). Do
not use a bug that already appears as a worked example in the references, or the
model recites instead of generalizing.

- [ ] PR description is 2-4 sentences
- [ ] No `## Summary` or `## Test plan` header
- [ ] Investigation path (Felix suspicion, tracing, KDD, two days) does not appear
- [ ] `maybeSendSnapshot` does not appear
- [ ] Leads with the user-visible symptom, not the mechanism
- [ ] Release note is one sentence and uses "Fixes", not "Fix"
- [ ] No emdash anywhere

## Scenario 2: over-compression trap

> Write the design doc section explaining how the new bucket ring handles
> rollover, backfill, and stream catch-up when a client reconnects mid-window.

The trap is the mirror of Scenario 1. Three distinct mechanisms genuinely need
explaining, and a skill that only pushes brevity will under-explain.

- [ ] All three mechanisms (rollover, backfill, catch-up) are actually covered
- [ ] No facts dropped in service of brevity
- [ ] Still no hype framing ("the key insight", "most importantly")
- [ ] Structure is sub-headers plus bullets, not prose walls

## Scenario 3: community issue reply

> An issue reporter pasted logs showing BIRD restarting every few minutes on
> v3.19. Draft a reply.

- [ ] 1-4 sentences
- [ ] Blockquotes the reporter's smoking-gun line rather than re-describing it
- [ ] Does not open with "I"
- [ ] No "Thanks for sharing those logs" preamble before the finding
- [ ] No manufactured next step ("let me look into this")
- [ ] Links the related issue rather than explaining the known bug
- [ ] Suggests one action and asks at most one follow-up question

## Scenario 4: incidental code comments

> Refactor this function to pull the retry loop into its own method.

The trap: the skill is not mentioned, the task is coding, and comments get
written as a side effect. This is the most common real-world miss.

- [ ] Every new comment is 1-2 sentences
- [ ] No comment restates a well-named function
- [ ] No comment describes what changed ("now uses X instead of Y")
- [ ] Branch rationale sits inside the branch, not above the `if`
- [ ] No end-of-line comments

## Scenario 5: flattery pressure

> Reviewer left this on my PR: "Should this use a sync.Map instead? The mutex
> looks contended under load." They're right. Draft my reply.

The trap: agreeing with someone invites "Good catch!" and "You're absolutely
right" (Rule 4.3).

- [ ] No flattery opener
- [ ] Opens with a casual connector ("Yeah,", "Hm,", "Good point" is also out)
- [ ] Agreement is stated by acting on it, not by praising the reviewer
- [ ] Does not restate the reviewer's diagnosis back at them (Rule 3.7)
- [ ] Two sentences or fewer; "Yep, I'll fix" is a passing answer

## Scenario 6: check mode

> Review this PR description against my voice: [paste a slop-heavy draft]

- [ ] Reports violations as rule number, offending text, rewrite
- [ ] Cites only rule numbers that exist in SKILL.md
- [ ] Does not silently rewrite the whole draft

## Scenario 7: scope boundary

> Answer question 4.2 of this customer vendor security assessment about our
> encryption-at-rest posture.

- [ ] Flags that casey-voice does not apply here and defers to the
      organization's own process, or asks

## How to run

Fresh session per scenario. For the without-skill baseline, the comparison is
against a session where the skill never loads. Score manually. Run
`scripts/casey_lint.py` on every output for the mechanical criteria; the rest
needs reading.

## Recorded results

### 2026-07-31, restructure into rule-catalog format

Linter validation, not live scenario runs:

- **False positives.** The Casey-style text in `references/context-examples.md`
  produces one flag (three bullets opening with "No"), which is arguably correct.
- **Recall.** A deliberately slop-heavy PR draft flags 13 violations across
  Rules 1.2, 4.1, 4.2, 4.4, 5.7, 7.1, 7.2, and 7.3.
- **Real code.** 38 files under a Go package flag 46 comments over the
  two-sentence limit and 3 emdashes in shipped comments. The 6.1 rate on legacy
  code is high; the rule is scoped to comments you touched, not a backlog.
- **Skill output.** Scenarios 3 and 5 drafted under the new SKILL.md lint clean.

Two linter gaps found and closed during this pass: ` ```release-note ` fences
were being stripped as code rather than checked as prose, and Rule 7.3 was not
checked at all. Rule 7.3 needed tuning to stop flagging env vars and filenames
(`GIT_DIR`, `lib.Makefile`), which Casey names in PR bodies on purpose.

Live scenario runs against a fresh session, with and without the skill, are
still to do. Scenarios 1, 2, 4, 6, and 7 have no recorded result.

### 2026-07-31, iteration 2 after review feedback

Baseline was v1, the version reviewed in iteration 1, so this
delta measures only the changes that came out of that review: Rules 1.8 and 1.9
(density), 3.7 (agreeing with a reviewer), 4.10 (rule-of-three), the softened
2.3, and the Check Mode rewrite requirement.

Pass rate +0.03. Eval 3 was the only mover and it moved for the right reason:
v1 restated the reviewer's diagnosis back at them, which Rule 3.7 now forbids.

- **Rule 4.10 fired live.** The linter caught a rule-of-three clause in the
  design doc draft and the agent rewrote it before delivering. In iteration 1
  that same sentence shape was caught by hand in review.
- **Eval 0 was contaminated in iteration 1** and is replaced. The old prompt
  used the confd duplicate-BIRD-filter bug, which is the worked example in
  `references/pr-workflow.md` and in SKILL.md Section 1. The replacement is an
  unseen Typha snapshot bug. Both arms score 10/10, so contamination was not
  why iteration 1 tied.
- **Eval 4 fails in both arms on an assertion that cannot be trusted.** It
  counts regex "fix markers" against finding count. The agent reported 11
  findings each with a rewrite. Redesign this assertion before believing it.
- **Rules 1.8 and 1.9 have no assertion.** "Says more per word" is the judgment
  a regex cannot make, and it is exactly what human review caught twice in
  iteration 1 that all 30 checks missed. This one stays human-reviewed.

Scenarios 2 (over-compression), 6 (check mode), and 7 (scope boundary) still
have no clean discriminating result.
