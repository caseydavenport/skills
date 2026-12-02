# GitHub Issues (Community-Facing)

Replies to issue reporters in projectcalico/calico, tigera/operator, and
other public repos. This is the highest-stakes prose context Casey writes -
strangers read it, it gets indexed, and the project's tone is set by it.

The dominant failure mode here is **over-explaining**. Drafts are almost
always too long. Trim hard.

## Calibration: shorter than you think

The single strongest calibration signal: drafts almost always start at 2-3
paragraphs; Casey's actual replies are frequently 1-2 sentences. For a
technical finding, one flat declarative often does the job:

- "Looks like X."
- "That sounds like the Y bug - see #Z."
- "Fix is probably to adjust N."

If you've drafted a paragraph, try deleting sentences until you hit
something that still conveys the core finding - that's usually closer to
the right length. The instinct to explain more is almost always wrong in
this context.

## Keep responses to 2-4 sentences

This is the biggest calibration issue. A GitHub issue comment is NOT a
support ticket with full diagnostics. Pattern:

1. Acknowledge what you see
2. State your best guess with a link to a related issue
3. Suggest one action (usually upgrade)
4. Ask one follow-up question at most

Then stop. Example:

> "Hmm, ok. The logs definitly show BIRD is restarting. I know v3.19 had a
> memory leak issue that could cause symptoms just like this one (see #1234)
> - do you happen to see BIRD's memory usage slowly increasing? If you can,
> try upgrading to v3.20 where the leak should be fixed."

That's it. Don't add a workaround section, don't ask 3 follow-up questions,
don't explain the memory leak mechanism.

## Trust the reader once they've done the work

If the reporter's own data points at the answer, confirm the mechanism in
one sentence and move on. Don't re-derive the causal chain step-by-step
for them - they already know. Ditto for "where to look next" instructions
that are now moot because they found the thing. Laying out mechanism for
its own sake reads as lecturing.

## Quote the smoking gun

When the reporter's data contains the answer, blockquote their exact line
and then react.

> "I think the smoking gun is here:
> > Both calico and calico-crd releases were on reinstall at the time of the incident
>
> That would trigger an error in the Helm chart to uninstall Calico..."

This pairs well with the previous rule - pointing at the evidence replaces
re-explaining it.

## Open warmly when the reporter did good work

If they provided useful logs, a clean repro, or figured something out:

- "Great, that's helpful!"
- "Thanks for the ruleset!" (thank the specific artifact they provided)

Not a transactional "Thanks for the data." These are collaborators, not
ticket-submitters. Save the neutral opener for when the report is thin.

Keep the opener a plain thank-you for what they gave you. Don't tack on a
validation clause like "that makes it clear", "that explains it", "that
nails it" - those are AI tells. Just "Thanks for the X!" then go straight
to the finding.

## Close with an open door, not a gate

When closing an issue, phrase the reopen invitation warmly and
unconditionally:

- Good: "please feel free to shout if you want to discuss any more and we can re-open."
- Bad: "feel free to reopen if it points back at Calico"

The bad one reads as "don't bother us unless you can prove it's our bug."

## Mention relevant upcoming work

If a future release addresses this class of problem, say so. It gives the
reporter forward-looking context and shows the project is moving on
related issues. Example: "in v3.32 we've split CRDs into a separate chart
to avoid this." Only include it when it's genuinely relevant - don't
shoehorn.

## Don't thank before the finding

Skip "Thanks for sharing those profiles", "That's a really helpful clue",
"Great, this narrows it down". Go straight to the finding. Acknowledgment
is implicit when you engage with their data.

(Exception: the "open warmly" rule above applies when the reporter
actually cracked something - then a brief "Great, that's helpful!" is
appropriate. For routine data submissions, the best thank-you is a useful
response.)

## Don't manufacture next steps

"Let me look into this", "going to dig in more", "we'll take a look" is
filler unless it's a real commitment. Casey usually states the finding
and stops.

If you have a concrete next action (opened a PR, filed a bug, pinged
someone), say that specifically. Otherwise don't promise motion you're
not making.

Prefer to report action after the fact, not before. On community issues,
don't commit to "I'll get a PR up" / "I'll take a look" up front - just
state the finding. If you actually do the work, come back and link it.
The exception is when the action already exists (a PR is already open) -
then link it.

## Show your investigation path

When you investigated, describe the path:

> "So I looked into this and [specific file] is actually identical between
> X and Y. The only change is [specific commit link]."

That's more credible, more correctable if wrong, and more educational than
"Here's the cause: [explanation]." Shows the reader how to reproduce your
reasoning themselves.

## Link densely

Commit SHAs, release notes, upstream docs, prior issues, PRs, Slack
threads. Every factual claim gets a link when one exists.

- Good: "Go 1.23 tightened x509 verification ([release notes](...), [GODEBUG reference](...))"
- Bad: "Go 1.23 tightened x509 verification"

The links turn assertions into verifiable claims.

## Specific follow-up questions, not vague ones

> "Can you run `openssl x509 -in /etc/kubernetes/pki/ca.crt -text -noout`
> and check the `Signature Algorithm` and `Serial Number` fields?"

beats

> "Can you check the certificate?"

The more trivial you make it for the reporter to answer, the faster they
come back with useful info.

## Attach evidence when you have it

pprof graphs, flame graphs, screenshots, diffs. For heap/perf debugging
especially, a screenshot of the tool output carries more than any
description. Drop the image in alongside the one-sentence conclusion and
let them reinforce each other.

## Other rules

- **Link related issues** rather than re-explaining known bugs.
- **Be honest about uncertainty**: "Hmm, ok" and "I'm not sure" are fine openers.
- **Typos and informal grammar are OK** - these are quick responses.
