"""Paired shadow replay with the same train-only reference as campaign scoring."""
import numpy as np

from fraud_buster.contracts.identity import canonical_id
from fraud_buster.investigations.model_runner import fitted_model, matrix


def compare_ranks(training, heldout, *, seed):
    ids = [r['observation_id'] for batch in (training, heldout) for r in batch]
    if len(set(ids)) != len(ids) or (training and heldout and
            max(r['service_month'] for r in training) >= min(r['service_month'] for r in heldout)):
        raise ValueError('Replay needs distinct observations and a later comparison period')
    meta = dict(version=2, seed=seed, training=len(training), evaluated=len(heldout),
                observation_hash=canonical_id('paired_ranks', dict(ids=ids)),
                interpretation='shadow_comparison_only')
    if len(training) < 256 or not heldout:
        return dict(**meta, changed=None, missing_scores=len(heldout), mean_absolute_change=None)

    def score(train, test):
        imputer, scaler, model = fitted_model(train, dict(feature_limit=24, seed=seed))

        def anomaly(rows):
            return -model.score_samples(scaler.transform(imputer.transform(matrix(rows))))

        reference = np.sort(anomaly(train))
        return np.searchsorted(reference, anomaly(test), side='right') / len(reference)

    def replacement(rows):
        return [r | {'counterparty_concentration': r['known_provider_concentration']} for r in rows]

    old = score(training, heldout)
    new = score(replacement(training), replacement(heldout))
    delta = np.abs(new - old)
    return dict(**meta, changed=int(np.count_nonzero(delta)), missing_scores=0,
                mean_absolute_change=float(delta.mean()))


def paired_cohort(db, code, cfg, test_end):
    """Read one exact-code cohort from the verified feature and edge partitions.

    Sampling follows the frozen provider/year protocol. The observed link table
    contains only qualified servicing IDs. A missing match must remain null.
    """
    from fraud_buster.investigations.sampling import training_query

    params = dict(seed=int(cfg['seed']), training_end=cfg['training_end'],
                  max_training_rows=int(cfg['max_training_rows']))
    sampling = training_query('code:' + code, params)
    later = """SELECT * FROM feature_source WHERE hcpcs=? AND eligibility='evaluable'
               AND service_month>? AND service_month<=?"""

    def read(query, args):
        return db.execute(f"""
            WITH sample AS ({query}), totals AS (
                SELECT source_npi AS billing_npi, service_month, hcpcs,
                       max(released_lines)::DOUBLE / sum(released_lines) AS known_provider_concentration
                FROM observed_links WHERE hcpcs=? GROUP BY ALL
            ) SELECT sample.*,totals.known_provider_concentration FROM sample
              LEFT JOIN totals USING(billing_npi, service_month, hcpcs)
              ORDER BY observation_id
        """, [*args, code]).to_arrow_table().to_pylist()

    return read(sampling, []), read(later, [code, params['training_end'],test_end])
