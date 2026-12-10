# Iteration 8: Member-level evidence assessment

Added explicit credibility prerequisites: three distinct NPIs, relevant observed connectivity, three-month stability, applicable independent facts for at least two separately qualified members, benign-explanation checks and distinct authenticated reviewers. Hub-dependent groups additionally require a reviewed central mechanism connecting two supported members. A single excluded member cannot qualify its neighbors. Future actions, reinstated intervals and wrong-role matches cannot supply applicable context.

Review attestations require an Ed25519 signature from the server review-event issuer, the configured trusted public key, matching community ID, expiry and event/case references. Self-asserted reviewer names or a verified boolean are rejected. Production signing must originate in the existing authorized case workflow; there is no automatic reviewer or fabricated decision. Missing reviews produce provisional snapshots, with member-specific affected/contextual labels and failed prerequisites preserved.

Behavioral RED: the initial unconditional credible status failed five negative tests. GREEN: seven tests, 98.53% module coverage, including a synthetic signed two-reviewer positive case, invalid signature, wrong community, same-reviewer and missing-explanation cases, plus the manifest-to-assessment integration path.

Synthetic keys and reviews establish software mechanics only. No authenticated independent review has been performed on the real population, so no real credible cluster is established.
