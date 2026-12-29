# Optional shared analysis execution

The shared TLS/OIDC deployment can optionally execute already accepted, scoped R001 analysis requests through persistent Dagster and publish their closed evidence snapshots. It requires an operator-reviewed qualified count input mapping. It never discovers source policies, imports arbitrary client code, activates a release channel, or enables money, models or probabilistic linkage. The existing shared deployment and local fictional Compose defaults are unchanged.

## Operator input contract

Prepare one private JSON file with exactly `contract_version: 1` and `entries`. Each entry has exactly:

- `input_key`: `mapping_key(resolved)` from `fraud_buster.operations.shared_analysis`, applied to the server's immutable accepted analysis `resolved` record. It hashes every resolved source/scope/rule field except the request UUID, so one reviewed basis can cover repeated accepted requests without accepting a different body or source version.
- `approval`: a retained operator `reviewer` identity and a 64-character `evidence_hash` for the review record. These fields document an operator decision; a caller-supplied approval flag is not an authority. Keep the review record and mapping in controlled operator storage and include them in operational backups.
- `inputs`: the existing qualified `CountInput`, including typed-facts artifact, quality policy, complete ledger, available count capability and passed foundation checks.
- `context`: the matching existing `RunContext`. Pin the real dependency-lock SHA-256 and Python runtime version. Preserve its semantic fingerprint/input identities. Resource limits must fit the configured deployment budgets. The adapter supplies only the operational run UUID, owner token, attempt and configured storage roots.
- `sources`: complete `SourceEvidence` records for exactly the accepted revisions, retaining original artifact hash/URI/bytes, reviewed adapter and normalization policy. Artifacts must use the configured raw or immutable artifact store; typed facts use the immutable artifact store.
- `rule`: exactly the accepted registered R001 rule/configuration. Reference interpretation remains gated; this adapter does not implement other rule families or multi-rule publication.

Do not generate a qualified ledger by declaring missing months zero or choosing an unreviewed source policy. A missing mapping produces `blocked/operator_mapping_required`; unqualified or mismatched inputs produce `blocked/operator_input_unqualified`. Blocking an existing executor first requires confirmed cancellation; unavailable executor observation remains `blocked_pending_executor`, never a completed result. A blocked request remains immutable; after correcting the reviewed basis, submit a new authorized request with a new idempotency key.

The manifest is at most 64 MiB, must be an existing absolute nonsymlink regular file and must match the explicitly configured whole-file SHA-256. Changing it requires review and a new configured digest; no HTTP request can select its path or digest.

## Explicit deployment

Complete the existing [shared deployment prerequisites](deployment.md): canonical disjoint raw/build/artifact/Dagster stores, shared OIDC issuer/audience/JWKS configuration, database and cursor secrets, TLS certificate/key and applied migrations. The optional profile retains those requirements, private networking and UID 10001. The manifest's container artifact/root paths must match that deployment.

Set `FRAUD_BUSTER_ANALYSIS_MANIFEST_HOST` to the existing reviewed JSON file and `FRAUD_BUSTER_ANALYSIS_MANIFEST_SHA256` to its verified digest. The additional bind mount is read-only and cannot create a missing host path. Since the existing deployment wrapper selects one fixed Compose file, validate the same physical roots before explicitly selecting the optional override:

```sh
FRAUD_BUSTER_HOST_ROOTS_JSON="$(.venv/bin/python - <<'PY'
import json, os
from fraud_buster.operations.host_paths import validate_host_roots
print(json.dumps(validate_host_roots(os.environ), sort_keys=True))
PY
)" &&
export FRAUD_BUSTER_HOST_ROOTS_JSON &&
docker compose -f deploy/compose.yaml -f deploy/compose.analysis.yaml \
  --profile shared-analysis config --quiet &&
docker compose -f deploy/compose.yaml -f deploy/compose.analysis.yaml \
  --profile shared-analysis up --build -d
```

Do not proceed to Docker if physical-root validation fails. The override adds only a private `analysis-worker` and exposes the fixed completion-capable job in the existing private user-code service. The existing Dagster daemon dequeues it with the configured one-build concurrency. Do not publish Dagster or database ports or substitute local demo authentication. Use both Compose files and the same profile/project for later logs/stop commands.

The worker reads `FRAUD_BUSTER_ANALYSIS_MANIFEST` at its fixed container mount and the explicit digest, and connects to `/app/workspace.yaml`. Persistent Dagster stores run/code origins. A private descriptor binds the accepted request and attempt; a changed descriptor is blocked and its queued executor is cancelled. Lost acknowledgements attach to the deterministic run, active attempts renew their owner lease, and expired missing/failed/cancelled executors are reconciled before another writer is granted. Temporary RPC failure remains retryable and visible as `analysis_executor_unavailable`.

The fixed job runs count features, R001, original-row evidence and a closed publication manifest. It does not write a ready catalog snapshot itself. The existing `reconcile_run` rechecks immutable request inputs, attempt ownership and cancellation, verifies completion/artifacts, and commits the snapshot and request outcome transactionally without channel activation. Old cases retain their original evidence. Completion cache reuse revalidates its owner, seal, artifact bytes and original evidence.

## Verification and release limits

The focused suite uses synthetic PostgreSQL and immutable artifacts, a real private Dagster gRPC workspace, persistent queue, the actual queue-daemon dequeue iteration and the fixed producer. It checks missing/unqualified mappings, source/scope/rule/runtime/budget changes, checksum/descriptor tampering, lost submission acknowledgement, cancellation, expired-owner recovery, verified receipt reuse, one publication and unchanged active channel. Compose validation runs without starting a VM or requiring live credentials.

This optional adapter has not been activated against live shared TLS/OIDC hosting or real HHS inputs. It supplies software wiring; it does not supply a reviewed source/policy mapping, hosting identities/secrets, measured full-source performance, a production restore rehearsal or independent human investigator dispositions. Those remain explicit deployment and pilot gates.
