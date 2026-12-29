import numpy as np
from fraud_buster.investigations.similarity import similarity_rows


def cohort():
    rows=[dict(observation_id=str(i),billing_npi=str(i//2)) for i in range(32)]
    values=np.concatenate([np.zeros((15,2)),np.ones((15,2))*10,[[100,200],[-100,-200]]])
    return rows,values


def test_similarity_is_not_relationship_or_fraud():
    rows,values=cohort();result=similarity_rows(rows,values,{'family':'A','month':'2022-01'},{'max_similarity_rows':20000,'seed':77})
    assert len(result)==32
    assert any(r['noise'] for r in result)
    assert all(r['interpretation']=='descriptive_similarity_only' for r in result)
    assert all('fraud_probability' not in r and 'edges' not in r for r in result)


def test_oversized_similarity_cohort_is_blocked():
    import pytest
    rows,values=cohort()
    with pytest.raises(ValueError,match='blocked_similarity_budget'):similarity_rows(rows,values,{}, {'max_similarity_rows':20})


def test_same_inputs_have_stable_hashed_group_membership():
    rows,values=cohort();cfg={'max_similarity_rows':20000,'seed':77}
    a=similarity_rows(rows,values,{'month':'2022-01'},cfg)
    b=similarity_rows(list(reversed(rows)),values[::-1],{'month':'2022-01'},cfg)
    assert sorted(a,key=lambda r:r['observation_id'])==sorted(b,key=lambda r:r['observation_id'])
    assert any(r['duplicate_identity'] for r in a)
