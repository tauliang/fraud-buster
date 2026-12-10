# Story #80 — Dated reference qualification

Implemented pinned JSON/OIG CSV import, exact NPI screening, role/program/date/waiver-aware interval context, cardinality-preserving reconciliation, reference provenance and explicit historical coverage gaps. Benchmarks distinguish convictions/pleas with primary documents and exact identity from allegations or unresolved matches; missing benchmark support does not become negative labels.

Verification: 22 focused investigation tests passed with 93.96% combined investigation coverage. Tests exercise reinstatement, wrong program/role, future known-at dates, waiver and boundary months, duplicate reference rows, altered files, official OIG CSV interpretation and incomplete case identity. RED was observed before implementing the reference package and source-manifest adoption helper.

Downloaded the official OIG active snapshot externally: 10,802,977 bytes, SHA-256 `7483d47bc48734f7955095d51d13dd1111b11cc8a60f54ebe894806e6c293c03`, from `https://oig.hhs.gov/exclusions/downloadables/UPDATED.csv`. It is current-context evidence; it cannot reconstruct all 2018–2024 exclusions or prove any payment was improper.

A verified NPI/document-linked held-out fraud benchmark, complete historical identities and independent investigator review remain unavailable. Live benchmark/promotion acceptance is not claimed. Clinical family mapping remains explicitly unqualified.

Reference changes do not require rewriting already qualified original cells: `adopt_population` checks unchanged source specifications, partition policy, dependency lock and exact curation-code bytes against the original commit, re-verifies all source/artifact bytes, and retains the original protocol/result as immutable provenance. Any code/policy/source difference requires rebuilding. This is a deliberate integration correction to the whole-protocol cache boundary, not unverified cache adoption.
