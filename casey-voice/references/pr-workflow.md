# PR Workflow

Casey's conventions for commit messages and code review comments. PR
descriptions and release notes live in the caseydavenport:pr skill (describe mode).

## PR Descriptions and Release Notes

The caseydavenport:pr skill (describe mode) owns these: its `references/body.md` for the body and `template-and-labels.md` for the template, labels, and release notes. The voice rules here still apply inside them.

## Commit Messages

Short imperative summary line. No trailing period. No conventional commit prefixes (`feat:`, `fix:`, `chore:`). No Claude/AI attribution lines.

- Subject line is just the action. Don't add location context ("in confd calico backend") - the diff shows where.
- `Component:` prefix is rare - only use it for cross-cutting changes in large repos where the subject alone doesn't make the scope clear. A rename in confd doesn't need `confd:` prefix - "Rename processIPPools to processEncapPools" is clear enough.
- No backticks in commit messages - they're plain text, not markdown.
- Optional terse body (1 line) for non-trivial commits. The body should describe what the code does now, not what changed or why the old code was wrong. "This function only handles IP pools with encapsulation enabled" not "The old name was misleading".
- Work-in-progress commits can be very terse ("Fixups", "Fix tests").
- No emoji in commit messages.

## Code Review Comments

- **Match the phrasing to the kind of point.** For something that has to change (a bug, a missing test, a misleading comment), say "We should" directly: "We should use logrus WithError here (and throughout) for better context logging output." For taste or a design preference, speak for yourself: "I find these anonymous structs to be pretty ugly", "I think it would be better if callers pass only q". Never "you might want to consider".
- **Say how much it matters, in words, up front.** Open a minor comment with its weight and give the author an out: "Not really a big deal - we can ignore this one, or sort the keys before looping." Never a bare label such as "Nit:" or "**Important:**", and never present a nit as if it had to be fixed.
- **Every nit opens with the same prologue and carries a suggestion block.** A nit is a style or taste point, usually from the standards reviewer. Start it with exactly "This is a nit / personal preference from my standards reviewer, so feel free to ignore: ", then follow with a suggestion block holding the fix, spanning the whole function if a rename needs that. A point that can't be shown as a suggestion isn't a nit, so raise it as an ordinary comment without the nit framing. This replaces the older "A nit, but" opener in the examples below.
- **Argue from the design, not the code.** State the reason as a property of the system, the way you'd say it in a design review: "a given operator build always knows which server version it deploys". Function names, constants and `file:line` are evidence, not the argument, so leave them out or put one link after the reason. A comment that walks through call chains reads like a code trace, not a reviewer's view.
- **In a follow-up reply, acknowledge in a paragraph of its own.** What the author already fixed ("The image and command come from the render's configuration now, thanks.") goes first, alone, and the remaining point starts a new paragraph, so the credit and the new ask stay visually separate.
- **One point per comment.** Drop side observations and trailing parentheticals ("(and the `opts` param is the `Lister`)"). If it's worth raising, it gets its own comment.
- **Give a longer comment a paragraph per step**: what the code does, then the consequence ("So, all 14 callers have to pass the same kind..."), then the proposal, with a blank line between paragraphs. A failure scenario of three or more steps goes in a numbered list, one step per line. A one-line change stays one or two lines.
- **Own the suggestions you attach**: "I've added a declaration in the suggestion at line 25."
- **Expand scope naturally**: "(and throughout)" when the same fix applies in multiple places.
- **Frame exploratory comments as questions**: "Do we actually expect `!ok` here ever?" for genuine uncertainty.
- **Quick approval signals**: "One question / comment but otherwise this LGTM."

Casey's edits on a drafted review show the difference:

**Drafted:** We should name this type rather than use an anonymous `struct{ name, err string }`. The declaration is in the suggestion at line 25.
**Casey:** A nit, but I find these anonymous structs to be pretty ugly.

I've added a declaration in the suggestion at line 25.

**Drafted:** ...returns either the first error or the aggregate error. We should sort the keys before looping so the error is reproducible.
**Casey:** ...returns either the first error or the aggregate error.

Not really a big deal - we can ignore this one, or sort the keys before looping so the error is reproducible.

**Drafted:** ...a mismatch silently swaps the page size on paginated results. We should have callers pass only the kind and let `applyLimit` set the page size on every path (and the `opts` param is the `Lister`, not the limit).
**Casey:** ...this replaces the lister's page size with `limitFor(kind)`.

So, all 14 callers have to pass the same kind they set, and a mismatch silently swaps the page size on paginated results.

I think it would be better if callers pass only the kind and let `applyLimit` set the page size itself.

**Drafted:** The reason given shouldn't apply, since `ComponentServer` resolves at this operator's own release via `componentAt("server", serverRelease)` in `components/images.go:107`. Is it kept for the smaller pull, or something else?
**Casey:** A given operator build always knows the version of the server it's deploying, so a newer operator shouldn't ever deploy an older server image. Is it kept for the smaller pull, or something else?
