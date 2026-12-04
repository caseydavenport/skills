---
name: grill-me
description: Interview me relentlessly about a plan or design, one multiple-choice question at a time, until we share an understanding of it.
disable-model-invocation: true
---

# grill-me

Interview the user relentlessly until you both share one understanding of the plan. Map it as a **design tree**: every decision branches into the decisions that hang off it.

Forked from Matt Pocock's `grilling` skill (MIT, see [NOTICE.md](NOTICE.md)). This fork asks every question through the AskUserQuestion selector, so the user answers by picking an option.

## Rounds

Work the tree in **rounds**. The **frontier** is every decision whose prerequisites are settled: the questions you can ask now without guessing at answers you haven't heard. Ask the whole frontier each round, then wait for the answers.

A question whose answer depends on another question still open belongs to a later round. After each round, recompute the frontier from what was settled.

## Each question is one selector entry

- Put each question in its own entry of an AskUserQuestion call, up to four per call. A frontier larger than four takes several calls in a row.
- Give each question two to four options that are real, distinct choices, and leave out "Other", since the selector adds it.
- Put your recommended answer first, with "(Recommended)" at the end of its label. When the user's own earlier idea is an option, include it even if you recommend against it.
- Keep labels to a few words. The description says what picking it means and what it trades off.
- Make every question stand alone, because the selector hides the rest of the reply. Name the thing being decided and define any term the user may not know, inside the question text.
- Use the 12-character header as a short topic name ("Card states", "Layout").
- Put longer explanations, tables and facts you found in the reply text before the selector, never inside it.

Open each round after the first with a short list of what the last one settled.

## Reading the answers

The user often answers with a note instead of an option. Read the note as the answer:

- **"Explain more"**: explain with a table or a worked example, then ask the same question again next round.
- **A different idea**: take it as the decision in their words, and ask the questions it opens next round.
- **A new concern**: make it its own branch of the tree.
- **"Later" or "out of scope"**: record it as deferred, and settle every branch that hung off it.

## Facts are your job

Finding facts is yours; decisions are the user's. When a question needs a fact from the code, docs or tools, look it up before asking, or dispatch an agent for a long search. Only the questions downstream of a pending lookup wait for it; ask the rest of the frontier now. Report what you found in the reply before the selector, in a line or two each.

## Done

The session is done when the frontier is empty: every branch visited, nothing silently assumed. Then write one summary:

- **Decisions**: every settled branch, grouped by topic, in the user's terms.
- **Assumptions I filled in**: anything you decided without asking, each one correctable.
- **Deferred**: what the user put off, and what waits on it.

Ask the user to confirm the summary or correct it. Act on the plan only after they confirm.
