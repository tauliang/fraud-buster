# Iteration 7: Observed relationship communities

Added complete declared one-hop neighborhoods from immutable observed role edges. The retained descriptor includes directed source facts, self-loops, original cell counts, seeds, family/month scope, global neighbor counts and external boundary counts. The analytical undirected graph excludes self-loops and normalizes line weights by endpoint strengths. Sorted insertion and locked NetworkX 3.6 Louvain keep the analysis reproducible.

Sensitivity runs use seeds 77/78/79 and resolutions 0.5/1/2. Community persistence matches member sets across consecutive months, with Jaccard >=0.60 and three-month persistence required for stability. Hub removal is recorded separately and implies neither fraud nor innocence. Shared addresses supply no edges. Node/edge budgets return blocked with requested counts before materializing a graph.

Behavioral RED: empty graphs omitted observed edges and failed budget blocking. GREEN: four integration tests, 96.84% combined module coverage (communities 99%, stability 92%). Tests cover self-loop identity deduplication, full one-hop scope, external neighbor counts, three consecutive months, hub removal, budget blocking and set-based label invariance.

No real-population graph or corroborated cluster is claimed. A stable observed network still requires independent, applicable evidence and authenticated review.
