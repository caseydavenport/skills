# Context Examples

Worked examples of Casey Davenport's writing across different contexts. The
scenarios here are invented, but the tone, length, and structure match how he
writes. Read this file when you need to calibrate your tone for a specific
context type.

## Table of Contents

1. [Commit Messages](#commit-messages)
2. [Code Review Comments](#code-review-comments)
3. [JIRA Issues](#jira-issues)
4. [JIRA Comments](#jira-comments)
5. [GitHub Issue Descriptions](#github-issue-descriptions)
6. [GitHub Issue Comments (Community)](#github-issue-comments-community)
7. [Slack Messages](#slack-messages)

PR description and release note examples live in the caseydavenport:pr skill (describe mode).

---

## Commit Messages

**Subject line pattern:**
- Imperative mood ("Add", "Fix", "Move", "Update", "Use")
- No trailing period
- No conventional commit prefixes (no `feat:`, `fix:`, `chore:`)
- No Claude/AI attribution lines (no Co-Authored-By)
- Be specific: name the concrete things that changed, not just the category
- Use `Component:` prefix when scoped to one component (e.g., `felix:`,
  `IPPool:`, `typha:`)
- Work-in-progress commits can be very terse

**Good subjects:**
```
IPPool: add CEL XValidation for blockSize and natOutgoing constraints
Make findSlot constant time by computing the table index directly
Configure logrus formatting and fix rate limiter noise in IPAM tests
Fix tests
Address code review comments
Fixups
```

**Good subject + body:**
```
Configure logrus and raise rate limits in IPAM FV tests

- Set up debug logging with the calico formatter
- Bump client-go QPS/burst so tests don't get throttled on envtest
- Bail out of work loop early on context cancellation
```

**Bad:**
```
feat: add new mutating admission policy support for Calico webhooks
This commit adds comprehensive support for...
Co-Authored-By: ...
```

---

## Code Review Comments

### Suggestion framed as question
> Do we actually expect a nil `lease` here ever? Sounds like a bug if we hit
> that branch. I'd suggest handling it explicitly with an error log.

### Quick approval with note
> One question / comment but otherwise this LGTM.

### Overstepping gracefully
> VERY possible I am missing important context here, but thought I'd do a
> fast drive-by with some minor thoughts

### Self-correction
> Yes, sorry for rehashing the approach - let's stick with the agreed plan, it
> just got me thinking!

### Architectural context in review
> Yeah, that's an interesting one. I am trying to clean up some of the mess in
> how we lay out our packages as part of the widget refactor. We have a few
> things:
>
> - `pkg/driver/linux` - the Linux driver, which talks to the kernel.
> - `pkg/driver/common` - helpers shared between drivers.
> - `pkg/model` - the in-memory model, which knows nothing about the
>   kernel.
>
> So, I think you are correct that this is in the right place. I am just getting
> turned around a little bit by naming!

### User-facing docs suggestion
> I think we can give a bit more context on these comments - they are ultimately
> user facing. e.g., "When Enabled, the agent caches widget lookups on this
> node itself. When disabled, every lookup goes to the upstream service and
> nothing is stored locally"
>
> Or something like that.

### Naming bikeshed - thinking out loud
> Maybe something like one of these?
>
> - widgetCaching: Local / Upstream
> - lookupCacheMode: Local / None (Upstream?)
> - cacheMode
>
> ?

### API design feedback with hedging
> I do sort of wonder if we should be moving towards using native k8s label
> selectors moving forward. They are easier to validate using CEL rules, and are
> more familiar to users.
>
> They are however, less expressive than what our selector language can do. So
> depends on needs.

### Defensive coding question
> Do you foresee any scenarios where this retry is going to be necessary?
>
> It shouldn't be a problem, just wondering if there was something you had in
> mind or if this is more defensive. I suppose there could be race conditions
> between listing the routes and the links.

---

## JIRA Issues

### Bug - precise root cause
> Felix does not apply policy to pods with more than 8 IP addresses. Pods with
> 8 or fewer addresses are programmed without issue. Clusters running pods with
> several secondary addresses see no policy enforced on any of them.
>
> Root cause appears to be in the endpoint converter, which truncates the
> address list but then compares the length against the original list - so
> every update for a pod over the limit is discarded.

### Story - gap analysis with recommendation
> The node controller's cleanup does some work beyond what the new IPAM
> garbage collector covers:
>
> * Release IPs held by pods that no longer exist (tracked separately)
> * For nodes that have been deleted, remove the block affinities they held
>
> Audit the cleanup paths in `kube-controllers/pkg/controllers/node/` and
> verify that each one is either replicated in the garbage collector, handled
> by a finalizer, or no longer needed when using the Kubernetes datastore.

### Task - clear scope with PR links
> Migrate several BGP peering tests into the calico monorepo e2e/ package,
> plus add new tests that didn't exist before.
>
> PR: https://github.com/projectcalico/calico/pull/12345

---

## JIRA Comments

### Linking a fix
> I believe this is the fix: https://github.com/projectcalico/calico/pull/12346

### Status update with nuance
> Defaulting of the `projectcalico.org/tier` label is now covered by PR
> https://github.com/projectcalico/calico/pull/12347 (merged Mar 3). Remaining
> item: defaulting of `spec.order` on staged policies - needs investigation on
> whether this is still needed when using CRDs directly.

### Quick resolution
> The operator doesn't actually render that field for this platform, so this is OK.

### Investigating - sharing reasoning
> I think the error logs called out in the issue are benign and a red herring.
> Namely, I suspect they are the same as this issue: [link] Which is an upstream
> logging bug that already has a fix in progress. But, that doesn't explain
> the other symptoms.

### Requesting diagnostics - specific commands
> is there any chance we can get log files from the kube-apiserver pods?
> Specifically I'd like if they could attempt to access some
> projectcalico.org/v3 APIs and capture the logs from the apiserver pods in the
> kube-system namespace while they do

### Redirecting
> I believe you will need to work with PM to answer that question.

---

## GitHub Issue Descriptions

### Problem discussion with TL;DR and conversational headings
> This issue comes up frequently enough that I think it warrants its own parent
> issue to explain and discuss.
>
> ## **TL;DR**
>
> **Don't edit the `calico-node` DaemonSet by hand.** The operator owns it and
> will revert your changes on the next reconcile.
>
> ## **Ok, but why do it that way?**
>
> Well, it's partly because the operator needs to keep the installation
> consistent across upgrades, and partly due to historical reasons. [...]
>
> ## **Pain points**
>
> Yes, this model is not perfect and has a few known (non-trivial) pain points
> that I would love to resolve.
>
> ## **Can we make it better?**
>
> Maybe. I hope so! But the solutions are not simple.

### Simple removal request
> The single-node etcd manifest was always meant as a demo.
>
> It was a quick way to try Calico before we supported the Kubernetes datastore
> well, but now we do!
>
> We should remove the documentation and manifests that deploy it - it results
> in lots of confusing behaviors since it isn't meant to be run in production.

---

## GitHub Issue Comments (Community)

### Patient explanation with validation
> 100% agree this is confusing, and it's why I raised this issue. The fact that
> `calico.yaml` doesn't include the Calico API server by default makes this even
> more confusing, but it's worth noting that the primary install method via
> `tigera-operator.yaml` _does_ install this API server by default.

### Redirecting scope diplomatically
> @user please raise a separate issue for that and ping me on it - this is a
> high-level tracking issue for discussing general strategy, not for individual
> diagnosis.

### Nudging upgrade
> > Calico version: 3.20.1
>
> This is a pretty ancient version of Calico that is long since out of support.
> I'd recommend updating to a more modern version of Calico and seeing if you
> hit the same issue.

### Honest about not knowing
> Really, the managed offering should be including the Calico API server. To be
> honest, I wasn't aware it wasn't already. I think the "best" way in your
> scenario would be to use `calicoctl`, but obviously that's not ideal.

---

## Slack Messages

### Requesting review - friendly, specific
> I've got a relatively simple PR to add some printcolumns to our CRDs so that
> when you do kubectl get on one of our CRDs, it shows more than just the object
> name. Any takers to review my lil' PR?? [link]

### Requesting review - team channel
> Heya team, for my widget cleanup work I have to move a few validation
> functions into a shared package. I've got a first take at that in this PR:
> [link]
> Is there anyone who would like to sign up as a reviewer for this?

### Nudging politely
> Any @widget-dev able to take a look at this tomorrow? The first PR is
> approved to be merged, and the follow-up PR is ready to review soon
> as well, so nearing the point that this PR will be the blocker.

### Quick status
> Yep, I'm working on it

### Humorous self-awareness
> I am worried that this tooling is letting me write patches far faster than I
> can find reviewers for them :sweat_smile:

### Firm disagreement with reasoning
> It absolutely makes sense to merge this because it gets the code built and
> run through CI and lets me move the follow-up forward more efficiently. I'm
> still not convinced that putting this logic in the sync loop is even correct,
> and I do not think it's a blocker.

### Scoping a PR
> That's a cool idea - and might be something we want to do, but let's leave it
> out of this PR to keep things simpler. Don't want to burden this PR with more
> structural changes!

### Test design guidance
> SGTM - for the most part, we don't even really need to write tests for
> various inputs unless they actually trigger additional end-to-end flows through
> the system (i.e., if modifying API params are just testing different paths
> through the internals of one component, it's not really a good fit for an e2e
> and we could do it more efficiently / reliably with UT / FV)

### Casual thanks
> np, thanks for doing the heavy lifting :grin:
