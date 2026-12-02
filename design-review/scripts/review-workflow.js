export const meta = {
  name: 'design-review',
  description: 'Adversarial architecture review of a design doc: blind alternative architectures, simplification and correctness critics with verifiers, and a judge report',
  phases: [
    { title: 'Architect', detail: 'architects design from the requirements-only brief, never seeing the proposal' },
    { title: 'Critique', detail: 'critics read the full design' },
    { title: 'Verify', detail: 'each critic\'s findings checked against the doc and the code' },
    { title: 'Judge', detail: 'compare alternatives with the proposal and write the report' },
  ],
}

//
// Run with Workflow({scriptPath, args}). args: {title, brief, designDir, codeContext,
// forbidden?, architects?, critics?}. See design-review/SKILL.md.

const A = args || {}
if (!A.brief || !A.designDir || !A.title) throw new Error('args needs title, brief and designDir')

const CONTEXT = `Context: ${A.title}. The reviewer is a principal engineer who wants to simplify the system, no holds barred, and wants real alternative architectures, not just comments.

${A.codeContext || ''}
Cite file:line for every code claim. Do not modify any file anywhere.`

// The default lenses suit a distributed control-plane design; override per design via args.
const ARCHITECTS = A.architects || [
  { key: 'minimal-state', angle: 'Minimize shared and standing state. Find the design where the least information crosses component or cluster boundaries and the fewest long-lived new objects exist. Ask whether each piece of state must exist for the whole lifetime, only for the duration of one operation, or could travel on an object that already exists.' },
  { key: 'single-authority', angle: 'Single source of truth. Find the design where exactly one authority decides each contested fact at any instant, so conflicts are structurally impossible rather than prevented by a protocol between peers. Consider a designated owner, leases or fencing, and how the hand-off is observed without a synchronous call on a hot path.' },
  { key: 'reuse-shipped', angle: 'Maximize reuse of shipped machinery. Find the design that adds the fewest new concepts by bending what the codebase already ships. Read the code to see what exists before inventing anything.' },
]

const CRITICS = A.critics || [
  { key: 'simplification', focus: `For every new concept the design introduces (each CRD, field, condition, role, state, controller responsibility, sync path, prerequisite), ask what breaks if it is deleted, merged into a neighbor, or replaced by something already shipped. Look for concepts that exist only to patch a problem another concept created, state duplicated where it could be derived locally, lifecycle phases that could collapse, prerequisites that push large cost onto operators, and places where the docs disagree with each other.` },
  { key: 'correctness', focus: `Attack correctness as a distributed system. Walk the interleavings of: the commit point, sync lag, partitions, controller restarts, stale caches, peer removal and re-add, retries after failure, deletion mid-operation, chains of operations, and configuration changes mid-flight. For each field, who is the single writer, and is that enforced or conventional? What leaks or blocks forever when a peer is permanently gone? Does any cleanup depend on a peer being reachable? Check every claim about how existing code behaves against the code.` },
]

const ARCH_SCHEMA = {
  type: 'object',
  properties: {
    name: { type: 'string' },
    one_line: { type: 'string' },
    core_idea: { type: 'string', description: 'One paragraph: the idea that makes it simple' },
    components: { type: 'array', items: { type: 'object', properties: { component: { type: 'string' }, responsibility: { type: 'string' }, new_or_changed: { type: 'string', enum: ['new', 'changed', 'unchanged'] } }, required: ['component', 'responsibility', 'new_or_changed'] } },
    api_changes: { type: 'array', items: { type: 'string' } },
    flow: { type: 'array', items: { type: 'string' }, description: 'Numbered steps, one component action each, covering the full lifecycle including failure and cleanup' },
    shared_state: { type: 'string', description: 'What state crosses boundaries, who writes it, who reads it, and what happens when a peer is unreachable' },
    failure_handling: { type: 'string' },
    requirements_coverage: { type: 'array', items: { type: 'object', properties: { requirement: { type: 'string' }, how: { type: 'string' }, gap: { type: 'string' } }, required: ['requirement', 'how', 'gap'] } },
    requirements_challenged: { type: 'array', items: { type: 'object', properties: { requirement: { type: 'string' }, why_it_costs_complexity: { type: 'string' }, proposed_relaxation: { type: 'string' } }, required: ['requirement', 'why_it_costs_complexity', 'proposed_relaxation'] } },
    moving_parts: { type: 'integer', description: 'New or changed controllers, CRDs, and cross-boundary sync paths' },
    weaknesses: { type: 'array', items: { type: 'string' } },
    code_evidence: { type: 'array', items: { type: 'string' } },
  },
  required: ['name', 'one_line', 'core_idea', 'components', 'api_changes', 'flow', 'shared_state', 'failure_handling', 'requirements_coverage', 'requirements_challenged', 'moving_parts', 'weaknesses', 'code_evidence'],
}

const FINDINGS_SCHEMA = {
  type: 'object',
  properties: {
    findings: {
      type: 'array',
      items: {
        type: 'object',
        properties: {
          title: { type: 'string' },
          location: { type: 'string', description: 'doc file:line' },
          quote: { type: 'string', description: 'The exact design text the finding reacts to' },
          problem: { type: 'string' },
          suggestion: { type: 'string', description: 'Concrete simplification or fix' },
          impact: { type: 'string', enum: ['major', 'moderate', 'minor'] },
          code_evidence: { type: 'string' },
        },
        required: ['title', 'location', 'quote', 'problem', 'suggestion', 'impact', 'code_evidence'],
      },
    },
  },
  required: ['findings'],
}

const VERDICT_SCHEMA = {
  type: 'object',
  properties: {
    verdicts: {
      type: 'array',
      items: {
        type: 'object',
        properties: {
          id: { type: 'integer', description: 'The finding id from the input list' },
          verdict: { type: 'string', enum: ['confirmed', 'weakened', 'refuted'] },
          evidence: { type: 'string', description: 'Quote or file:line that decides it' },
          corrected_problem: { type: 'string' },
          already_addressed_in_rationale: { type: 'boolean' },
        },
        required: ['id', 'verdict', 'evidence', 'corrected_problem', 'already_addressed_in_rationale'],
      },
    },
  },
  required: ['verdicts'],
}

const FORBIDDEN = A.forbidden || `anything under ${A.designDir}`

function architectPrompt(a) {
  return `${CONTEXT}

You are an independent architect. Design a complete architecture that meets the requirements in ${A.brief}. Read that brief fully first.

Your angle: ${a.angle}

Rules:
- Do not read ${FORBIDDEN}. You must not see the existing proposal; the point is an unanchored design.
- Read the code to check your design is buildable and to find what already exists. Cite file:line.
- Aim for the simplest system that meets the requirements. Count every new controller, CRD, field and sync path as a cost.
- You may challenge requirements or prerequisites that drive most of the complexity. Say what relaxing each buys, and still say how your design meets the requirement as written, or name the gap.
- Cover the full lifecycle: creation, the main operation, its failure or cancellation, repeats and chains, deletion, and a peer being unreachable or removed.
- Be honest about weaknesses.`
}

function criticPrompt(c) {
  return `${CONTEXT}

You are the ${c.key} critic for the design in ${A.designDir}. Read every file there.

${c.focus}

For each finding quote the design text with file:line, describe the concrete failure or the complexity it costs, and propose a fix that removes mechanism rather than adding it where possible. Check the design's own rationale or alternatives section: if it already considered and rejected your idea, say whether the rejection holds. Report at most 15 findings, strongest first.`
}

function verifyPrompt(c, findings) {
  return `${CONTEXT}

You are an adversarial verifier. A ${c.key} critic reviewed the design in ${A.designDir}. Critics overstate; try to refute each finding. Read the cited design text in context (the whole section, plus any other doc that addresses the same point, especially the rationale), and read the cited code.

Return one verdict per finding, keyed by its id:
- confirmed: it holds as stated;
- weakened: a real issue, but smaller or different than claimed (say what actually holds);
- refuted: the design already handles it, or the code claim is wrong.
Default to refuted when the design explicitly addresses the scenario and you cannot construct a concrete failure. Flag when the rationale already considered and soundly rejected the suggestion.

Findings:
${JSON.stringify(findings.map((f, id) => ({ id, ...f })), null, 2)}`
}

// Architects and the critic-then-verifier chains run concurrently; the judge needs all of them.
const archPromise = parallel(ARCHITECTS.map(a => () =>
  agent(architectPrompt(a), { label: `architect:${a.key}`, phase: 'Architect', schema: ARCH_SCHEMA, effort: 'high' })
    .then(r => r && { angle: a.key, ...r })))

const critiquePromise = pipeline(
  CRITICS,
  c => agent(criticPrompt(c), { label: `critic:${c.key}`, phase: 'Critique', schema: FINDINGS_SCHEMA, effort: 'high' }),
  (res, c) => {
    if (!res || !res.findings.length) return { critic: c.key, findings: [], verdicts: [] }
    return agent(verifyPrompt(c, res.findings), { label: `verify:${c.key}`, phase: 'Verify', schema: VERDICT_SCHEMA })
      .then(v => ({ critic: c.key, findings: res.findings, verdicts: v ? v.verdicts : [] }))
  },
)

const [archs, critiques] = await Promise.all([archPromise, critiquePromise])
const alternatives = archs.filter(Boolean)
const reviewed = critiques.filter(Boolean)

// Join each finding to its verdict by id, so the judge sees the verifier's corrected reading.
const merged = reviewed.flatMap(r => r.findings.map((f, id) => {
  const v = r.verdicts.find(x => x.id === id)
  return { critic: r.critic, ...f, verdict: v ? v.verdict : 'unverified', verifier_evidence: v ? v.evidence : '', corrected_problem: v ? v.corrected_problem : '', already_addressed_in_rationale: v ? v.already_addressed_in_rationale : false }
}))
const count = k => merged.filter(f => f.verdict === k).length
log(`${alternatives.length}/${ARCHITECTS.length} architectures; findings: ${count('confirmed')} confirmed, ${count('weakened')} weakened, ${count('refuted')} refuted, ${count('unverified')} unverified`)

const report = await agent(`${CONTEXT}

You are the judge. Read the full proposed design in ${A.designDir} (all files, especially its rationale and alternatives) and the requirements brief ${A.brief}. Then weigh the inputs below and write the final review report as markdown.

1. Alternative architectures, designed blind from the requirements only:
${JSON.stringify(alternatives, null, 2)}

2. Critic findings with adversarial verdicts (refuted ones are wrong; state weakened ones as corrected_problem says; unverified ones need your own check):
${JSON.stringify(merged, null, 2)}

Sections:
- "## Verdict": two or three sentences. Is the proposal's complexity justified by the requirements, or is there a materially simpler design? Name it.
- "## Comparison": a table with the proposal and each alternative as rows; columns: core idea, moving parts (count the proposal the same way as the alternatives), shared state, safety of the contested fact, behavior when a peer is gone, operator prerequisites, requirement gaps.
- "## Recommended architecture": the alternative, hybrid, or the proposal itself if it wins. Core idea, the flow as a numbered list, what it deletes from the proposal, what it costs, risks. If the author's rationale already rejected it, say whether that rejection holds.
- "## Requirements worth challenging": a table of requirement, what it drives, what relaxing buys, who must agree.
- "## Simplifications that apply even if the current shape stays": strongest first, each with doc file:line, a short quote, the problem, the change.
- "## Correctness risks": strongest first, each with the interleaving that breaks it and the fix.
- "## Unverified preconditions": every claim that the verdict or recommendation depends on and that you could not check in code. One line each, with what would settle it.
- "## Other alternatives considered": one paragraph each, with why not recommended.
- "## Discarded findings": one line per refuted finding and why.

Write plain sentences for a principal engineer; define uncommon terms in one clause. No em dashes. Say which code claims you read yourself and which come from the inputs. Return only the markdown report.`, { label: 'judge', phase: 'Judge', effort: 'high' })

return { report, alternatives, findings: merged }
