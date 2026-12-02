# Grill mode

The goal is shared understanding: the user and you both discover how the design works, where its limits are, and what the user thinks of each choice. Assume they start with little context on this design. Every question teaches one piece of the architecture and asks them to take a position on it.

If `mattpocock-skills:grilling` is installed, load it for the round mechanics (design tree, frontier, recommended answers); otherwise follow the tree and round rules below. Rounds use the AskUserQuestion selector. This file adapts the mechanics to design review.

## Before round 1

Read the whole design, not just the index: the main sub-design, its rationale, its pseudocode and its worked example. In the reply, before the first selector, give a five-step "how it works" list covering setup, creation, the main operation, the commit point, and cleanup. Every later question hangs on that list.

## Walk the tree in this order

Each layer depends on the ones above it. Ask a layer's questions only once the layers above are settled.

1. **Problem frame.** What the system must guarantee, split into a few named needs, and which need drives most of the mechanism.
2. **Who enforces the core invariant.** Separate what the design enforces from what an external system (a message broker, the network, an external controller) guarantees, and whether a new object is a lock or a record.
3. **Foundations taken as fixed**, such as an address plan or a naming scheme.
4. **Lifetime model.** Who holds each piece of state, and for how long.
5. **Ownership moves.** How ownership of a pool, a resource or a role changes hands, planned and unplanned.
6. **Representation.** Which API objects and fields carry it.
7. **Peer loss.** What disconnection, removal and death mean, and what signal declares each.
8. **Information flow.** How the far side learns what it needs: sync ahead of time, pull on demand, or carried by something external.
9. **State machine.** Each component's states and transitions, then:
   - who may trigger cleanup;
   - whether each gate decides from local facts or from mirrored peer state;
   - what backstop exists for a lost signal;
   - which fields are decision inputs and which are only visibility.
10. **Timing.** Lag between independent channels, races at the commit point, and fail-closed behavior.
11. **Identity edges.** Name collisions, multiple interfaces or members, and how general the schema should be.
12. **Doc contradictions and prerequisites.** Cases where two docs disagree, and prerequisites that push cost onto operators.
13. **Adjacent layers.** Routing, policy, visibility, and sub-designs that wait on other work.

## Each round

- Ask through the AskUserQuestion selector: up to four questions per call, the recommended option first with "(Recommended)" on its label. Include the design's own choice as an option even when you recommend against it.
- Make each question stand alone, because the selector hides the reply. Name the PR, cite file:line, and define any term in the question text.
- Put longer explanations in the reply, before the selector. When a question rests on what each component holds at each step, show it as a table, with one row per step and one column per component or cluster. For example, the cache state on each replica as a widget moves from replica a to b to c and is deleted.
- Open each round with a short list of what the last one settled.

## Reading the user's answers

They often answer with a note instead of a bare option. Read the note as the answer:

- **"Explain more."** Explain with a table or a worked sequence, then ask the same question again in the next round.
- **"Ask the author" or "we should ask them."** Add the item, with its options, to the questions for the author. The branch is then settled.
- **A new concern** (for example "consider timing and disconnections"). Make it its own branch of the tree and reach it in order.
- **An idea of their own** (for example "why not both a numeric ID and a readable name?"). Carry it into the author question or the suggested change as they phrased it.

## Facts are your job

Read docs and code before you ask. When a question depends on how an upstream project behaves, dispatch a background agent to settle it from source. Ask the questions that don't depend on it in the meantime. When a fact contradicts something you said earlier, correct it in one line at the top of the next reply.

## Done

The session ends when no branch is left unvisited. Write `$OUT/grilling-decisions.md` with these sections:

- **How the design works**: five numbered steps.
- **Limits of the architecture**: what it cannot guarantee and what it costs, one bullet each.
- **Agreed with the design as written.**
- **Changes to suggest.**
- **Questions for the author**: numbered, each with the options the user wanted posed.
- **Deferred.**

Then summarize it in the reply and ask the user to confirm the shared understanding. Offer ask mode as the next step.
