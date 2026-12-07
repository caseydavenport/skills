# Claude Code skills

Casey Davenport's Claude Code skills for Go code standards, PR review, PR descriptions, a personal writing voice, design review, multiple-choice grilling, and benchmarks. The repo is one Claude Code plugin, `caseydavenport`, so every skill and agent here is named `caseydavenport:<name>`.

## Prerequisites

- `jq`, for `make install`.
- `go` 1.26, `uv` and Python 3.12, for the linters and `make test`.
- `gh`, for the PR skills.
- The `gh-stack` extension for `gh`, for the gh-stack skill.

## Install

In Claude Code, add this repo as a marketplace and install the plugin from it:

```
/plugin marketplace add caseydavenport/skills
/plugin install caseydavenport@caseydavenport
```

`/plugin update caseydavenport@caseydavenport` picks up new versions. The skills read `FAUX-PAS.md` from the plugin itself, so nothing else is needed. `GO.md` is the Go standards document the review skills encode; read it in the repo, or link it with `make install` below so your own CLAUDE.md can point at it.

## Setup from a checkout

To edit the skills and see changes without reinstalling, load them from a clone instead:

```bash
git clone https://github.com/caseydavenport/skills.git ~/repos/caseydavenport-skills
make -C ~/repos/caseydavenport-skills install
```

Then add the checkout to the `env` block of `~/.claude/settings.json`, so every session loads the plugin. Separate several plugin directories with colons. Don't also install it from the marketplace, or the skills load twice.

```json
"env": { "CLAUDE_CODE_PLUGIN_DIRS": "~/repos/caseydavenport-skills" }
```

`make install` links `GO.md` and `FAUX-PAS.md` into `~/.claude/` and `bin/` into `~/bin`. `FAUX-PAS.md` catalogs the habits that make text read as AI-written, and `casey_lint.py` flags the countable ones as `FP` rules. `make test` runs the linters' self-tests, and `make list` shows any skill folder the manifest is missing.

## Skills

| Skill | What it does |
|-------|--------------|
| standards-review | Diff-scoped Go linter plus a judgment checklist for the standards in `GO.md` |
| pr | One skill per PR job. `describe` writes and lints PR bodies, labels and release notes with the `pr_lint.py` checker. `review` and `re-review` turn `/code-review`, the standards pass, a gated architecture pass and a checklist into a pending GitHub review. `feedback` addresses review comments on your own PR |
| casey-voice | Casey's writing style for commits, PRs, review comments, issues and design docs, with the `casey_lint.py` checker |
| design-review | Review someone else's design for a simpler architecture, then grill the user until both understand it |
| grill-me | Interview you about a plan or design one multiple-choice question at a time, until you share an understanding (user-invoked) |
| benchmark | Build a benchmark suite, profile it, and propose ideal and pragmatic fixes |
| gh-stack | Manage stacked PRs with `gh stack` |

## Agents

| Agent | What it does |
|-------|--------------|
| standards-reviewer | Runs standards-review in a fresh context, in fix or report mode |
| architecture-reviewer | Judges a PR's module design with the deep-module vocabulary from `mattpocock-skills:codebase-design`, which must be installed; pr review mode runs it only when `arch_gate.py` fires |
| casey-voice-writer | Drafts text in Casey's voice in a fresh context, so casey-voice never loads in the main session |

## Local overlays

Rules that only apply to private repos stay out of this repo. A skill reads its overlay when the file exists, and the overlay wins over the shared skill:

| File | Read by |
|------|---------|
| `~/.claude/overlays/pr.md` | pr, a section per mode: label-bot rules and hand-offs, extra review checklist items, and what runs after a feedback push |
| `~/.claude/overlays/pr/prefs.toml` | `pr_lint.py`, merged over `pr/prefs.toml` |
| `~/.claude/overlays/standards-review/lint.json` | `lint.py`, extra generated paths and per-repo rule exemptions |
| `~/.claude/overlays/gh-stack.md` | gh-stack, local CI and PR-board rules |

## Comment hook

`casey-voice/scripts/comment_hook.py` is a PostToolUse hook that enforces the comment length and layout rules on code Claude just wrote. It reads the hook payload on stdin, lints the edited `.go`, `.py` or `.sh` file with `casey_lint.py --type comment`, and reports only rule 6 findings on lines changed since `HEAD`. It exits 2 on a finding, which feeds the findings back to Claude to fix. Wire it into `~/.claude/settings.json` with a matcher for the file-writing tools:

```json
"hooks": {
  "PostToolUse": [
    {
      "matcher": "Edit|Write|MultiEdit",
      "hooks": [
        { "type": "command", "command": "python3 ~/repos/caseydavenport-skills/casey-voice/scripts/comment_hook.py" }
      ]
    }
  ]
}
```

## License

Apache-2.0. See [LICENSE](LICENSE).
