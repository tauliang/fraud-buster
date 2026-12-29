# Replaying the blocked provider network

On December 26, 2026, the graph worker reproduced the [December 10 stop](../implementation/1210_ACCEPTANCE.md#current-full-data-attempt) at **10,335 nodes and 10,590 directed observations**. The new policy processed the entire requested neighborhood and the two previous months needed to evaluate stability. No provider identifiers appear below.

The three months form a separate engineering benchmark. There is no evidence that this graph involves the 97530/97110 biller. Co-occurrence and stability alone cannot establish a fraud ring, common ownership or wrongdoing. The full population campaign, corroboration and investigator evaluation remain separate work under #77 and #89.

## Reproduce the measurement

Use the locked project environment, including the [model dependencies](../implementation/LOCAL_DEVELOPMENT.md). The operator must have the preserved `build_root` and readable immutable artifact store of the original campaign. Set `CAMPAIGN_ROOT` to their parent directory. Keep the work directory private and outside the checkout and input tree. The benchmark verifies the original protocol, features and scores manifest identities, the selected seed file and every edge partition. Missing or damaged inputs stop the replay.

```sh
umask 077
export PYTHONPATH=src
work=$(mktemp -d)
fresh=$(mktemp -d)
for target in "$work" "$work" "$fresh"; do
  .venv/bin/python -m fraud_buster.investigations.graph_replay \
    --campaign-root "$CAMPAIGN_ROOT" --work "$target" || exit 1
done
```

Expect three completed scopes each time and checkpoint reuse of 0, 3 and 0. Compare the output digests before sharing the masked summary. Output timing depends on hardware and filesystem cache. Leave both work directories inside the protected environment under its retention policy. Their graph objects and progress records contain restricted data.

## Measurement and reconciliation

The benchmark selected rows 16–18 from score selection chunk 305 (zero-based) in the frozen inventory, including both preceding months. It read all matching partitions and confirmed that the third scope reproduced the frozen stop **before** invoking the new policy. It used the original seed 77 and NetworkX 3.6. A separate source scan recounted each node’s outside neighbors, boundary edges and full non-loop strength. Each node occurred once in the final partition.

| Final scope | Result |
| --- | ---: |
| Selected seeds, including 4 with no incident observations | 250 |
| Unique nodes, including isolated seeds | 10,335 |
| Directed observations preserved in the evidence | 10,590 |
| Self-loops retained only in the evidence | 247 |
| Additional observations combined into undirected pairs | 0 |
| Weighted analytical edges | 10,343 |
| Observations crossing the one-hop boundary | 360 |
| Communities | 230 |
| Communities meeting existing stability checks | 68 |

The algorithm sums released lines for each unordered pair, then divides by the geometric mean of the two endpoints’ full non-loop strengths. Boundary observations contribute to those strengths without expanding the declared neighborhood. The existing stability checks compare nine parameter combinations, the two preceding monthly partitions and the impact of removing a hub.

| Attempt | Scopes reused | Supervised elapsed | Sampled peak RSS, bytes |
| --- | ---: | ---: | ---: |
| New work directory | 0 | 6.846 s | 477,560,832 |
| Restart in same directory | 3 | 2.548 s | 389,742,592 |
| Independent work directory | 0 | 7.036 s | 491,241,472 |

The oversized scope used a 1,749,362-byte Arrow file. This is the exact size of that staged file, excluding DuckDB scratch and retained evidence. The replay used one worker, two SQL threads, 512 MB of DuckDB memory, a 512 MB scratch allowance, an 8 GiB aggregate RSS limit and a 600-second deadline. These timings include verification and three monthly scopes, excluding the original upstream population processing.

All three runs returned the same digests.

- Original protocol `e9af82f52eef7ba7a3b6e2d4fce5a6a533734f943c4fa02dd5c6ad33834f65ae`
- Benchmark inputs and implementation `089ff95853a1a5e928bdb6d8c8d6ab1f2a9faf48807cc4e2545fb3705a812973`
- Ordered graph, membership and stability outputs `46dc794182503ace62e8e9247b2437500f2e3810a18e96e620f1e68129e67744`

## Operational behavior

The default investigation configuration keeps `version: 1`. Selecting `version: 2` in a **new** protocol enables scoped processing. It changes the protocol identity and leaves historical runs intact. The existing `max_graph_nodes` and `max_graph_edges` thresholds route larger requests through a bounded Arrow file in batches of 1,024 under the protected build root. DuckDB collapses non-loop pairs from that file. The exact final descriptor and Louvain partition still require memory. Requests above 25,000 nodes or 110,000 directed observations stay blocked. Single JSON artifacts are limited to 64 MiB.

One graph runs at a time. The operator settings limit SQL threads, engine memory, total temporary disk and duration. The Arrow writer reserves up to half the temporary allowance, capped at 64 MiB, and DuckDB uses the balance. The campaign supervisor enforces its original wall allocation and process memory budget across stages and retries. The operator must provision separate protected capacity for permanent evidence and checkpoints.

Inspect `graph-<schedule>.json` in the build root for unresolved family/month scopes. An abrupt worker stop may leave the conservative pending list. Repeating the same run validates completed unit receipts and all referenced artifacts before reuse. The key binds the exact inputs, settings, runtime, protocol and preceding membership artifacts. A missing or corrupt month blocks dependent history. Other families and independent date ranges can finish. Resolve the issue or restore the original verified objects before resuming. No complete communities manifest is published until all scheduled scopes reconcile.
