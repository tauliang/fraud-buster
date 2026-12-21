# From a lead to a draft recommendation

The case assignee can save a recommendation for one question or both. List the decision owner, the evidence that matters and the next step. Keep names, raw clinical text and identifying details outside narrative fields. A proposed escalation also requires an applicable program procedure. The application cannot send a request, initiate a recovery, decide intent or make a referral.

Use **Seek records** when the public counts are the only evidence. A reporting defect can explain missing identifiers while paid volume remains unresolved. A documented service can still have an unsupported unit count. Use **Continue review** for unresolved evidence and record corrections only against an explicit finding. Changes to the investigation require a new recommendation. Closing the native case also requires separate supported decisions and a current independent verification check.

## Access and reproduction

An assigned, verified analyst or reviewer can create one draft pair per case version. The restricted JSON includes the episode, timeline, approved receipt histories, alternative explanations, sample and examination denominators, opinions after disclosure, disagreements, urgent handoffs, payer differences and effort. Protect this download like the underlying case. Raw claims and clinical documents stay outside the application. The leadership file is a separate typed projection. It omits narrative, identities, aliases, source handles and coordinates. A missing amount stays unavailable. The total applies only to independently checked lines.

The case API accepts `recommend` and `export` on the same versioned command endpoint as the other investigation controls. Export takes empty parameters and preserves the current case version. Retrieve the immutable JSON using `GET /v1/cases/{case_id}/deep-dive/exports/{digest}/{summary|record}`. The API logs successful access, checks current scope and assignment, and verifies the digest and summary on download. Download again to reproduce the same artifact. The outer request ID changes. Previously downloaded copies remain subject to the receiving organization's controls.

## Two different clocks

Sponsor approval starts the planned work milestones. [Dated follow-up](../playbook/FOLLOWUP.md) instead starts separately on each examined line when both first opinions become visible. Day 90 and day 180 use the latest edition both available and actually received at or before the cutoff. An edition available on day 80 and received on day 91 first appears in the day 180 view. A day 181 receipt can appear only in the current view. The open or due status tracks outstanding source answers. A correction retires active verification and preserves the earlier decision, checked amounts and exported drafts.

See the [operator registry](REGISTRY.md) and [independent review protocol](REVIEWS.md).
