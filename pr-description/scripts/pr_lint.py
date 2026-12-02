#!/usr/bin/env python3
"""Check a PR body against the pr-description contract.

Errors break the contract (structure, template, labels, links) and must be
fixed before the body goes up. Warnings flag verbosity and style that a human
should look at; a warning can stand if the text is right as written.

The body has two audiences. Everything above the template boilerplate is for
the human reviewer and gets the verbosity checks. The collapsed agent context
block at the end is for future AI sessions and only gets the structural ones.

Which checks apply to a repo comes from prefs.toml next to this script:
[repo."owner/name"], then [org.owner], then [defaults]. A local overlay at
~/.claude/overlays/pr-description/prefs.toml, when present, is merged on top,
so private repos and org rules stay out of this file.

Usage:
  uv run --python 3.12 pr_lint.py body.md --repo projectcalico/calico --labels docs-not-required,release-note-not-required
  uv run --python 3.12 pr_lint.py --pr https://github.com/projectcalico/calico/pull/14334
  uv run --python 3.12 pr_lint.py --show-prefs projectcalico/calico
  uv run --python 3.12 pr_lint.py --self-test
"""
import argparse
import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "casey-voice" / "scripts"))

import casey_lint

PREFS_FILE = Path(__file__).resolve().parents[1] / "prefs.toml"
OVERLAY_FILE = Path.home() / ".claude" / "overlays" / "pr-description" / "prefs.toml"

# Notes the check-release-notes CI action rejects under release-note-required.
PLACEHOLDERS = {"TBD", "TODO", "FIXME", "XXX", "WIP", "PENDING"}
NEGATIONS = {"NONE", "N/A", "NA", "NO", "NOT REQUIRED", "NO RELEASE NOTE", "NOT APPLICABLE"}

JUSTIFICATION_MAX_SENTENCES = 3
JUSTIFICATION_WARN_WORDS = 75
SENTENCE_WARN_WORDS = 35
BULLET_WARN_WORDS = 60
HUMAN_WARN_WORDS = 300
RELEASE_NOTE_WARN_WORDS = 40

TEMPLATE_START = re.compile(r"^\*\*(Release note|AI assistance):\*\*|^```release-note|^#{1,3}\s*Release Note\s*$", re.M | re.I)
RELEASE_NOTE = re.compile(r"```release-note[ \t]*\n(.*?)```", re.S)
AI_FIELD = re.compile(r"^\*\*AI assistance:\*\*[ \t]*(.*)$", re.M)
RESPONSIBILITY = "By opening this PR you take responsibility for every line in it"
AGENT_BLOCK = re.compile(
    r"<details>\s*<summary>\s*(?P<summary>[^<]*?)\s*</summary>(?P<body>.*?)</details>", re.S | re.I)
AGENT_SUMMARY = "Agent context"
HTML_COMMENT = re.compile(r"<!--.*?-->", re.S)
JIRA_KEY = re.compile(r"(?<![\w/\[-])([A-Z][A-Z0-9]+-\d+)\b")
LINK_LINE = re.compile(r"^(Fixes|Closes|Resolves|Related|Part of|Depends on|Follows)\b.*", re.I)
BULLET = re.compile(r"^\s*([-*+]|\d+[.)])\s+")
STRUCTURAL = re.compile(r"^\s*([-*+>|#<]|\d+[.)]\s|```|\*\*[^*]+:\*\*)")
TESTING_PIECE = re.compile(r"^\s*([-*+]\s+\*\*Testing\b|#{2,4}\s*Testing\b)", re.I | re.M)
BANNED_HEADERS = re.compile(r"^#{1,6}\s*(summary|test plan|testing done|changes)\s*$", re.I | re.M)

# Phrases that belong in the agent context block, not in front of the reviewer.
NARRATION = [
    (r"\b(i|we) (found|discovered|noticed|realized) (that|the)\b", "investigation narrative"),
    (r"\bturned out\b", "investigation narrative"),
    (r"\bafter (investigating|digging|debugging|some investigation)\b", "investigation narrative"),
    (r"\b(i|we) (also )?(tried|considered|looked at|explored)\b", "alternatives considered"),
    (r"\balternative(ly| approach)\b", "alternatives considered"),
    (r"\bwhy not\b", "pre-empting a question nobody asked"),
]

# casey_lint rules that are hard requirements in a PR body; the rest are style warnings.
VOICE_ERRORS = {"4.1", "4.11"}


def load_prefs(path=PREFS_FILE, overlay=OVERLAY_FILE):
    """Load prefs.toml, then merge the local overlay on top when it exists."""
    with open(path, "rb") as f:
        table = tomllib.load(f)
    if overlay and Path(overlay).exists():
        with open(overlay, "rb") as f:
            table = merge_tables(table, tomllib.load(f))
    return table


def merge_layer(base, extra):
    """Merge one prefs layer: extra's keys win, except notes, which accumulate."""
    merged = {**base, **{k: v for k, v in extra.items() if k != "notes"}}
    merged["notes"] = base.get("notes", []) + extra.get("notes", [])
    return merged


def merge_tables(base, extra):
    """Merge an overlay prefs table into the base, layer by layer, so it can add repos or extend defaults."""
    merged = {"defaults": merge_layer(base.get("defaults", {}), extra.get("defaults", {}))}
    for scope in ("org", "repo"):
        entries = dict(base.get(scope, {}))
        for name, layer in extra.get(scope, {}).items():
            entries[name] = merge_layer(entries.get(name, {}), layer)
        merged[scope] = entries
    return merged


def prefs_for(repo, table):
    """Merge the defaults, org, and repo tables for owner/name; the most specific wins, and notes accumulate."""
    owner = repo.split("/")[0] if repo else None
    layers = [table.get("defaults", {}), table.get("org", {}).get(owner, {}), table.get("repo", {}).get(repo, {})]
    merged, notes = {}, []
    for layer in layers:
        notes += layer.get("notes", [])
        merged.update({k: v for k, v in layer.items() if k != "notes"})
    merged["notes"] = notes
    return merged


def normalize(note):
    """Match the release-note CI check: upper-case, collapse whitespace, strip surrounding punctuation."""
    return re.sub(r"\s+", " ", note.strip().upper()).strip(" .!,;:")


def line_of(text, index):
    return text.count("\n", 0, index) + 1


def finding(level, rule, line, text, fix):
    return {"level": level, "rule": rule, "line": line, "text": text.strip()[:90], "fix": fix}


def sentences(text):
    return [s for s in casey_lint.SENTENCE_SPLIT.split(text.strip()) if len(s.split()) >= 3]


def strip_code(text):
    """Blank inline and fenced code so prose checks don't fire inside them, keeping line numbers."""
    text = re.sub(r"```.*?```", lambda m: "\n" * m.group(0).count("\n"), text, flags=re.S)
    return re.sub(r"`[^`\n]+`", "CODE", text)


def split_body(raw):
    """Return (human, template, agent_match) where human is the reviewer-facing prose."""
    agent = None
    for m in AGENT_BLOCK.finditer(raw):
        if AGENT_SUMMARY.lower() in m.group("summary").lower():
            agent = m
    without_agent = raw if agent is None else raw[:agent.start()] + "\n" * agent.group(0).count("\n") + raw[agent.end():]
    t = TEMPLATE_START.search(without_agent)
    human = without_agent if t is None else without_agent[:t.start()]
    human = HTML_COMMENT.sub(lambda m: "\n" * m.group(0).count("\n"), human)
    template = "" if t is None else without_agent[t.start():]
    return human, template, agent


def paragraphs(text):
    """Yield (start_line, paragraph) for each blank-line-separated block."""
    line = 1
    for block in re.split(r"\n[ \t]*\n", text):
        stripped = block.strip("\n")
        lead = len(block) - len(block.lstrip("\n"))
        if stripped.strip():
            yield line + lead, stripped
        line += block.count("\n") + 2


def check_structure(human, out):
    blocks = [(n, p) for n, p in paragraphs(human)
              if not re.match(r"^#{1,2}\s*Description\s*$", p.strip(), re.I)]
    prose_blocks = [(n, p) for n, p in blocks if not LINK_LINE.match(p.strip())]
    if not prose_blocks:
        out.append(finding("error", "structure", 1, "no description above the template",
                           "open with the justification, then the breakdown"))
        return
    n, first = prose_blocks[0]
    if STRUCTURAL.match(first) and not first.lstrip().startswith("**"):
        out.append(finding("error", "justification", n, first.splitlines()[0],
                           "open with 1-3 sentences on why this PR exists, before any list or heading"))
    else:
        sents = sentences(strip_code(first))
        if len(sents) > JUSTIFICATION_MAX_SENTENCES:
            out.append(finding("error", "justification", n, f"{len(sents)} sentences",
                               f"the justification is at most {JUSTIFICATION_MAX_SENTENCES} sentences; move detail into the breakdown"))
        words = len(strip_code(first).split())
        if words > JUSTIFICATION_WARN_WORDS:
            out.append(finding("warning", "justification", n, f"{words} words",
                               f"aim for {JUSTIFICATION_WARN_WORDS} words or fewer; say why, not how"))
    rest = "\n\n".join(p for _, p in prose_blocks[1:])
    if not re.search(r"^\s*([-*+]\s|#{3,4}\s)", rest, re.M):
        out.append(finding("error", "breakdown", n, "no breakdown after the justification",
                           "add a bullet per piece of work, each led by a bold label"))
    elif not TESTING_PIECE.search(rest):
        out.append(finding("warning", "testing", n, "no **Testing.** piece in the breakdown",
                           "say what tests cover the change, or that it is untested and why"))
    for m in BANNED_HEADERS.finditer(human):
        out.append(finding("error", "header", line_of(human, m.start()), m.group(0),
                           "drop the header; the justification opens the body"))


def check_verbosity(human, out):
    prose = strip_code(HTML_COMMENT.sub("", human))
    words = len([w for w in prose.split() if not w.startswith("http")])
    if words > HUMAN_WARN_WORDS:
        out.append(finding("warning", "length", 1, f"{words} words above the template",
                           f"aim for {HUMAN_WARN_WORDS} or fewer; move detail into the agent context block"))
    for i, line in enumerate(prose.split("\n"), start=1):
        if BULLET.match(line):
            bullet_words = len(line.split()) - 1
            if bullet_words > BULLET_WARN_WORDS:
                out.append(finding("warning", "bullet", i, line.strip(),
                                   f"{bullet_words} words; keep a piece to one or two sentences"))
        for sent in sentences(re.sub(r"https?://\S+", "URL", line)):
            if len(sent.split()) > SENTENCE_WARN_WORDS:
                out.append(finding("warning", "sentence", i, sent,
                                   f"{len(sent.split())} words; split it"))
    for pattern, what in NARRATION:
        for m in re.finditer(pattern, prose, re.I):
            out.append(finding("warning", "narration", line_of(prose, m.start()), m.group(0),
                               f"{what} goes in the agent context block"))


def check_hard_wrap(raw, out):
    """Flag a prose line that continues the one above it; lists, tables, headings, fences and link lines are exempt."""
    in_fence = False
    lines = raw.split("\n")
    for i, (cur, nxt) in enumerate(zip(lines, lines[1:]), start=1):
        if cur.lstrip().startswith("```"):
            in_fence = not in_fence
        if in_fence or not cur.strip() or not nxt.strip():
            continue
        if nxt.lstrip().startswith("```") or STRUCTURAL.match(nxt) or LINK_LINE.match(nxt):
            continue
        if cur.lstrip().startswith(("|", "#", "<", ">")):
            continue
        out.append(finding("error", "hard-wrap", i + 1, nxt,
                           "join the line to the one above; break lines only between paragraphs"))


def check_template(raw, template, prefs, out):
    """Check the boilerplate: guidance comments deleted, release-note block present, AI field and responsibility line kept."""
    for m in HTML_COMMENT.finditer(raw):
        out.append(finding("error", "template-comment", line_of(raw, m.start()), m.group(0).split("\n")[0],
                           "delete the template's guidance comment"))
    notes = RELEASE_NOTE.findall(raw)
    if prefs["release_note"] == "required" and not notes:
        out.append(finding("error", "release-note", 1, "no ```release-note block",
                           "keep the template's release-note block; use None when nothing is user-visible"))
    if prefs["release_note"] == "absent" and notes:
        out.append(finding("error", "release-note", line_of(raw, raw.find("```release-note")), "```release-note block",
                           "this repo takes no release-note block; see prefs.toml"))
    if prefs["release_note"] == "none-only" and any(normalize(n) not in NEGATIONS for n in notes):
        out.append(finding("warning", "release-note", line_of(raw, raw.find("```release-note")), "release note set",
                           "this repo doesn't publish release notes; leave the block as None"))
    for note in notes:
        if normalize(note) in PLACEHOLDERS:
            out.append(finding("error", "release-note", line_of(raw, raw.find(note)), note.strip(),
                               "write the note, or None"))
    if raw.count("<!--") > raw.count("-->"):
        out.append(finding("error", "template-comment", line_of(raw, raw.rfind("<!--")), "unclosed <!--",
                           "close it; the release-note check drops everything after an unclosed comment"))
    field = AI_FIELD.search(raw)
    if prefs["ai_field"] and field is None:
        out.append(finding("error", "ai-assistance", 1, "no **AI assistance:** field",
                           "fill in the template's AI assistance field"))
    elif field is not None:
        value = field.group(1).strip()
        if not value or value.upper() == "TBD":
            out.append(finding("error", "ai-assistance", line_of(raw, field.start()), value or "(empty)",
                               "say which AI tools helped and what they did, or None"))
        elif value != "None" and not value.startswith("Claude Code"):
            out.append(finding("warning", "ai-assistance", line_of(raw, field.start()), value,
                               "use the standard wording from references/template-and-labels.md"))
    if prefs["responsibility_line"] and RESPONSIBILITY not in raw:
        out.append(finding("error", "responsibility", 1, "responsibility line missing",
                           "keep the template's closing responsibility line verbatim"))
    if "Related:" in template:
        out.append(finding("warning", "links", 1, "Related: line inside the template area",
                           "put Fixes/Related lines above **Release note:**"))


def check_release_notes(raw, out):
    for m in RELEASE_NOTE.finditer(raw):
        note = m.group(1).strip()
        line = line_of(raw, m.start()) + 1
        if not note or normalize(note) in PLACEHOLDERS | NEGATIONS:
            continue
        if "\n" in note:
            out.append(finding("warning", "release-note", line, note.split("\n")[0],
                               "the generator joins a fence's lines into one entry; one note per fence, on one line"))
        if len(sentences(note)) > 1:
            out.append(finding("warning", "release-note", line, note, "one sentence per note; split distinct changes into separate blocks"))
        if len(note.split()) > RELEASE_NOTE_WARN_WORDS:
            out.append(finding("warning", "release-note", line, note, f"aim for {RELEASE_NOTE_WARN_WORDS} words or fewer"))
        if re.match(r"^(\w+:\s*)?Fix\b", note):
            out.append(finding("warning", "release-note", line, note, 'write "Fixes", not "Fix"'))
        if not note.endswith("."):
            out.append(finding("warning", "release-note", line, note, "end with a period"))
        ids = []
        casey_lint.check_identifiers(note, ids)
        for f in ids:
            out.append(finding("warning", "release-note", line, f["text"], "describe what the user sees, not the code"))


def check_links(raw, agent, prefs, out):
    visible = HTML_COMMENT.sub("", raw if agent is None else raw[:agent.start()] + raw[agent.end():])
    visible = re.sub(r"```.*?```", "", visible, flags=re.S)
    visible = re.sub(r"`[^`\n]+`", "", visible)

    # Bare ticket keys only matter when the prefs name a JIRA site to link them to.
    jira = prefs.get("jira_url", "")
    for m in JIRA_KEY.finditer(visible) if jira else []:
        before = visible[max(0, m.start() - 1):m.start()]
        after = visible[m.end():m.end() + 2]
        if before == "[" and after.startswith("]("):
            continue
        if jira in visible[max(0, m.start() - len(jira)):m.start()]:
            continue
        out.append(finding("error", "jira-link", line_of(visible, m.start()), m.group(1),
                           f"link it: [{m.group(1)}]({jira}{m.group(1)})"))
    private = prefs.get("private_repos", [])
    if prefs["public"] and private:
        pattern = r"github\.com/(" + "|".join(re.escape(r) for r in private) + r")\b"
        for m in re.finditer(pattern, raw, re.I):
            out.append(finding("error", "private-link", line_of(raw, m.start()), m.group(0),
                               "never link a private repo from a public one; summarize inline"))


def settings_attribution(path=Path.home() / ".claude" / "settings.json"):
    """The PR attribution line Claude Code appends from settings.json's attribution.pr, or None when unset or unreadable."""
    try:
        value = json.loads(path.read_text()).get("attribution", {}).get("pr")
    except (OSError, ValueError, AttributeError):
        return None
    return value.strip() if isinstance(value, str) and value.strip() else None


def check_agent_block(raw, agent, prefs, out, attribution=None):
    """The agent context block is collapsed in <details>, comes last, holds no release-note fence, and appears only where prefs allow.

    The one exception to coming last is the attribution line from settings.json, which Claude Code appends after everything else."""
    plain = re.search(r"^#{1,6}\s*(agent|ai) context\b", raw, re.I | re.M)
    if plain and (agent is None or plain.start() < agent.start()):
        out.append(finding("error", "agent-context", line_of(raw, plain.start()), plain.group(0),
                           f"wrap it in <details><summary>{AGENT_SUMMARY}</summary> so reviewers see it collapsed"))
    if agent is None:
        if prefs["agent_context"] == "expected":
            out.append(finding("warning", "agent-context", 1, "no agent context block",
                               "add one unless the PR is trivial (typo, version bump, generated files)"))
        return
    if prefs["agent_context"] == "never":
        out.append(finding("error", "agent-context", line_of(raw, agent.start()), "agent context block",
                           "this repo's prefs say no agent context block; drop it"))
    body = agent.group("body")
    if "```release-note" in body:
        out.append(finding("error", "agent-context", line_of(raw, agent.start()), "release-note fence inside the block",
                           "release-note fences belong only in the template; release tooling reads every one"))

    # Allow only the configured attribution line after the block. Link reference definitions
    # don't render, and integrations such as JIRA's append them on their own, so skip those too.
    tail = re.sub(r"^\[[^\]]+\]:\s*\S+.*$", "", raw[agent.end():], flags=re.M).strip()
    if tail and tail != attribution:
        out.append(finding("error", "agent-context", line_of(raw, agent.end()), "content after the agent context block",
                           "the agent context block is the last thing in the body"))
    if not re.match(r"\s*\n\s*\n", body):
        out.append(finding("error", "agent-context", line_of(raw, agent.start()), "no blank line after </summary>",
                           "GitHub renders markdown inside <details> only after a blank line"))


def check_labels(raw, labels, prefs, out):
    """Match the docs-* and release-note-* labels to the note the way the OSS CI label check does. Skipped when labels are unknown."""
    if not prefs["label_pairs"] or labels is None:
        return
    notes = [normalize(n) for n in RELEASE_NOTE.findall(raw)]
    real = [n for n in notes if n and n not in PLACEHOLDERS | NEGATIONS]
    docs_labels = [l for l in labels if l.startswith("docs-")]
    note_labels = [l for l in labels if l.startswith("release-note-")]
    if len(docs_labels) != 1:
        out.append(finding("error", "labels", 1, f"docs labels: {docs_labels or 'none'}",
                           "set exactly one of docs-pr-required, docs-not-required, docs-completed"))
    if len(note_labels) != 1:
        out.append(finding("error", "labels", 1, f"release-note labels: {note_labels or 'none'}",
                           "set exactly one of release-note-required, release-note-not-required"))
    if "release-note-required" in labels and not real:
        out.append(finding("error", "labels", 1, "release-note-required with no note",
                           "CI fails None under release-note-required; write the note, or switch labels"))
    if "release-note-not-required" in labels and real:
        out.append(finding("error", "labels", 1, "release-note-not-required with a real note",
                           "switch to release-note-required, or set the note to None"))


def check_voice(human, out):
    """Run casey_lint's prose rules on the reviewer-facing text, promoting VOICE_ERRORS to errors."""
    for f in casey_lint.lint(human, "prose"):
        if f["rule"] == "7.1":
            continue
        level = "error" if f["rule"] in VOICE_ERRORS else "warning"
        out.append(finding(level, f"voice-{f['rule']}", f["line"], f["text"], f["fix"]))
    ids = []
    casey_lint.check_identifiers(human, ids)
    for f in ids:
        out.append(finding("warning", "identifier", f["line"], f["text"],
                           "describe the behavior; code names go in the agent context block"))


def lint(raw, repo=None, labels=None, table=None, attribution=...):
    """Return findings sorted errors first. repo picks the prefs; labels=None skips the label checks.

    attribution is the line allowed after the agent context block; it defaults to settings.json's attribution.pr."""
    if attribution is ...:
        attribution = settings_attribution()
    raw = raw.replace("\r\n", "\n")
    prefs = prefs_for(repo, load_prefs() if table is None else table)
    out = []
    if repo is None:
        out.append(finding("warning", "repo", 1, "no repo given", "pass --repo so its prefs apply; using [defaults]"))
    human, template, agent = split_body(raw)
    check_structure(human, out)
    check_verbosity(human, out)
    check_voice(human, out)
    check_hard_wrap(raw, out)
    check_template(raw, template, prefs, out)
    check_release_notes(raw, out)
    check_links(raw, agent, prefs, out)
    check_agent_block(raw, agent, prefs, out, attribution)
    check_labels(raw, labels, prefs, out)
    for m in re.finditer(r"\bTODO:", raw):
        out.append(finding("error", "todo", line_of(raw, m.start()), raw[m.start():].split("\n")[0],
                           "the writer left a missing fact; supply it or cut the sentence"))
    m = casey_lint.ATTRIBUTION.search(raw)
    if m:
        out.append(finding("error", "attribution", line_of(raw, m.start()), m.group(0), "never include AI attribution"))
    out.sort(key=lambda f: (f["level"] != "error", f["line"]))
    return out


def fetch_pr(url):
    m = re.match(r"https://github\.com/([^/]+/[^/]+)/pull/(\d+)", url)
    if not m:
        sys.exit(f"not a PR URL: {url}")
    data = json.loads(subprocess.check_output(
        ["gh", "pr", "view", m.group(2), "--repo", m.group(1), "--json", "body,labels"]))
    return data["body"], m.group(1), [l["name"] for l in data["labels"]]


def report(findings):
    errors = [f for f in findings if f["level"] == "error"]
    for f in findings:
        print(f"{f['level']:<7} {f['line']:>4}  {f['rule']:<16} {f['text']}")
        print(f"{'':>13}  {'':<16} -> {f['fix']}")
    print(f"\n{len(errors)} error(s), {len(findings) - len(errors)} warning(s).")
    if not findings:
        print("clean: the countable rules pass. Whether the justification says why still needs judgment.")
    return 1 if errors else 0


TEMPLATE_TAIL = (
    "**Release note:**\n```release-note\n{note}\n```\n\n"
    "**AI assistance:** Claude Code (Claude Opus 5.5) wrote the change and this description; I reviewed every line.\n\n"
    "By opening this PR you take responsibility for every line in it, and you agree to explain the change "
    "yourself during review rather than routing review comments back through an agent. See [AI_POLICY.md](../AI_POLICY.md).\n"
)
AGENT_TAIL = "\n<details>\n<summary>Agent context</summary>\n\n**Decisions**\n\n- Chose X over Y because Z.\n\n</details>\n"
GOOD = (
    "This PR fixes benign BIRD warnings that appear when both IPIP and VXLAN pools exist. "
    "Confd rendered one filter per pool, so a shared CIDR produced duplicate filters.\n\n"
    "- **Filter rendering.** Confd now de-duplicates filters by CIDR before rendering the template.\n"
    "- **Testing.** A new confd template test covers an IPIP and a VXLAN pool with the same CIDR.\n\n"
    "Fixes #123\n\n" + TEMPLATE_TAIL.format(note="Fixes duplicate BIRD filter warnings when IPIP and VXLAN pools overlap.")
    + AGENT_TAIL
)

SELF_TESTS = [
    ("justification", GOOD.replace("Confd rendered one", "One. Two three four. Five six seven. Confd rendered one")),
    ("breakdown", GOOD.replace("- **Filter rendering.**", "**Filter rendering.**").replace("- **Testing.**", "**Testing.**")),
    ("testing", GOOD.replace("- **Testing.** A new", "- **Tests.** A new")),
    ("hard-wrap", GOOD.replace("pools exist. ", "pools exist.\n")),
    ("template-comment", "<!-- Describe your changes -->\n" + GOOD),
    ("release-note", GOOD.replace("Fixes duplicate BIRD", "TBD").replace(" filter warnings when IPIP and VXLAN pools overlap.", "")),
    ("release-note", GOOD.replace("Fixes duplicate BIRD", "Fix duplicate BIRD")),
    ("ai-assistance", GOOD.replace("Claude Code (Claude Opus 5.5) wrote the change and this description; I reviewed every line.", "TBD")),
    ("jira-link", GOOD.replace("Fixes #123", "Part of CORE-1234")),
    ("private-link", GOOD.replace("Fixes #123", "See https://github.com/acme/private/pull/1")),
    ("agent-context", GOOD.replace("<details>\n<summary>Agent context</summary>\n", "## Agent context\n").replace("</details>\n", "")),
    ("agent-context", GOOD.replace("<summary>Agent context</summary>\n\n", "<summary>Agent context</summary>\n")),
    ("header", "## Summary\n\n" + GOOD),
    ("narration", GOOD.replace("Confd rendered one", "After investigating, confd rendered one")),
    ("identifier", GOOD.replace("de-duplicates filters", "de-duplicates `kernelFilterForIPPools`")),
    ("voice-4.1", GOOD.replace("pools exist. ", "pools exist — ")),
    ("labels", (GOOD, ["docs-not-required", "release-note-not-required"])),
    ("labels", (GOOD.replace("Fixes duplicate BIRD filter warnings when IPIP and VXLAN pools overlap.", "None"),
                ["docs-not-required", "release-note-required"])),
    ("attribution", GOOD + "\nCo-Authored-By: Claude\n"),
    ("release-note", GOOD.replace("Fixes duplicate BIRD filter warnings when IPIP and VXLAN pools overlap.", "TODO")),
    ("todo", GOOD.replace("A new confd template test", "TODO: which test. A new confd template test")),
    ("release-note", GOOD.replace("Fixes duplicate BIRD filter", "Fixes duplicate BIRD\nfilter")),
    ("template-comment", GOOD.replace("Fixes #123", "<!-- stray")),
    ("labels", (GOOD.replace("Fixes duplicate BIRD filter warnings when IPIP and VXLAN pools overlap.", "N/A"),
                ["docs-not-required", "release-note-required"])),
    ("agent-context", GOOD + "\nSomething else\n"),
]


# Checks that depend on the repo's prefs: (expected rule, repo, body).
REPO_TESTS = [
    ("release-note", "tigera/docs", GOOD),
    ("agent-context", "kubernetes/kubernetes", GOOD),
    ("agent-context", "projectcalico/calico", GOOD.replace(AGENT_TAIL, "")),
    ("private-link", "tigera/operator", GOOD.replace("Fixes #123", "See https://github.com/acme/designs/pull/1")),
]

# Bodies that must lint clean for their repo: (repo, body, labels).
REPO_CLEAN = [
    ("acme/private", GOOD.replace("Fixes duplicate BIRD filter warnings when IPIP and VXLAN pools overlap.", "None")
     + "\nme@example.com\n\n[EV-1]: https://example.atlassian.net/browse/EV-1?atlOrigin=x\n", None),
    ("acme/private",
     GOOD.replace("Fixes duplicate BIRD filter warnings when IPIP and VXLAN pools overlap.", "None"), None),
    ("acme/private", GOOD.replace("Fixes #123", "See https://github.com/acme/designs/pull/1")
     .replace("Fixes duplicate BIRD filter warnings when IPIP and VXLAN pools overlap.", "None"), None),
]


# A private org layered over the shipped prefs, so the self-test never depends on a local overlay.
TEST_OVERLAY = """
[defaults]
private_repos = ["acme/private", "acme/designs"]
jira_url = "https://example.atlassian.net/browse/"

[org.acme]
agent_context = "expected"
public = false

[repo."acme/private"]
release_note = "required"
label_pairs = true
ai_field = true
responsibility_line = true
"""


def self_test():
    table = merge_tables(load_prefs(overlay=None), tomllib.loads(TEST_OVERLAY))
    failures = 0
    for rule, repo, body in REPO_TESTS:
        got = {f["rule"] for f in lint(body, repo, table=table, attribution=None)}
        if rule not in got:
            print(f"FAIL expected {rule} for {repo}, got {sorted(got)}")
            failures += 1
    for repo, body, labels in REPO_CLEAN:
        got = lint(body, repo, labels, table=table, attribution="me@example.com")
        if got:
            print(f"FAIL expected clean for {repo}, got {got}")
            failures += 1
    clean = lint(GOOD, "projectcalico/calico", ["docs-not-required", "release-note-required"], table=table, attribution=None)
    if clean:
        print(f"FAIL expected the good body to be clean, got {clean}")
        failures += 1
    for rule, case in SELF_TESTS:
        body, labels = case if isinstance(case, tuple) else (case, None)
        got = {f["rule"] for f in lint(body, "projectcalico/calico", labels, table=table, attribution="me@example.com")}
        if rule not in got:
            print(f"FAIL expected {rule}, got {sorted(got)}")
            failures += 1
    total = len(SELF_TESTS) + len(REPO_TESTS) + len(REPO_CLEAN) + 1
    print(f"self-test: {total - failures}/{total} passed")
    return 1 if failures else 0


def main():
    p = argparse.ArgumentParser(description="PR body linter for the pr-description skill")
    p.add_argument("file", nargs="?", help="body file, or - for stdin")
    p.add_argument("--repo", help="owner/name, which picks the repo's prefs from prefs.toml")
    p.add_argument("--show-prefs", metavar="OWNER/NAME", help="print the merged prefs for a repo and exit")
    p.add_argument("--labels", help="comma-separated labels the PR will carry")
    p.add_argument("--pr", help="lint a live PR's body and labels by URL")
    p.add_argument("--json", action="store_true")
    p.add_argument("--self-test", action="store_true")
    args = p.parse_args()

    if args.self_test:
        sys.exit(self_test())
    if args.show_prefs:
        json.dump(prefs_for(args.show_prefs, load_prefs()), sys.stdout, indent=2)
        sys.stdout.write("\n")
        sys.exit(0)
    if args.pr:
        raw, repo, labels = fetch_pr(args.pr)
    elif args.file:
        raw = sys.stdin.read() if args.file == "-" else open(args.file, encoding="utf-8").read()
        repo = args.repo
        labels = args.labels.split(",") if args.labels is not None else None
    else:
        p.error("give a file, - for stdin, or --pr <url>")
    findings = lint(raw, repo, labels)
    if args.json:
        json.dump(findings, sys.stdout)
        sys.stdout.write("\n")
        sys.exit(1 if any(f["level"] == "error" for f in findings) else 0)
    sys.exit(report(findings))


if __name__ == "__main__":
    main()
