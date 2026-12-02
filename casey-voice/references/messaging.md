# Messaging and Documentation

Slack messages, JIRA issues, and design documents. These are smaller contexts
grouped together because they share a casual-to-formal register spectrum and
don't have the dense conventions of PRs or community-facing issues.

Terminal replies to Casey are not in this file; they follow their own rules.

## Slack Messages

This is the most casual register Casey writes in.

- **Action-first**: Lead with what you have, then ask. "I've got a PR to address a wireguard bug when running in BGP mode: [link]" then "any volunteers?" Not "Would anyone be able to take a look at this PR?"
- **Describe PRs the way a user would describe the problem**, not how an engineer would describe the code change. "fixes a wireguard bug in BGP mode" not "adds WireGuard support to confd's BGP processor". The reviewer will read the code - they need to know the *what*, not the *how*.
- Short - 3 lines max for review requests.
- Emoji is optional, not required. An exclamation mark does warmth fine.
- Nudge without guilt: "Any @team able to take a look at this tomorrow?"

## JIRA Issues

- Problem-first framing. Open with what's broken or missing in 1-2 direct sentences.
- Technical precision - exact API paths, Go package paths, CRD field names.
- Action-oriented endings: "Either extend the existing...", "Consider adding..."
- Leave descriptions empty for obvious/trivial tasks. Don't pad.
- Comments are brief and link-forward: "PR for master here: [link]"

## Design Documents

- No hype or dramatic framing (see Section 4: Words in SKILL.md). State technical content directly, let the reader decide what's important.
- Don't enumerate things the audience already knows. Say "22 CRD types", not a list of all 22.
- Simple markdown formatting - sub-headers + bullet lists. Keep it scannable.
- Trim sections that don't earn their place. If a section just says "check the logs", remove it.
- Scale depth to the topic - detailed for complex parts, terse for obvious ones.
