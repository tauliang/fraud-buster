# Review provider connections

Open **Clusters**, choose a family and service month, and scroll to **Network checks**. The chart previews up to 50 nodes and 100 edges. Enter a **Connection number** to inspect any directed observation in the full published one-hop neighborhood. The source preview is capped at 200 rows. The checks use the complete scoped row map.

The dossier requires read access to both billing and servicing scopes. The detail API returns all counts, identities and connection evidence under the same authorization check. It compares only published snapshots from that same run with identical required scopes. No new search by provider ID is exposed.

## Challenge a proposed group

1. **Check coverage.** The denominator includes released lines on scoped rows in the selected month, including boundary activity. The numerator counts lines with a structurally valid servicing NPI. A zero numerator blocks interpretation. A complete graph describes the available observations within its declared boundary. It cannot restore missing identifiers.
2. **Inspect the source.** Check roles, date, HCPCS, line volume, the matched source row ID and the publisher file digest. A mismatch blocks group checks. Pair weight combines both directions and all codes in the family, normalized by the providers’ incident volumes. Self-billing stays visible as a source observation and contributes no pair weight.
3. **Check continuity.** The group with the highest positive member overlap in the preceding calendar month provides the comparison. Jaccard overlap divides shared members by the union. Cluster labels can change. Ties, an absent month or no overlap leave the comparison unresolved. Joining and leaving describe the observed groups only. Selection and source coverage may change.
4. **Remove the busiest member.** For groups of at least three, remove the provider touching the most released lines between distinct members. Ties use the lowest NPI and are disclosed. Compare the largest connected component before and after removal. A disconnected group may reflect a shared laboratory, scheduling arrangement or billing service. Check agreements and enrollment records.
5. **Check independent records.** Only direct, exact-NPI facts from the retained curator-qualified organization reference can establish a documented affiliation. Check the publisher, document digest, knowledge date and coverage of the entire service month. End dates are exclusive. The view flags expired, future, disputed and partial intervals. Missing references, unresolved integrity checks or a lineage or reference file over 8 MiB leave the record unavailable for interactive review. Similarity, timing, addresses and shared codes supply no affiliation evidence.

A provisional candidate stays provisional. Independent corroboration is displayed only for members already qualified by the published review assessment. Neither graph stability nor an affiliation establishes misconduct.

## Demonstration fixtures

Both examples in [the network tests](../../tests/unit/investigations/test_network_context.py) are synthetic.

| Example | Observation | After removing the busiest member |
| --- | --- | --- |
| Legitimate shared-service hub | 100 practices use a shared laboratory | Largest component shrinks from 101 to 1. No pairs remain. |
| Stable connected group | Three providers retain identical membership across two months despite changed labels | Two members remain connected. Independent review is still required. |

The [10,335-node replay](NETWORK.md) is a separate engineering benchmark. It supplies no connection to the historical 97530/97110 biller. The historical pair lacks usable servicing IDs. A connected ring or common control cannot be inferred.

Run the Python checks in the locked environment with the project virtual environment on the executable path.

```sh
python -m pytest tests/unit/investigations/test_network_context.py tests/integration/api/test_clusters.py \
  --cov=fraud_buster.investigations.network_context --cov=fraud_buster.api.cluster_routes \
  --cov-branch --cov-fail-under=80
cd web
npm run coverage -- src/features/clusters --coverage.include='src/features/clusters/ClusterWorkspace.tsx' \
  --coverage.include='src/features/clusters/NetworkEvidence.tsx'
npm run e2e -- e2e/network.spec.ts e2e/clusters.spec.ts
```
