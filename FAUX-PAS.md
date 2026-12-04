# FAUX-PAS.md

Habits that make text read as machine-written. Read this before drafting anything another person will read: text under Casey's name (`casey-voice`) and replies to Casey in the terminal (`talking-to-casey`) both follow it. `casey_lint.py` flags the countable habits with the `FP` rule numbers below; the rest need judgment.

## Why it matters

Readers who use chatbots a lot are good at spotting chatbot prose. In a 2025 study, a majority vote of five such readers flagged 99.3% of AI-written articles with no false positives, and the cues they cited most were vocabulary (53%) and sentence structure (36%). A reader who decides a machine wrote something starts skimming it and trusting it less. For text under Casey's name that costs credibility with reviewers and colleagues. For a reply to Casey it buries the fact he needs under filler he has learned to skip.

No single habit gives text away. Readers react to clusters: an "underscores" beside a "not just X, but Y" beside a sentence that trails off into ", highlighting its importance". When the linter or a reread finds two or more of these in one paragraph, rewrite the paragraph around its actual claim. Swapping each flagged word for a synonym leaves the cluster in place (see "Over-correction" below).

## Casey's formats win

Some of Casey's explicit formats use a device that appears on this list. Those are requested, so keep them: the emoji that opens a reply to Casey, the `Summary:` and `Next step:` paragraphs, a bulleted Terms list with a term and its definition, and tables for options compared on the same attributes. The faux pas is reaching for the same device where nobody asked for it, such as emoji on headings, a bold label on every bullet, or a recap paragraph closing a PR description.

## The habits

### FP1. Chatbot residue

Words an assistant says to the person it is chatting with, left in text meant for someone else.

| Looks like | Write instead |
|---|---|
| "Certainly!", "Absolutely!", "Of course!", "Great question" | Start with the answer. |
| "I hope this helps", "Let me know if you have any questions", "Feel free to reach out", "Happy to help", "Would you like me to..." | Stop when the content ends. One concrete offer is fine when a real next action exists. |
| "As an AI...", "As of my last update...", "my knowledge cutoff" | Say what you checked and when. |
| "I apologize for any confusion", "I have carefully reviewed" | State the correction. |
| `[insert link]`, `oaicite`, `turn0search`, `utm_source=chatgpt.com` in a URL | Fill in or delete. Strip tracking parameters from links. |
| Markdown in a venue that does not render it (commit messages, JIRA comments) | Format for the venue. |

### FP2. AI vocabulary

These words appear 10 to 500 times more often in LLM text than in human text across PubMed abstracts, peer reviews, and Wikipedia edits. One is coincidence. Three in a paragraph is a signature.

| Word | Plain alternative |
|---|---|
| delve, deep dive | look at, read, or delete |
| underscore, highlight (as verbs meaning "shows") | show, or state the fact itself |
| showcase | show |
| testament, tapestry, realm, landscape (abstract) | name the actual thing |
| pivotal, crucial, vital | say what breaks without it |
| intricate, multifaceted, nuanced | say what makes it hard |
| meticulous, meticulously, commendable | say what was done well, or delete |
| vibrant, rich, enduring, profound, groundbreaking, game-changer | delete |
| foster, bolster, garner, enhance | build, strengthen, get, improve |
| seamless, seamlessly | say what doesn't break |
| boasts, interplay, align with, embark | has, interaction, match, start |
| robust, comprehensive, leverage, utilize | already linted as 4.4 |

Newer tells, reported in 2026 and attributed partly to Claude and GPT-5-era models: "this matters", "why X matters", "here's why", "looking ahead", "dependable", "quietly". The evidence for these is weaker (a vendor study and Wikipedia's live page), but they are the ones this model is most likely to produce, so they are linted.

### FP3. Inflated significance

Every fact is made to sound important, and specific facts get rounded up into generic praise. Wikipedia describes the result as "simultaneously less specific and more exaggerated".

| Looks like | Write instead |
|---|---|
| "stands as a testament to", "serves as a reminder of" | The fact, without the frame. |
| "plays a crucial role in", "marks a pivotal shift" | What it does, with the consequence: "Typha fans out updates, so Felix doesn't hit the API server directly." |
| "in today's fast-paced world", "the ever-evolving landscape" | Delete. |
| "at the intersection of", "paves the way for", "unlocks the potential of" | The concrete next thing it enables. |
| "Despite these challenges, X remains well positioned..." | Delete the closer, or name the open problem. |

### FP4. Dodging "is"

Models replace plain "is" and "has" with grander verbs. A 2023 study measured a drop of more than 10% in "is" and "are" in academic writing after ChatGPT.

| Looks like | Write instead |
|---|---|
| "The cache serves as the source of truth." | "The cache is the source of truth." |
| "stands as", "functions as", "represents", "boasts", "features" | "is", "has" |

### FP5. Negative parallelism

The most-named structural tell: deny a claim nobody made, then substitute the real one so an ordinary point sounds like a revelation.

| Looks like | Write instead |
|---|---|
| "It's not a bug, it's a race." | "It's a race between the two watchers." |
| "Not just faster, but simpler." | Say both facts plainly, or pick the one that matters. |
| "This isn't about performance. It's about correctness." | "The concern is correctness: ..." |
| "No retries, no backoff, just a crash." | "It crashes on the first failure, with no retry." |
| "should be treated as X rather than Y", "does not establish that" (2026 corrective framing) | State X. |

Keep a contrast only when a reader really believes the first claim and correcting it is the point. Then say who believes it: "The docs say the default is 30s; the code uses 10s."

### FP6. Trailing "-ing" commentary

A sentence states a fact, then trails into a participle clause that editorializes: ", highlighting its importance", ", underscoring the need for...", ", reflecting a broader shift", ", ensuring a seamless experience". Instruction-tuned models use these clauses two to five times as often as people (PNAS, 2025).

Cut the tail. If it carries a real claim, make it its own sentence with a subject and a reason: "..., ensuring consistency" becomes "That keeps the two caches in sync, because both read the same revision."

### FP7. Rule of three

Adjectives, examples, or clauses grouped in threes by reflex: "fast, reliable, and scalable"; "no allocation, no copying, no emission". The repeated-opener form is linted as 4.10. Use as many items as actually exist. Two is fine, and one is often better.

### FP8. Signposting, reveals, and wrap-ups

| Looks like | Write instead |
|---|---|
| "Let's break it down", "Here's why", "Here's what you need to know", "It's important to note that" | Delete; the next sentence is the content. |
| "The result? ...", "The fix? ...", "Why does this matter? Because..." | State the result. |
| Colon reveals and one-word punchlines: "The culprit: a race.", "Simple." | A sentence with a verb. |
| "In summary", "In conclusion", "Ultimately,", "At the end of the day" | Delete, or end on the last real point. |
| Paragraphs opening "Moreover", "Furthermore", "Additionally", "Notably" | Delete the transition, or use "and", "but", or "so". |

A headline-first reply already tells the reader where it is going, so it needs no signposts.

### FP9. Hedging and vague sourcing

| Looks like | Write instead |
|---|---|
| "While specific details are limited...", "based on available information", "it may vary" | What exactly you couldn't verify: "I couldn't find the default in the code; the docs say 30s." |
| "Experts say", "it is widely considered", "some argue" | Name the source, or drop the claim. |
| "X is associated with Y", "in connection with" | The actual relation: calls, owns, blocks, replaced. |
| "Both approaches have trade-offs." when you have a recommendation | The recommendation, then the trade-off that decided it. |

Real uncertainty still gets said ("IIUC", "I haven't tried this"). The faux pas is ritual hedging that carries no information.

### FP10. Rhythm and punctuation

- **Em dashes** are linted as 4.1. The over-correction is its own tell: swapping every dash for a comma splice or a choppy period. Rewrite the sentence instead.
- **Uniform sentences.** Models produce sentences of near-equal length in paragraphs of near-equal size. Human writing varies: a four-word sentence sits next to a thirty-word one. "About 20 words" is a ceiling, not a target.
- **Curly quotes** (“ ” ‘ ’) in Markdown, code-adjacent text, or terminal output. Use straight quotes.
- **Staccato fragments** for drama: "Fast. Cheap. Done."

### FP11. Formatting

- **Bold** sprinkled over key phrases in prose. Bold nothing, or one warning a reader must not miss.
- **A bold label on every bullet** ("**Performance:** It is faster."). Use plain bullets. Bold labels belong in a real glossary.
- **Headers on a short piece**, under about 15 lines.
- **Title Case Headings.** Use sentence case.
- **Emoji on headings or list items** (✨, 🚀, ✅ checklists). Casey's reply opener and closing markers are the only emoji.
- **Small tables**: two columns and two rows, or a "Key takeaways" box. Write prose.

### FP12. Generic content and tone

- **Generic claims** that would be true of any change: "improves reliability and maintainability". Say the specific thing this change does.
- **Placeholder examples** (foo, bar, "Company X") when a real one from the code or the conversation exists.
- **Agreeing before checking.** In an analysis of 47,000 shared ChatGPT conversations, replies opened with "yes" ten times as often as "no". Check first, and say "no" plainly when the answer is no.
- **Upbeat closers**: "This lays a strong foundation for future improvements." Delete, or name the follow-up.
- **Forced symmetry**: every option gets exactly three pros and three cons, and every section the same shape. List what is true.
- **Restating** the question, or explaining what the reader already knows.
- **Literary imagery** in technical prose: "a quiet failure", "the logs whisper", "a lighthouse of stability".

### FP13. Fabrication

The strongest tell and the most damaging one: a link that 404s, a citation that doesn't say what's claimed, a function that doesn't exist, a number that came from no command output. Cite only what you opened in this session. Quote the deciding line. Check code links with `git show <sha>:<path>` before sending. If something is unverified, say so.

## Over-correction

Fixing tells mechanically creates new ones.

- **Synonym cycling.** Rotating "delve" through "dig into", "explore", and "unpack" is itself a known tell (older models did it to avoid repetition). Repeat the plain word.
- **Forced casualness.** Slang, "tbh", and planted typos are a performance. Casey's voice is plain, not chummy.
- **Stripping every connector.** "But", "so", and "because" are fine. The tell is stacked formal transitions.
- **Rhythm by formula.** Alternating short and long sentences on a schedule is a pattern too. Let each sentence be as long as its idea.

## Self-check before sending

1. Run `casey_lint.py` with the right `--type`. Each `FP` finding points to a section above.
2. Reread for what the linter can't see: inflated significance (FP3), contrasts it missed (FP5), hedges (FP9), and generic claims (FP12). Two or more in one paragraph means rewrite that paragraph.
3. Check every link, quote, and number against something you actually opened (FP13).

## Sources

As of December 2026. Tells drift with each model release, so revisit this list when the model changes. Wikipedia already files em dashes, "In conclusion", and promotional tone under "historical indicators" for 2022 to 2025 models.

- [Wikipedia: Signs of AI writing](https://en.wikipedia.org/wiki/Wikipedia:Signs_of_AI_writing), with its [Style](https://en.wikipedia.org/wiki/Wikipedia:Signs_of_AI_writing/Style) and [Markup](https://en.wikipedia.org/wiki/Wikipedia:Signs_of_AI_writing/Markup) subpages
- [Kobak et al., excess vocabulary in PubMed abstracts](https://arxiv.org/abs/2406.07016) (Science Advances, 2025)
- [Juzek and Ward, why LLMs overuse "delve"](https://arxiv.org/abs/2412.11385) (COLING 2025)
- [Reinhart et al., grammatical style of LLMs vs humans](https://arxiv.org/abs/2410.16107) (PNAS, 2025)
- [Russell, Karpinska and Iyyer, heavy ChatGPT users as detectors](https://arxiv.org/abs/2501.15654) (2025)
- [Liang et al., LLM-modified peer reviews](https://arxiv.org/abs/2403.07183) (2024)
- Vendor phrase lists, methods unaudited: [Pangram](https://www.pangram.com/blog/walking-through-ai-phrases), [GPTZero](https://gptzero.me/news/most-common-ai-vocabulary/), and Graphite's 2026 study via [Gizmodo](https://gizmodo.com/this-matters-researchers-identify-thousands-of-new-tells-in-ai-writing-2000820447)
