#!/usr/bin/env python3
"""Deterministic casey-voice violation counter.

Catches the mechanical rules a regex can see: emdashes, AI filler, flattery,
buzzwords, British spellings, AI attribution, banned PR headers, "I" openers,
repeated bullet openings, commit-message conventions, and code comment length.

Known ceiling: this is a regex pass, not a judgment. It cannot see whether a
draft narrates its investigation (1.5), over-explains (1.1), or hedges well
(2.4). A clean run is not a passing draft, it just means the countable rules
are satisfied. Untouchables (code blocks, inline code, blockquotes, URLs) are
stripped before every prose check.

Usage:
  python3 casey_lint.py --type pr draft.md
  python3 casey_lint.py --type review comment.md
  python3 casey_lint.py --type comment pkg/foo/bar.go
  cat msg.txt | python3 casey_lint.py --type slack -
  python3 casey_lint.py --self-test
"""
import argparse
import json
import re
import sys

TYPES = ("prose", "pr", "review", "commit", "comment", "issue", "slack", "doc", "release-note")

# Sentence budgets by artifact class. None means "no countable budget".
BUDGETS = {
    "pr": 4,
    "review": None,  # one review comment; check_review caps paragraphs instead
    "issue": 4,
    "release-note": 1,
    "prose": None,
    "commit": None,
    "comment": None,
    "slack": None,
    "doc": None,
}

EMDASH = re.compile(r"[—–]")
# 5.10: ASCII arrows in prose. Code blocks, inline code, and quotes are
# blanked out before this runs, so Go channel ops and shell redirects survive.
ARROW = re.compile(r"-{1,2}>|=>")
# ASCII double hyphen used as a dash, not a CLI flag and not a YAML separator.
ASCII_DASH = re.compile(r"(?<![-\w])--(?![-\w])|\w--\w")

FILLER = [
    (r"\bgreat question\b", "delete"),
    (r"\bthat's a great point\b", "delete"),
    (r"\b(it'?s|it is) worth noting\b", "delete"),
    (r"\bit should be mentioned\b", "delete"),
    (r"\blet'?s (dive|delve) into\b", "delete"),
    (r"\blet'?s take a look\b", "delete"),
    (r"\bthe key insight\b", "delete, state the content"),
    (r"\bmost importantly\b", "delete"),
    (r"\bthis is the trickiest part\b", "delete"),
    (r"\bgenuinely\b", "delete"),
]
# 1.5: openers that announce the investigation instead of reporting it.
# Sentence-anchored, so the same words mid-draft are fine.
INVESTIGATION = [
    (r"\bdug into (it|this|that)\b", "delete, open with the finding"),
    (r"\b(did|done) some digging\b", "delete, open with the finding"),
    (r"\b(took|had) a (quick )?look\b", "delete, open with the finding"),
    (r"\bspent some time (on|with|looking)\b", "delete, open with the finding"),
    (r"\bwent (and )?(looked|digging)\b", "delete, open with the finding"),
    (r"\blooked into (it|this|that)\b", "delete, open with the finding"),
]
# 1.11: openers that announce the answer instead of stating it. First line only,
# since "turns out" mid-paragraph is usually carrying a real fact.
REVEAL = [
    (r"^found it\b", "delete, open with the answer"),
    (r"^(so |and |as )?it turns out\b", "delete, open with the answer"),
    (r"^turns out\b", "delete, open with the answer"),
    (r"^here'?s the (thing|kicker|catch)\b", "delete, open with the answer"),
    (r"^(good|bad) news[,:]", "delete, open with the answer"),
    (r"^mystery solved\b", "delete, open with the answer"),
    (r"^[^.\n]{0,60}, and it'?s not\b", "state the answer, drop the reveal"),
]
# 2.9: announcing your own candor, anywhere in the draft, not only the opener.
CANDOR = [
    (r"\b(i|we) (want|need) to be (straight|honest|frank|blunt|candid)\b", "delete, state the finding"),
    (r"\b(i'?ll|i will|let me|let'?s) be (straight|honest|frank|blunt|candid)\b", "delete, state the finding"),
    (r"\bto be (straight|blunt|candid|honest) (with you|about (it|this|that))\b", "delete, state the finding"),
    (r"\bbeing (straight|honest|blunt) (with you|about (it|this|that))\b", "delete, state the finding"),
    (r"\b(in|for) full transparency\b", "delete, state the finding"),
    (r"\bnot going to sugar-?coat\b", "delete, state the finding"),
    (r"\bcandidly,", "delete, state the finding"),
    (r"\bhonest assessment\b", "delete, state the finding"),
]
# 1.10: handing the reader back the concern they raised.
ECHO = [
    (r"\bwhich is (exactly|precisely) (the|what)[^.\n]{0,40}\byou'?re\b", "delete"),
    (r"\bexactly the [^.\n]{0,30}\byou'?re (worried|concerned) about\b", "delete"),
    (r"\bas you (suspected|thought|guessed|feared|called out|flagged)\b", "delete"),
    (r"\bto your point\b", "delete"),
    (r"\bthat'?s the [^.\n]{0,30}\byou (mentioned|flagged|raised|asked about)\b", "delete"),
    (r"\bwhich is what you (were )?(worried|asking) about\b", "delete"),
]
FLATTERY = [
    (r"\bnails it\b", "state the finding instead"),
    (r"\bgood catch\b", "state the finding instead"),
    (r"\bgood instinct\b", "state the finding instead"),
    (r"\byou'?re absolutely right\b", "state the finding instead"),
    (r"\bspot on\b", "state the finding instead"),
]
BUZZWORDS = [
    (r"\brobust\b", "delete, or give the measurable property"),
    (r"\bcomprehensive(ly)?\b", "delete"),
    (r"\bleverag(e|es|ed|ing)\b", "use"),
    (r"\butiliz(e|es|ed|ing)\b", "use"),
    (r"\bstreamlin(e|es|ed|ing)\b", "make simpler, make faster"),
    (r"\bperformant\b", "give the number"),
    (r"\bsynergi[sz]e\b", "plain technical English"),
    (r"\bcircle back\b", "plain technical English"),
]
# 4.7: figurative phrases with a literal action hiding behind them.
IDIOMS = [
    (r"\bget the ball rolling\b", "name the first step"),
    (r"\bon the same page\b", "say what you agree on"),
    (r"\bmov(e|ing) the needle\b", "name the measurable change"),
    (r"\btouch base\b", "say what you want from them"),
    (r"\blow[- ]hanging fruit\b", "name the change"),
    (r"\bboil(s|ing)? down to\b", "just state the claim"),
]
# 4.5: dramatic or inflated framing where the plain fact is shorter.
DRAMATIC = [
    (r"\bunbounded memory growth\b", "memory leaks"),
    (r"\bfundamentally broken\b", "broken"),
    (r"\bload[- ]bearing\b", "name what depends on it, or delete"),
]

# 4.12: singling one item out as "the one that..." instead of stating the claim.
THE_ONE = [
    (r"\b(is|are|was|were|'s|'re) the ones? (that|which|who|to|i'?d|we'?d|you'?d)\b",
     "hard stop: state the plain claim"),
    (r"\bthe ones? (that'll|that'd|to watch|to worry about|that matters?)\b",
     "hard stop: state the plain claim"),
]

# 4.13: effort estimates Casey didn't ask for.
_QTY = r"(a|an|half a|one|two|three|four|five|a few|a couple( of)?|\d+(\.\d+)?)"
_UNIT = r"(hours?|days?|weeks?|sprints?|afternoons?|mornings?)"
ESTIMATE = [
    (r"\b" + _QTY + r"\s+" + _UNIT + r"\s+(of (work|effort|dev)|all in|to (fix|implement|land|build|write|finish))\b",
     "hard stop: delete unless Casey asked for an estimate"),
    (r"\b(about|roughly|around|maybe|probably)\s+" + _QTY + r"\s+" + _UNIT + r"\b(?! ago)",
     "hard stop: delete unless Casey asked for an estimate"),
    (r"\b(should|would|will|could) take (about |roughly |around |maybe )?" + _QTY + r"\s+" + _UNIT + r"\b",
     "hard stop: delete unless Casey asked for an estimate"),
    (r"\ball in\b", "hard stop: delete unless Casey asked for an estimate"),
]
INFLATED = [
    (r"^\s*ensure\b", "make sure (fine in code, not as a prose opener)"),
]

# FP rules: AI writing tells from FAUX-PAS.md at the repo root. Each table holds
# phrase forms that rarely appear in human technical prose, so a hit is worth a rewrite.

# FP1: chatbot-to-user residue.
FP_CHATBOT = [
    (r"\b(i )?hope (this|that|it) helps\b", "delete, stop when the content ends"),
    (r"\blet me know if (you|there'?s|anything)\b", "delete, or make one concrete offer"),
    (r"\bfeel free to (reach out|ask|contact|get in touch|let me know)\b", "delete"),
    (r"\b(i'?m|i am|i'?d be|i would be) happy to (help|clarify|assist|answer)\b", "delete"),
    (r"\bwould you like me to\b", "delete, or make one concrete offer"),
    (r"\bas an ai\b", "delete"),
    (r"\bas of my (last|latest) (knowledge )?(update|training)\b", "say what you checked and when"),
    (r"\bknowledge cut-?off\b", "say what you checked and when"),
    (r"\bapologi[sz]e for (any|the) (confusion|inconvenience)\b", "state the correction"),
    (r"^(certainly|absolutely|of course)[!,.]", "start with the answer"),
    (r"\[(insert|add|your) [^\]\n]{1,40}\]", "fill in the placeholder or delete it"),
]

# FP1 residue that lives in URLs and markup, so it is checked on raw text.
FP_ARTIFACTS = re.compile(
    r"utm_source=(chatgpt|openai|copilot)|oaicite|oai_citation|turn\d+search\d+|"
    r"contentReference\[|\[attached_file:\d+\]", re.I)

# FP2: vocabulary measured at many times its human rate in LLM text.
FP_VOCAB = [
    (r"\bdelv(e|es|ed|ing)\b", "look at, read, or delete"),
    (r"\bdeep[- ]dive\b", "look at, read, or delete"),
    (r"\bunderscor(ed|ing)\b", "show, or state the fact"),
    (r"\bunderscores (the|that|how|why|its|their|our|a|an)\b", "show, or state the fact"),
    (r"\bshowcas(e|es|ed|ing)\b", "show"),
    (r"\btestament\b", "name the actual thing"),
    (r"\btapestr(y|ies)\b", "name the actual thing"),
    (r"\brealms?\b", "name the actual thing"),
    (r"\bpivotal\b", "say what breaks without it"),
    (r"\bintricac(y|ies)\b|\bintricate(ly)?\b", "say what makes it hard"),
    (r"\bmultifaceted\b", "name the facets"),
    (r"\bmeticulous(ly)?\b", "say what was done, or delete"),
    (r"\bcommendable\b", "say what was good, or delete"),
    (r"\bvibrant\b", "delete"),
    (r"\bgroundbreaking\b|\bgame[- ]changer\b", "say what changed"),
    (r"\bfoster(s|ed|ing)?\b", "build, encourage"),
    (r"\bbolster(s|ed|ing)?\b", "strengthen"),
    (r"\bgarner(s|ed|ing)?\b", "get"),
    (r"\bseamless(ly)?\b", "say what doesn't break"),
    (r"\binterplay\b", "say how one affects the other"),
    (r"\bembark(s|ed|ing)?\b", "start"),
    (r"\bdependable\b", "say what it does reliably"),
    (r"\bever[- ]evolving\b|\bfast[- ]paced\b", "delete"),
]

# FP3: inflated significance and stock framing.
FP_SIGNIFICANCE = [
    (r"\b(stands?|serves?) as a (testament|reminder|reflection)\b", "state the fact without the frame"),
    (r"\bplay(s|ed|ing)? an? (crucial|pivotal|vital|key|significant|central|critical|important) role\b",
     "say what it does and the consequence"),
    (r"\bmarks? an? (pivotal|significant|major|important|key) (moment|shift|milestone|turning point)\b",
     "state the change"),
    (r"\bin today'?s [^.\n]{0,25}\bworld\b", "delete"),
    (r"\bat the intersection of\b", "name the actual relation"),
    (r"\bunlock(s|ed|ing)? the (full )?potential\b", "name the concrete next thing it enables"),
    (r"\bpav(e|es|ed|ing) the way\b", "name the concrete next thing it enables"),
    (r"\bindelible\b|\bdeeply rooted\b|\benduring legacy\b", "delete"),
    (r"\bnavigat(e|es|ing) the (complexit|intricac|challenges)", "handle, and name what"),
    (r"\b(evolving|shifting|changing) landscape\b", "name the actual thing"),
]

# FP4: grander verbs in place of plain "is".
FP_COPULA = [
    (r"\b(serves|stands|functions) as (a|an|the)\b", "is"),
    (r"\bboasts?\b", "has"),
]

# FP5: negative parallelism, denying a claim nobody made.
FP_NEGATION = [
    (r"\bnot (just|only|merely|simply) [^.!?\n]{1,60}?[,;]?\s*\b(but|it'?s|they'?re|it is)\b",
     "state the positive claim"),
    (r"\b(it|this|that)('s| is| was) not (about )?[^.!?\n]{1,50}[.;,:]\s*(it|this|that)('s| is| was)\b",
     "state the positive claim"),
    (r"\b(it|this|that) (isn'?t|wasn'?t) (about )?[^.!?\n]{1,50}[.;,:]\s*(it|this|that)('s| is| was)\b",
     "state the positive claim"),
    (r"\bno \w+( \w+)?, no \w+( \w+)?, (just|only)\b", "state the positive claim"),
    (r"\bshould be (treated|understood|read|seen) as\b[^.\n]{0,60}\brather than\b", "state the claim"),
    (r"\bdoes not establish\b", "state what it does show"),
]

# FP6: a fact trailing into an editorializing participle clause.
FP_TRAILING = [
    (r",\s+(highlighting|underscoring|emphasi[sz]ing|showcasing|signal(l)?ing|symboli[sz]ing|"
     r"cementing|solidifying|reinforcing|paving the way)\b",
     "cut the tail, or make it a sentence with a reason"),
]

# FP8: signposts, rhetorical reveals, and wrap-up openers.
FP_SIGNPOST = [
    (r"\blet'?s break (it|this|that) down\b", "delete"),
    (r"\bhere'?s (why|what you need to know)\b", "delete, the next sentence is the content"),
    (r"\bit'?s important to (note|remember|understand)\b", "delete"),
    (r"(^|[.!?,]\s+)(the|and the|so the) (result|answer|catch|fix|problem|kicker|culprit|twist|"
     r"takeaway|upshot|verdict)\?", "state the result"),
    (r"\bwhy does (this|that|it) matter\?", "state the consequence"),
    (r"(^|[.!?:]\s+)(this|that) matters\b|\bwhy (this|that|it) matters\b", "state the consequence"),
    (r"\blooking ahead\b", "name the follow-up"),
    (r"(^|[.!?]\s+)(in summary|in conclusion|to summari[sz]e|to sum up|all in all|"
     r"at the end of the day)\b", "delete, end on the last real point"),
    (r"(^|[.!?]\s+)(ultimately|moreover|furthermore|additionally|notably),", "delete the transition"),
]

# FP9: ritual hedging and vague sourcing.
FP_HEDGE = [
    (r"\bbased on (the )?(available|limited) information\b", "say exactly what you couldn't verify"),
    (r"\bwhile specific details\b", "say exactly what you couldn't verify"),
    (r"\bis not (widely|extensively|publicly) documented\b", "say exactly what you couldn't verify"),
    (r"\b(experts|observers|critics) (say|argue|agree|believe|note)\b", "name the source"),
    (r"\bit is widely (considered|regarded|accepted|believed)\b", "name the source"),
]

# FP10: curly quotes in text that should be plain.
FP_CURLY = re.compile(r"[“”‘’]")

FP_TABLES = [
    ("FP1", FP_CHATBOT), ("FP2", FP_VOCAB), ("FP3", FP_SIGNIFICANCE), ("FP4", FP_COPULA),
    ("FP5", FP_NEGATION), ("FP6", FP_TRAILING), ("FP8", FP_SIGNPOST), ("FP9", FP_HEDGE),
]


def _swap(old, new):
    """Return a converter replacing the last `old` in a word, keeping its leading capital."""
    def convert(word):
        i = word.lower().rfind(old)
        out = word[:i] + new + word[i + len(old):]
        return out[:1].upper() + out[1:] if word[:1].isupper() else out
    return convert


def _re_to_er(word):
    stem, _, tail = word.lower().rpartition("re")
    return word[:len(stem)] + "er" + {"": "", "s": "s", "d": "ed"}[tail]


# 4.11: British spellings. Stems are listed explicitly because a generic -ise
# or -our rule hits American words (advise, exercise, hour, tour).
ISE_STEMS = (
    "apologi authori capitali categori centrali containeri customi deseriali "
    "emphasi finali generali initiali locali materiali maximi memori minimi "
    "modulari normali optimi organi parameteri penali prioriti reali recogni "
    "reinitiali reseriali saniti seriali speciali stabili standardi summari "
    "synchroni tokeni utili virtuali visuali"
).split()
BRITISH = [
    (r"\b(" + "|".join(ISE_STEMS) + r")s(e|es|ed|ing|er|ers|ation|ations)\b", _swap("is", "iz")),
    (r"\b(analy|paraly|cataly)s(e|ed|ing|er|ers)\b", _swap("ys", "yz")),
    (r"\b(behavi|col|fav|hon|lab|neighb|flav|rum|hum|vap|harb|endeav|sav)our"
     r"(s|ed|ing|ite|ites|able|al|ally|ful|hood|less)?\b", _swap("our", "or")),
    (r"\b(cent|fib|lit|met|theat|calib|spect|lust)re(s|d)?\b", _re_to_er),
    (r"\b(defen|offen|licen|preten)ce(s|d)?\b", _swap("ce", "se")),
    (r"\b(travel|cancel|label|model|signal|tunnel|level|channel|marshal|unmarshal|fuel|"
     r"total|counsel|dial|equal|funnel)l(ed|ing|er|ers)\b", _swap("ll", "l")),
    (r"\bgrey(s|ed|ing)?\b", _swap("ey", "ay")),
    (r"\bprogrammes?\b", _swap("mme", "m")),
    (r"\bjudgements?\b", _swap("ge", "g")),
    (r"\bartefacts?\b", _swap("te", "ti")),
    (r"\bcatalogues?\b", _swap("gue", "g")),
    (r"\bpractis(e|es|ed|ing)\b", _swap("is", "ic")),
    (r"\bfocuss(ed|ing|es)\b", _swap("ss", "s")),
    (r"\bfulfil(ment|s)?\b", _swap("fil", "fill")),
    (r"\bageing\b", _swap("ei", "i")),
    (r"\bsceptic(al|ism)?\b", _swap("sc", "sk")),
    (r"\bwhilst\b", _swap("st", "e")),
    (r"\bamongst\b", _swap("st", "")),
    (r"\blearnt\b", _swap("t", "ed")),
    (r"\bspelt\b", _swap("t", "led")),
]
ATTRIBUTION = re.compile(
    r"co-authored-by:\s*claude|generated (with|by)\s+claude|"
    r"🤖 generated with|generated by ai", re.I)
PR_HEADERS = re.compile(r"^#{1,6}\s*(summary|test plan)\s*$", re.I | re.M)
LICENSE = re.compile(r"licensed under|apache\.org/licenses|without warranties|"
                     r"spdx-license-identifier", re.I)

SENTENCE_SPLIT = re.compile(r"(?<=[.!?])[\s\n]+")


RELEASE_NOTE_FENCE = re.compile(r"```release-note\s*\n(.*?)```", re.S)
# Code identifiers only: a lower-to-upper hump or a call. ALL_CAPS env vars and
# filenames are skipped on purpose.
IDENTIFIER = re.compile(r"^[A-Za-z_][\w.]*(\(\))?$")
CODE_HUMP = re.compile(r"[a-z][A-Z]")


def strip_untouchables(text):
    """Blank out code, quotes, and URLs so prose rules do not fire inside them."""
    # release-note blocks are Casey's prose in a fence. Keep them, drop the fence.
    text = RELEASE_NOTE_FENCE.sub(lambda m: "\n" + m.group(1), text)
    text = re.sub(r"```.*?```", lambda m: "\n" * m.group(0).count("\n"), text, flags=re.S)
    text = re.sub(r"`[^`\n]+`", " CODE ", text)
    # Blockquotes are other people's words; 4-space indents are code blocks.
    text = re.sub(r"^[ \t]*>.*$", "", text, flags=re.M)
    text = re.sub(r"^[ \t]{4,}\S.*$", "", text, flags=re.M)
    text = re.sub(r"https?://\S+", " URL ", text)
    return text


def lines_of(text):
    return text.split("\n")


def find_all(text, pattern, flags=re.I):
    for m in re.finditer(pattern, text, flags):
        line = text.count("\n", 0, m.start()) + 1
        yield line, m.group(0)


def add(findings, rule, line, text, fix):
    findings.append({"rule": rule, "line": line, "text": text.strip(), "fix": fix})


def check_tricolon(body, findings):
    """4.10: three parallel clauses opening with the same word.

    High precision, low recall: catches "no X, no Y, no Z" but not a tricolon
    whose items differ ("fast, cheap, and correct"). Generalizing it would flag
    ordinary enumerations, which Casey writes on purpose.
    """
    # Prose only. List items, headings, and tables are structure, not cadence.
    prose = "\n".join("" if re.match(r"^\s*([-*+>|#]|\d+[.)])", l) else l
                      for l in lines_of(body))
    for sent in SENTENCE_SPLIT.split(prose):
        if "\n" in sent.strip():
            continue
        parts = [p.strip() for p in re.split(r"[,;:]\s*(?:and\s+|or\s+)?", sent) if p.strip()]
        run, first = 0, None
        for p in parts:
            w = p.split()[0].lower().strip("`\"'*")
            if w == first:
                run += 1
            else:
                first, run = w, 1
            if run == 3:
                line = prose.count("\n", 0, prose.find(sent)) + 1
                add(findings, "4.10", line, sent.strip()[:70],
                    "collapse the three parallel clauses to the claim")
                break


def check_prose(body, findings):
    check_tricolon(body, findings)
    for line, hit in find_all(body, EMDASH.pattern, 0):
        add(findings, "4.1", line, hit, "single hyphen, comma, or parentheses")
    for line, hit in find_all(body, ASCII_DASH.pattern, 0):
        add(findings, "4.1", line, hit, "single hyphen, comma, or parentheses")
    for line, hit in find_all(body, ARROW.pattern, 0):
        add(findings, "5.10", line, hit,
            "write the word, or make the sequence a numbered list")
    for pattern, fix in FILLER:
        for line, hit in find_all(body, pattern):
            add(findings, "4.2", line, hit, fix)
    for pattern, fix in INVESTIGATION:
        for line, hit in find_all(body, pattern):
            add(findings, "1.5", line, hit, fix)
    for pattern, fix in CANDOR:
        for line, hit in find_all(body, pattern):
            add(findings, "2.9", line, hit, fix)
    for pattern, fix in ECHO:
        for line, hit in find_all(body, pattern):
            add(findings, "1.10", line, hit, fix)
    for pattern, fix in FLATTERY:
        for line, hit in find_all(body, pattern):
            add(findings, "4.3", line, hit, fix)
    for pattern, fix in BUZZWORDS:
        for line, hit in find_all(body, pattern):
            add(findings, "4.4", line, hit, fix)
    for pattern, fix in IDIOMS:
        for line, hit in find_all(body, pattern):
            add(findings, "4.7", line, hit, fix)
    for pattern, fix in DRAMATIC:
        for line, hit in find_all(body, pattern):
            add(findings, "4.5", line, hit, fix)
    for pattern, fix in INFLATED:
        for line, hit in find_all(body, pattern, re.I | re.M):
            add(findings, "4.5", line, hit, fix)
    for pattern, fix in THE_ONE:
        for line, hit in find_all(body, pattern):
            add(findings, "4.12", line, hit, fix)
    for pattern, fix in ESTIMATE:
        for line, hit in find_all(body, pattern):
            add(findings, "4.13", line, hit, fix)


def check_tells(text, raw, findings):
    """FP rules: the AI writing tells catalogued in FAUX-PAS.md.

    text is the prose to scan, with code and quotes already blanked. raw is the
    untouched draft, scanned only for chatbot residue in URLs and markup.
    """
    for rule, table in FP_TABLES:
        for pattern, fix in table:
            for line, hit in find_all(text, pattern, re.I | re.M):
                add(findings, rule, line, hit, fix + " (FAUX-PAS.md " + rule + ")")
    for line, hit in find_all(text, FP_CURLY.pattern, 0):
        add(findings, "FP10", line, hit, "straight quotes (FAUX-PAS.md FP10)")
    for line, hit in find_all(raw, FP_ARTIFACTS.pattern):
        add(findings, "FP1", line, hit, "chatbot residue, delete it (FAUX-PAS.md FP1)")


def check_spelling(body, findings, identifiers=frozenset()):
    for pattern, convert in BRITISH:
        for line, hit in find_all(body, pattern):
            if hit not in identifiers:
                add(findings, "4.11", line, hit, f"American spelling: {convert(hit)}")


def split_comments(raw):
    """Return the full-line comment text and the set of words used in code.

    A comment naming an existing British identifier, like a godoc for Normalise(), has to keep that spelling.
    """
    out, identifiers = [], set()
    for raw_line in lines_of(raw):
        stripped = raw_line.strip()
        marker = comment_marker(stripped)
        if marker:
            out.append(stripped[len(marker):])
        else:
            out.append("")
            identifiers.update(re.findall(r"\w+", stripped))
    return strip_untouchables("\n".join(out)), identifiers


def check_opener(body, findings):
    for raw in lines_of(body):
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if re.match(r"^I\b", stripped):
            add(findings, "2.3", 1, stripped[:60],
                "lead with a connector, a reaction, or the finding")
        if re.match(r"^(honestly\s*\?|(to be honest|truthfully|frankly)\b)", stripped, re.I):
            add(findings, "2.9", 1, stripped[:60], "delete, lead with the verdict")
        for pattern, fix in REVEAL:
            if re.match(pattern, stripped, re.I):
                add(findings, "1.11", 1, stripped[:60], fix)
        return


def check_bullets(body, findings):
    run, first_word = [], None
    for i, raw in enumerate(lines_of(body), start=1):
        m = re.match(r"^\s*([-*]|\d+\.)\s+(?:\[[ xX]\]\s+)?(\S+)", raw)
        if not m:
            run, first_word = [], None
            continue
        word = m.group(2).lower().strip("`*_")
        if word == first_word:
            run.append(i)
        else:
            first_word, run = word, [i]
        if len(run) == 3:
            add(findings, "5.7", run[0], f"three bullets start with {word!r}",
                "vary the bullet openings")


def check_identifiers(raw, findings):
    """7.3: no internal identifiers in PR descriptions or release notes."""
    for m in re.finditer(r"`([^`\n]+)`", raw):
        token = m.group(1).strip()
        if not IDENTIFIER.match(token):
            continue
        if not (CODE_HUMP.search(token) or token.endswith("()")):
            continue
        line = raw.count("\n", 0, m.start()) + 1
        add(findings, "7.3", line, token, "describe the behavior in domain terms")


# A review comment opens with its point, never a severity label (pr-workflow.md).
SEVERITY_LABEL = re.compile(
    r"^\s*(\*\*)?(important|nit|minor|major|blocker|critical|must[- ]fix|suggestion)"
    r"(\*\*)?\s*:", re.I)
# A file:line reference in prose, e.g. design.md:1480 or ipam.go:12-20.
FILE_REF = re.compile(r"\b[\w./-]+\.(?:md|go|py|ya?ml|sh|ts|tsx|js|json|toml|tpl):\d+(?:-\d+)?\b")
LIST_ITEM = re.compile(r"^\s*([-*]|\d+[.)])\s")
REVIEW_SENTENCE_CAP = 6
REVIEW_REF_CAP = 2


def check_review(raw, body, findings):
    """Readability for one review comment: no severity label, short paragraphs,
    a sentence ceiling that leaves numbered steps out, and few line references.

    A finding with a scenario needs room, so the cap is per paragraph plus a
    loose total, rather than the four-sentence PR budget that pushed drafts
    into long sentences stacked with parentheticals.
    """
    first = next((l for l in lines_of(raw) if l.strip()), "")
    if SEVERITY_LABEL.match(first):
        add(findings, "pr-workflow", 1, first[:40],
            "open with the point; say how much it matters in words, never a label")
    check_paragraphs(body, findings)
    prose = "\n".join(l for l in lines_of(body) if l.strip() and not LIST_ITEM.match(l))
    sents = [s for s in SENTENCE_SPLIT.split(prose) if len(s.split()) >= 3]
    if len(sents) > REVIEW_SENTENCE_CAP:
        add(findings, "1.2", 1, f"{len(sents)} sentences outside lists, cap is {REVIEW_SENTENCE_CAP}",
            "cut sentences, or move a scenario's steps into a numbered list")
    unfenced = re.sub(r"```.*?```", "", raw, flags=re.S)
    unfenced = re.sub(r"\]\(https?://[^)]*\)", "]", unfenced)
    refs = FILE_REF.findall(unfenced)
    if len(refs) > REVIEW_REF_CAP:
        add(findings, "pr-workflow", 1, f"{len(refs)} file:line references, cap is {REVIEW_REF_CAP}",
            "keep the one or two the reader must open; the comment's anchor needs none")


def check_paragraphs(body, findings, max_sents=3, rule="1.1"):
    """5.9/1.1: a thought past the sentence threshold is a bullet list.

    Community issue replies get the tighter threshold: three findings crammed
    into one paragraph is three bullets, not prose.
    """
    offset = 1
    for para in body.split("\n\n"):
        lines = para.count("\n") + 1
        stripped = para.strip()
        # A list item needs a space after its marker, so a paragraph that opens in bold still counts.
        if stripped and not re.match(r"^\s*([-*]\s|[#>|]|\d+[.)]\s)", stripped):
            sents = [s for s in SENTENCE_SPLIT.split(stripped) if len(s.split()) >= 3]
            if len(sents) > max_sents:
                add(findings, rule, offset, f"paragraph of {len(sents)} sentences",
                    "make it a bullet list, or cut it")
        offset += lines + 1


def check_budget(body, findings, kind):
    # A substantial-change PR uses bullets under ## Description, not a sentence budget.
    if kind == "pr" and re.search(r"^#{1,6}\s*Description\s*$", body, re.I | re.M):
        check_paragraphs(body, findings)
        return
    budget = BUDGETS.get(kind)
    if budget is None:
        return
    if kind == "issue":
        check_paragraphs(body, findings, max_sents=3, rule="5.9")
    prose = "\n".join(l for l in lines_of(body)
                      if l.strip() and not l.strip().startswith("#"))
    sents = [s for s in SENTENCE_SPLIT.split(prose) if len(s.split()) >= 3]
    if len(sents) > budget:
        add(findings, "1.2", 1, f"{len(sents)} sentences, budget is {budget}",
            "cut sentences, do not reword them")


def check_slack(body, findings):
    body_lines = [l for l in lines_of(body) if l.strip()]
    if len(body_lines) > 3:
        add(findings, "1.2", 1, f"{len(body_lines)} lines, budget is 3", "cut lines")


def check_commit(raw, findings):
    body_lines = raw.rstrip().split("\n")
    subject = body_lines[0].strip()
    if subject.endswith("."):
        add(findings, "pr-workflow", 1, subject, "no trailing period on the subject")
    if "`" in raw:
        add(findings, "5.1", 1, "backtick in commit message", "commit messages are plain text")
    if re.match(r"^(feat|fix|chore|docs|refactor|test|ci|build|perf)(\(.+\))?:", subject, re.I):
        add(findings, "pr-workflow", 1, subject, "no conventional commit prefixes")
    if re.search(r"[\U0001F300-\U0001FAFF☀-➿]", raw):
        add(findings, "5.6", 1, "emoji in commit message", "no emoji in commit messages")


COMMENT_WORD_CAP = 35
COMMENT_SENTENCE_CAP = 3
# A doc comment on a function or type explains what it's for and what a caller needs to know, so it gets more room.
DOC_WORD_CAP = 80
DOC_SENTENCE_CAP = 5
# The declaration a doc comment sits on: Go func or type, Python def or class.
DOC_TARGET = re.compile(r"^\s*(func|type|def|class|async\s+def)\s")
# Line-comment markers, widest first so // wins over / and -- over -.
COMMENT_MARKERS = ("///", "//", "#", "--", ";;")


# Markers that need whitespace after them to count. A SQL or Lua comment is
# written "-- text", where a shell long flag ("--project") never has the space,
# so requiring it keeps continuation lines out of the comment checks.
SPACED_MARKERS = ("--",)


def comment_marker(stripped):
    """Return the line-comment marker opening this line, or None."""
    if stripped.startswith("#!"):
        return None
    for marker in COMMENT_MARKERS:
        if not stripped.startswith(marker):
            continue
        if marker in SPACED_MARKERS:
            rest = stripped[len(marker):]
            if rest and not rest[0].isspace():
                return None
        return marker
    return None


def check_comments(raw, findings):
    """Comment length (6.1) and end-of-line comments (6.4), any language."""
    is_go = "//" in raw and re.search(r"^\s*(package|func)\s", raw, re.M)
    if is_go:
        for line, hit in find_all(raw, r"/\*", 0):
            add(findings, "6.4", line, hit, "line comments only in Go, no /* */")

    all_lines = lines_of(raw)
    block, start = [], None
    in_block_string = False
    for i, raw_line in enumerate(all_lines, start=1):
        stripped = raw_line.strip()

        # Lines inside a triple-quoted or Go raw string hold no comments.
        delims = raw_line.count('"""') + raw_line.count("'''") + (raw_line.count("`") if is_go else 0)
        was_inside = in_block_string
        if delims % 2:
            in_block_string = not in_block_string
        if was_inside or in_block_string:
            flush_comment(block, start, findings)
            block, start = [], None
            continue
        trailing = re.match(r"^\s*[^/#;\s-][^\n]*?\S\s+(//|#)\s", blank_strings(raw_line))
        if trailing and "://" not in raw_line:
            add(findings, "6.4", i, stripped[:70],
                "comments go on their own line above the code")
        marker = comment_marker(stripped)
        if marker:
            if start is None:
                start = i
                check_comment_spacing(all_lines, i, stripped, findings)
            block.append(stripped[len(marker):].lstrip("/").strip())
        else:
            flush_comment(block, start, findings, raw_line)
            block, start = [], None
    flush_comment(block, start, findings)
    # 6.8 is Go layout, so it does not depend on the file carrying a comment.
    if re.search(r"^\s*(package|func)\s", raw, re.M):
        check_call_wrapping(all_lines, findings)


# A line that opens a block, so a comment on the next line needs no gap before it.
BLOCK_OPENER = re.compile(r"[\{\(\[,]$|^(case\b.*:|default:)$|(^|[;\s])(then|do|else)$")


def check_comment_spacing(all_lines, i, stripped, findings):
    """6.7: a comment that follows code gets a blank line before it."""
    if i < 2:
        return
    prev = all_lines[i - 2].strip()
    if not prev or prev.startswith("#!") or comment_marker(prev) or BLOCK_OPENER.search(prev):
        return
    if LICENSE.search(stripped) or stripped.startswith("//go:") or stripped.startswith("# noqa"):
        return
    add(findings, "6.7", i, stripped[:70],
        "put a blank line between the code above and this comment")


def check_call_wrapping(all_lines, findings):
    """6.8: wrap call arguments one per line, or not at all.

    Fires only on a break part way through the argument list. Opening the wrap after
    the first argument, as `append(slice,` does, already reads one per line.
    """
    for i, raw_line in enumerate(all_lines, start=1):
        code = strip_go_literals(raw_line).rstrip()
        if not code.endswith(",") or code.count("(") <= code.count(")"):
            continue
        if args_on_opening_line(code) < 2:
            continue
        add(findings, "6.8", i, raw_line.strip()[:70],
            "keep the call on one line, or break after the '(' with one argument per line")


def args_on_opening_line(code):
    """Count the arguments left on the line that opens the innermost unclosed call.

    The innermost one is what matters: in `outer(inner(a, b,` the wrap is happening
    in inner's argument list, and counting outer's arguments instead scores zero.
    """
    stack = []
    for i, c in enumerate(code):
        if c == "(":
            stack.append(i)
        elif c in "[{":
            stack.append(None)
        elif c in ")]}" and stack:
            stack.pop()
    opens = [i for i in stack if i is not None]
    if not opens:
        return 0
    start = opens[-1]
    depth, args = 0, 0
    for c in code[start + 1:]:
        if c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
        elif c == "," and depth == 0:
            args += 1
    return args


def blank_strings(line):
    """Replace the contents of string literals with spaces, keeping any comment after them."""
    out, i, n = [], 0, len(line)
    while i < n:
        c = line[i]
        if c in "\"`":
            quote = c
            out.append(c)
            i += 1
            while i < n and line[i] != quote:
                step = 2 if line[i] == "\\" and quote != "`" else 1
                out.append(" " * step)
                i += step
            if i < n:
                out.append(quote)
                i += 1
            continue
        out.append(c)
        i += 1
    return "".join(out)


def strip_go_literals(line):
    """Blank out string/rune literals and any line comment, so brackets in them do not count."""
    out, i, n = [], 0, len(line)
    while i < n:
        c = line[i]
        if c == "\\" and i + 1 < n:
            i += 2
            continue
        if c in "\"'`":
            quote, i = c, i + 1
            while i < n and line[i] != quote:
                i += 2 if line[i] == "\\" and quote != "`" else 1
            i += 1
            continue
        if c == "/" and i + 1 < n and line[i + 1] == "/":
            break
        out.append(c)
        i += 1
    return "".join(out)


# A godoc defining each parameter on its own bullet line doesn't count toward the length limit.
PARAM_BULLET = re.compile(r"^[-*]\s+\S")


def flush_comment(block, start, findings, next_line=""):
    """Check a comment block's length; a doc comment, sitting on a func or type, gets the doc budget."""
    if not block or start is None:
        return
    is_doc = bool(DOC_TARGET.match(next_line))
    word_cap = DOC_WORD_CAP if is_doc else COMMENT_WORD_CAP
    sentence_cap = DOC_SENTENCE_CAP if is_doc else COMMENT_SENTENCE_CAP
    text = " ".join(b for b in block if b and not PARAM_BULLET.match(b))
    skip = ("go:", "nolint", "todo", "copyright", "+build", "type:", "noqa",
            "pylint", "ruff:", "fmt:", "shellcheck", "!")
    if not text or text.lower().startswith(skip):
        return
    if LICENSE.search(text):
        return
    excerpt = text[:70] + ("..." if len(text) > 70 else "")
    sents = [s for s in SENTENCE_SPLIT.split(text) if len(s.split()) >= 2]
    if len(sents) > sentence_cap:
        add(findings, "6.1", start, excerpt,
            f"{len(sents)} sentences, hard limit is {sentence_cap}")
        return
    words = len(text.split())
    if words > word_cap:
        add(findings, "6.1", start, excerpt,
            f"{words} words, hard limit is {word_cap}")


def lint(raw, kind):
    findings = []
    if ATTRIBUTION.search(raw):
        m = ATTRIBUTION.search(raw)
        add(findings, "7.1", raw.count("\n", 0, m.start()) + 1, m.group(0),
            "never include AI attribution")
    if kind in ("pr", "release-note"):
        check_identifiers(raw, findings)
    if kind == "pr":
        for m in PR_HEADERS.finditer(raw):
            add(findings, "7.2", raw.count("\n", 0, m.start()) + 1, m.group(0).strip(),
                "jump straight into the content")
    if kind == "commit":
        check_commit(raw, findings)
    if kind == "comment":
        check_comments(raw, findings)

    body = strip_untouchables(raw)
    check_prose(body, findings)

    # Code files get the tell checks on comment text only, so identifiers and
    # string literals in the code can't trip them.
    if kind == "comment":
        comments, identifiers = split_comments(raw)
        check_spelling(comments, findings, identifiers)
        check_tells(comments, raw, findings)
    else:
        check_spelling(body, findings)
        check_tells(body, raw, findings)
    check_bullets(body, findings)
    if kind in ("pr", "review", "issue", "slack", "doc", "prose", "release-note"):
        check_opener(body, findings)
    if kind == "review":
        check_review(raw, body, findings)
    if kind == "slack":
        check_slack(body, findings)
    else:
        check_budget(body, findings, kind)

    findings.sort(key=lambda f: (f["line"], f["rule"]))
    return findings


NO_BUDGET_WARNING = (
    "WARNING: --type prose enforces no sentence budget. If this draft is a PR, "
    "issue reply, release note, or Slack message, re-run with that --type or the "
    "length ceiling goes unchecked."
)


def report(findings, kind):
    if kind == "prose":
        print(NO_BUDGET_WARNING)
    if not findings:
        print(f"clean ({kind}): no countable violations")
        print("Countable rules only. Length, padding, and tone still need judgment.")
        return 0
    width = max(len(f["rule"]) for f in findings)
    for f in findings:
        print(f"{f['line']:>4}  {f['rule']:<{width}}  {f['text']}")
        print(f"      {' ' * width}  -> {f['fix']}")
    print(f"\n{len(findings)} violation(s). Rule numbers refer to SKILL.md; FP rules to FAUX-PAS.md.")
    return 1


SELF_TESTS = [
    ("review", "**Important:** The release path frees the IP before the VM leaves.", "pr-workflow"),
    ("review", "Nit: the name reads oddly here.", "pr-workflow"),
    ("review", "So, this frees the IP early (a.md:1) and races (b.md:2-4) with the sync (c.go:3).", "pr-workflow"),
    ("review", "So, the home frees the IP. The peer still holds it. Nothing tells the home. The VM keeps running there.", "1.1"),
    ("prose", "So, the fix uses a cache — which helps.", "4.1"),
    ("prose", "So, this is a robust solution.", "4.4"),
    ("prose", "That retry count is load-bearing.", "4.5"),
    ("prose", "Yeah, let's get the ball rolling on that.", "4.7"),
    ("comment", "// The sleep here is load bearing.", "4.5"),
    ("prose", "Great question! The answer is no.", "4.2"),
    ("prose", "Yeah, good catch on the nil check there.", "4.3"),
    ("prose", "I think we should cache the result here.", "2.3"),
    ("pr", "## Summary\n\nSo, this fixes the leak.", "7.2"),
    ("prose", "Found it, and it's not the API server answer.", "1.11"),
    ("prose", "Turns out confd renders the filter twice.", "1.11"),
    ("slack", "The manifest pins v1beta1, and it's not served until 1.31.", "1.11"),
    ("commit", "fix: rename the pool handler", "pr-workflow"),
    ("commit", "Rename processIPPools to processEncapPools.", "pr-workflow"),
    ("comment",
     "// controllers holds each extension keyed by type. The values are any because\n"
     "// the extensions are generic. RegisterController derives both together.\n"
     "// The assertion on the way out cannot disagree with the way in.\n"
     "var x int", "6.1"),
    ("comment", "x := 1 // set x to one", "6.4"),
    ("comment",
     "// Resync walks every set in the table and rewrites the ones whose members drifted "
     "from the desired state that we computed earlier during the previous pass over the "
     "datastore, skipping any set that no policy references\nvar x int", "6.1"),
    ("comment",
     "# Resync walks every set in the table and rewrites the ones whose members drifted "
     "from the desired state that we computed earlier during the previous pass over the "
     "datastore, skipping any set that no policy references\nx = 1", "6.1"),
    ("comment",
     "# The first sentence is fine. The second one too. The third is fine now. "
     "The fourth breaks it.\nx = 1", "6.1"),
    ("prose", "Honestly? The hook is the only part that will hold.", "2.9"),
    ("prose", "So, the pod gets created -> rejected -> recreated.", "5.10"),
    ("prose", "Yeah, the controller sees failed => it makes another one.", "5.10"),
    ("issue", "The toleration is deliberate. The leftovers are PodGC. "
              "The loop is upstream. The surge pod is ours.", "5.9"),
    ("prose", "Signed off.\n\nCo-Authored-By: Claude", "7.1"),
    ("prose", "So, it is cheap: no allocation, no copying, no emission.", "4.10"),
    ("issue", "Yep, claim 2 is the one that'll bite.", "4.12"),
    ("prose", "So, the DEL path is the one to watch here.", "4.12"),
    ("issue", "Yep, plus UTs, about a day all in.", "4.13"),
    ("prose", "So, that's a couple of hours of work.", "4.13"),
    ("slack", "Yeah, it should take about two days to land.", "4.13"),
    ("slack", "Yeah, dug into it. The RBAC is gone.", "1.5"),
    ("slack", "So, took a look at the render and the ClusterRoles are missing.", "1.5"),
    ("prose", "Every write gets denied, which is exactly the spam you're worried about.", "1.10"),
    ("prose", "So, as you suspected, the token controller still runs.", "1.10"),
    ("prose", "To your point, the CRD never got removed.", "1.10"),
    ("prose", "Scenario B is partial and I want to be straight about it.", "2.9"),
    ("prose", "The migration works. To be honest about it, the test does not.", "2.9"),
    ("prose", "In full transparency, the connectivity check never ran.", "2.9"),
    ("slack", "Let me be blunt: the rollout gate never opened.", "2.9"),
    ("comment",
     "type r struct {\n\tclientset kubernetes.Interface\n"
     "\t// The extension looks up a HostEndpoint by spec.node.\n\trestConfig *rest.Config\n}", "6.7"),
    ("comment",
     "func f() {\n\tvar a time.Duration\n\t// urlOnlyKubeconfig is a slight hack.\n\tvar b string\n}", "6.7"),
    ("comment",
     "package p\n\nfunc f() {\n\tr = NewReconcilerWithShims(c, scheme, status, ready,\n"
     "\t\toptions.ControllerOptions{Variant: operatorv1.Calico})\n}", "6.8"),
    ("comment", "SELECT 1;\n-- This still reads as a comment and wants a blank line.", "6.7"),
    ("comment",
     "// MergeDefaults folds saved defaults into the spec and rewrites every field the controller "
     "defaulted in an earlier release, keeping user-set values, dropping stale ones, and saving the merged result back onto the annotation, then logging every change it made along the way.\n"
     "//   - current: the spec as read\nvar x int", "6.1"),
    ("prose", "So, this initialises the pool before the sync.", "4.11"),
    ("prose", "Yeah, the old behaviour dropped the route.", "4.11"),
    ("pr", "Packets get tunnelled through the centre node.", "4.11"),
    ("commit", "Normalise the selector before comparing", "4.11"),
    ("comment", "// The watcher is cancelled whilst the cache resyncs.\nvar x int", "4.11"),
    ("comment", "package p\n\nfunc f() {\n\tx := 1\n}\n\n// f initialises the cache.\nfunc g() {}", "4.11"),
    ("comment",
     "// f does one thing. Then another. Then a third. Then a fourth. Then a fifth. Then a sixth.\nfunc f() {}",
     "6.1"),
    ("prose", "So, the fix is in. I hope this helps!", "FP1"),
    ("prose", "Certainly! The pool is full.", "FP1"),
    ("pr", "See [the docs](https://example.com/x?utm_source=chatgpt.com) for details.", "FP1"),
    ("prose", "Yeah, the release notes are at [insert link].", "FP1"),
    ("prose", "So, this PR delves into the IPAM allocator.", "FP2"),
    ("prose", "So, the failure underscores the need for a retry.", "FP2"),
    ("prose", "So, the new syncer handles upgrades seamlessly.", "FP2"),
    ("prose", "So, Typha plays a crucial role in scaling Felix.", "FP3"),
    ("doc", "This design paves the way for per-node policy.", "FP3"),
    ("prose", "So, the cache serves as the source of truth.", "FP4"),
    ("prose", "So, it's not a bug, it's a race between the watchers.", "FP5"),
    ("prose", "So, the change is not just faster but simpler.", "FP5"),
    ("prose", "So, this isn't about speed. It's about correctness.", "FP5"),
    ("prose", "So, no retries, no backoff, just a crash.", "FP5"),
    ("pr", "Moves the check into the syncer, highlighting the ownership boundary.", "FP6"),
    ("prose", "So, the result? Every pod restarts.", "FP8"),
    ("prose", "So, the default changed. Here's why that matters.", "FP8"),
    ("doc", "The watcher resyncs. Ultimately, the cache converges.", "FP8"),
    ("doc", "In summary, the controller owns the CRD.", "FP8"),
    ("prose", "So, based on the available information, the leak is in Typha.", "FP9"),
    ("prose", "So, the \u201cdefault\u201d pool is gone.", "FP10"),
    ("comment", "// The resync loop showcases the new backoff.\nvar x int", "FP2"),
]
SELF_CLEAN = [
    ("review", "So, the home frees the IP too early, because the release reads design.md:12.\n\n"
               "Say x runs on a:\n\n1. x migrates to b.\n2. The source misses the event.\n"
               "3. The home frees the IP.\n4. A new pod gets the same IP.\n\n"
               "Should the release wait for the peer?"),
    ("review", "Yep, I was wrong about this. [ipam.go:10](https://github.com/o/r/blob/x/ipam.go#L10) "
               "treats it as a VM allocation."),
    ("comment",
     "// readWidgetCounts reads the widget figures for the namespace the request was routed to. The\n"
     "// figures come from the API server, read with the caller's own identity, because listing the widgets\n"
     "// is what entitles the caller to them. A namespace that has no widgets has no figures,\n"
     "// so this returns nil rather than zeros. An API server failure fails the page.\nfunc readWidgetCounts() {}"),
    ("comment",
     'gcloud compute instances list --project "$P" \\\n'
     '  --filter="$F" \\\n  --format="$FMT"'),
    ("prose", "Yeah, this looks right - the filter is de-duplicated before rendering."),
    ("prose", "So, it reads the pools, filters them, and renders the template."),
    ("prose", "So, run `mytool run --config x.yaml` and check the output."),
    ("prose", "Hm, quoting them:\n\n> This is a robust, comprehensive solution.\n\nNot sure I agree."),
    ("commit", "Rename processIPPools to processEncapPools"),
    ("comment", "// Keyed by the reflect.Type of the controller's inputs.\nvar x int"),
    ("comment",
     "// Only managed widgets carry the owner label, so a user-created\n"
     "// Gadget can't match this rule. Traffic relayed through a proxy address comes\n"
     "// from the proxy, not a widget, and falls through.\nvar x int"),
    ("comment", "# Keyed by the reflect.Type of the controller's inputs.\nx = 1"),
    ("comment", "#!/usr/bin/env python3\nx = 1"),
    ("comment", "// TODO(casey): drop this once the v1 datastore lock lands in the operator side too.\nvar x int"),
    ("prose", "Honestly, the hook is the only part that will hold."),
    ("prose", "So, the leak started about two days ago."),
    ("prose", "So, which one did the controller pick?"),
    ("comment",
     "package p\n\nfunc f() {\n\t// A comment first in a block needs no gap.\n"
     "\terr := c.Create(ctx, &corev1.Namespace{\n\t\tObjectMeta: m,\n\t})\n}"),
    ("comment",
     "package p\n\nfunc f() {\n\tr = NewReconcilerWithShims(\n\t\tc,\n\t\tscheme,\n\t)\n}"),
    ("comment",
     "package p\n\nfunc f() {\n\tswitch x := y.(type) {\n\tcase *A:\n"
     "\t\t// Rationale inside the branch, on its first line.\n\t\treturn\n\t}\n}"),
    ("comment",
     "// MergeDefaults folds saved defaults into the spec.\n"
     "//   - current: the spec as read from the cluster, before any defaults are applied to it\n"
     "//   - saved: the defaults written on an earlier reconcile, from the annotation\n"
     "//   - computed: the defaults this release would apply today, from the render path\nvar x int"),
    ("comment", "#!/usr/bin/env bash\n# Builds the scratch repo.\nset -e"),
    ("comment", "package p\n\nfunc f() {\n\tmsg := fmt.Sprintf(\"starts with // %s\", x)\n\tg(msg)\n}"),
    ("comment", "def main():\n    \"\"\"Run it.\n\n    Usage:\n      lint.py   # this branch vs main\n    \"\"\"\n    return 0"),
    ("comment", "if [[ -z \"$x\" ]]; then\n  # First line of the then block.\n  x=1\nfi"),
    ("prose", "So, we advise an exercise per hour on this tour under that license."),
    ("prose", "So, run `initialiseFelix()` and the cancellation propagates."),
    ("comment", "package p\n\nfunc f() {\n\tx := 1\n\ty := 2\n\tg(x, y)\n}\n\n// Keyed by the reflect.Type of the inputs.\nvar z int"),
    ("prose", "Hm, quoting them:\n\n> The behaviour is initialised.\n\nThe fix keeps it."),
    ("comment", "package p\n\nfunc f() {\n\ts := sel.Normalise()\n\tg(s)\n}"),
    ("comment", "package p\n\n// Normalise trims the selector.\nfunc Normalise(s string) string {\n\treturn s\n}"),
    ("prose", "So, replace the underscores in the label with dashes."),
    ("issue", "This is a nit / personal preference from my standards reviewer, so feel free to ignore: the name."),
    ("prose", "So, the proxy acts as a client of the API server."),
    ("prose", "So, the controller is not running, so the CRD never gets created."),
    ("prose", "So, it uses IPIP rather than VXLAN on this cluster."),
    ("prose", "So, overall the numbers look fine."),
    ("prose", "Hm, quoting the bot:\n\n> I hope this helps! The pool delves into it.\n\nNot useful."),
    ("comment", "package p\n\nfunc f() {\n\tfoster := delve(\"x\")\n\tg(foster)\n}"),
]


def self_test():
    failures = 0
    for kind, text, expected in SELF_TESTS:
        rules = {f["rule"] for f in lint(text, kind)}
        if expected not in rules:
            print(f"FAIL expected {expected} for {kind}: {text!r} (got {sorted(rules)})")
            failures += 1
    for kind, text in SELF_CLEAN:
        found = lint(text, kind)
        if found:
            print(f"FAIL expected clean for {kind}: {text!r} (got {found})")
            failures += 1
    total = len(SELF_TESTS) + len(SELF_CLEAN)
    print(f"self-test: {total - failures}/{total} passed")
    return 1 if failures else 0


def main():
    p = argparse.ArgumentParser(description="casey-voice linter")
    p.add_argument("file", nargs="?", help="file to lint, or - for stdin")
    p.add_argument("--type", default="prose", choices=TYPES)
    p.add_argument("--self-test", action="store_true")
    p.add_argument("--json", action="store_true",
                   help="emit findings as JSON for tooling")
    args = p.parse_args()

    if args.self_test:
        sys.exit(self_test())
    if not args.file:
        p.error("give a file, or - for stdin")
    raw = sys.stdin.read() if args.file == "-" else open(args.file, encoding="utf-8").read()
    findings = lint(raw, args.type)
    if args.json:
        json.dump(findings, sys.stdout)
        sys.stdout.write("\n")
        sys.exit(1 if findings else 0)
    sys.exit(report(findings, args.type))


if __name__ == "__main__":
    main()
