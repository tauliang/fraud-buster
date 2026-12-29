from deep_fixtures.client import auth, post
from deep_fixtures.sampled import sampled, LINE
from deep_fixtures.votes import opinion, start


def test_protected_line_work_never_discloses_a_sealed_opinion(dive):
    def tasks(user):
        response = dive['client'].get('/v1/tasks',headers=auth(dive,user))
        assert response.status_code==200 and 'Checked against payer' not in response.text
        return response.json()['items']
    sampled(dive)
    row = start(dive)
    [work]=tasks('r2')
    assert work['kind']=='line_opinion' and work['question']==LINE
    assert not tasks('r1') and not tasks('alias')
    post(dive,'review_vote',opinion(row),headers=auth(dive,'r2'))
    assert not tasks('r2')
    assert len(tasks('r3'))==1
    post(dive,'review_vote',opinion(row,amount_check='disputed'),headers=auth(dive,'r3'))
    assert [i['kind'] for i in tasks('r1')]==['line_adjudication']
    post(dive,'review_adjudicate',opinion(row,resolved=True),headers=auth(dive,'r1'))
    assert not tasks('r1')
