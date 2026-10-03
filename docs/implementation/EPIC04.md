# Epic 04 implementation record

Branch `feat/epic04` starts at `e67a0e3`, after Epic 03 merged to main.

## Story 04.1: deterministic physical row reader

`read_located_batches` streams each Parquet row group in order and assigns zero-based row-group, row-in-group and global physical coordinates before transformation. SHA-256 row identities include the pinned revision and authoritative group coordinates. Batch size does not affect identity. Original Arrow fields and schema metadata remain intact. Reserved locator column collisions and invalid revision/batch contracts are rejected; missing, corrupt and symlinked inputs fail visibly. The caller supplies an already verified, retained read-only revision.

D01 fixture: two identical `same` payloads in two one-row groups produce distinct identities at `(0,0,0)` and `(1,0,1)`. A seven-row fixture preserves all identities across batch sizes 1, 2 and 65536. Empty groups preserve the original group coordinate of the following row. Dataset, program, provider role, revision and original schema metadata survive extraction.

Verification: `.venv/bin/python -m pytest tests/unit/curation/test_reader.py --cov=fiscal_sentry.curation.reader --cov-branch --cov-fail-under=80 -q`: **17 passed, 95.45% branch-aware coverage**. Initial RED was the missing reader module. The full suite passed **240 tests, 90.97% branch-aware coverage** before this story was committed.

## Implementation decisions

- Reuse the clean dedicated checkout on the requested branch, following the prior epic workflow; cost if wrong: move the branch into an isolated worktree.

Story 04.1 pushed commit: `dc2663b`; [Linux CI passed](https://github.com/tauliang/fiscal-sentry/actions/runs/37083606731).

## Story 04.2: normalization without destructive repair

The pure `normalize_cell` interface dispatches to separate HCPCS, NDC, enrollment and revoked-source modules. It detaches the original logical record, preserves raw values and scope/locators, and emits flags alongside normalized values. Identifiers are trimmed without padding or digit repair. NPI categories distinguish missing, malformed, all-zero placeholders, failed check digits and structurally valid values; registry resolution stays unresolved. Check digits follow the [CMS Luhn specification](https://www.cms.gov/regulations-and-guidance/administrative-simplification/nationalprovidentstand/downloads/npicheckdigit.pdf).

Spending months use strict YYYY-MM calendar parsing. Invalid, negative, noninteger or overflowing counts stay null with reasons. Finite amounts convert through their shortest round-trip decimal representation, round to cents with ties away from zero, and undergo DECIMAL(38,2) overflow checks. Original binary floats and decimal rounding differences remain available. Negative adjustments are flagged; all amounts remain source diagnostics. NDC representations stay unvalidated.

Normalization policy requires an explicit version and rejects unknown settings. Enrollment interval conversion defaults to unsupported. Only an explicit inclusive-end policy permits a one-day conversion, with separate opt-in for absent open ends. Configured sentinels, malformed dates, reversed intervals and calendar overflow produce unknown intervals. Revocation observations retain effective dates without inventing historical coverage. Policy changes alter the recorded hash.

`write_typed_facts` validates the exact reviewed adapter and logical mappings, consumes located batches, and writes typed Parquet while retaining every original publisher column and Arrow type. It checks input/output row conservation and closes writers before immutable publication. Schema metadata pins the adapter, policy, revision and transform version. Fingerprints also include batch size and PyArrow version. Both empty and entirely null populations retain declared output types. Repeated identical builds reuse the artifact; policy changes produce a new artifact. Structural and interrupted storage failures publish nothing and remove private scratch. The function does not activate catalog snapshots; that remains a later pipeline responsibility.

Q03 fixture basis: fictional inputs include blank/all-zero/malformed/bad-checksum identifiers, ambiguous `1234-567-89`, malformed `2024-13`, nonfinite amounts, and positive/negative 1.005 ties. Expected decimal results are 1.01 and -1.01. Four two-row Parquet fixtures retain distinct physical identities and all original types. A reviewed additive string column remains preserved. The additive-column regression failed before aligning the writer with the existing adapter's string-valued additive types, then passed.

Focused verification: `.venv/bin/python -m pytest tests/unit/curation/test_normalize.py --cov=fiscal_sentry.curation --cov-branch --cov-fail-under=80 -q`: **48 passed, 92.03% branch-aware curation coverage**. Initial RED was the missing normalization module. The complete suite passed **288 tests, 91.48% branch-aware coverage** before this story was committed. Final review follows.

Story 04.2 pushed commit: `27400d8`; [Linux CI passed](https://github.com/tauliang/fiscal-sentry/actions/runs/37083927198).

## Final review and acceptance

The independent whole-branch review found one important defect: negative subcent observations rounded to zero cents lost their adjustment flag. HCPCS and NDC tests with `-0.004` failed before the fix and passed after checking the original finite amount's sign. The decimal stays `-0.00`, its raw value and `-0.004` rounding difference remain available, and the negative-adjustment flag survives.

Final verification: `PATH="$PWD/.venv/bin:$PATH" DO_NOT_TRACK=1 DBT_SEND_ANONYMOUS_USAGE_STATS=false .venv/bin/python -m pytest --cov=fiscal_sentry --cov-branch --cov-report=term-missing --cov-fail-under=80 -q`: **290 passed, 91.49% branch-aware coverage**. Every new curation module exceeds 80%. An offline-built wheel imports the reader, normalization and writer interfaces from an isolated temporary directory and passes the subcent-flag smoke assertion. No minor findings are deferred. Full-source performance and live interpretation qualification remain later iteration gates.

The review also considered two boundary decisions. Input hash verification and mutation prevention remain the caller's verified read-only revision contract; moving them into curation would require hash revalidation and mutation checks. Monetary qualification, product/registry resolution and live enrollment methodology remain diagnostic, unresolved or unsupported under the approved design; enabling those capabilities requires reviewed policies and new versioned artifacts.
