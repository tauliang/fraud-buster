"""Public CLI dispatch remains lazy and reports only safe intake metadata."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest


def test_import_screen_cli_dispatch(monkeypatch,tmp_path,capsys):
    import fraud_buster.cli as cli
    from fraud_buster.operations import screening_intake
    seen=[]
    monkeypatch.setattr(screening_intake,'main',lambda argv:seen.append(argv) or 2)
    monkeypatch.setattr(sys,'argv',['fraud-buster','import-screen','--config',str(tmp_path/'config'),'--receipt',str(tmp_path/'receipt')])
    assert cli.main()==2 and seen==[['--config',str(tmp_path/'config'),'--receipt',str(tmp_path/'receipt')]]


def test_review_demo_dispatch_is_lazy(monkeypatch,tmp_path):
    import fraud_buster.cli as cli
    seen=[]
    monkeypatch.setitem(sys.modules,'fraud_buster.operations.review_demo',SimpleNamespace(main=lambda argv:seen.append(argv) or 0))
    monkeypatch.setattr(sys,'argv',['fraud-buster','review-demo','--config',str(tmp_path/'config')])
    assert cli.main()==0 and seen==[['--config',str(tmp_path/'config')]]


def test_safe_command_output_and_errors(monkeypatch,tmp_path,capsys):
    from fraud_buster.operations import screening_intake as module
    monkeypatch.setattr(module,'run_screening_intake',lambda *a:dict(state='complete',expected_count=24,attempted_count=24,counts=dict(accepted=24,duplicate=0,failed=0),selection_id='a'*64,private='secret'))
    assert module.main(['--config',str(tmp_path/'config'),'--receipt',str(tmp_path/'receipt')])==0
    assert 'secret' not in capsys.readouterr().out
    def fail(*args):raise OSError('postgresql://private-secret')
    monkeypatch.setattr(module,'run_screening_intake',fail)
    assert module.main(['--config',str(tmp_path/'config'),'--receipt',str(tmp_path/'receipt')])==2
    output=capsys.readouterr().out;assert 'private-secret' not in output and json.loads(output)['error_code']=='invalid_input'


def test_unavailable_git_identity_remains_explicit(monkeypatch):
    from fraud_buster.operations import screening_intake as module
    def unavailable(*a,**kw):raise OSError('unavailable')
    monkeypatch.setattr(module.subprocess,'run',unavailable)
    assert module._implementation_commit() is None


@pytest.mark.parametrize('state,expected', [('complete',0),('failed',2)])
def test_legacy_build_cli_preserves_result(monkeypatch,tmp_path,capsys,state,expected):
    import fraud_buster.cli as cli
    path=tmp_path/'input';path.write_text(json.dumps(dict(inputs={},context={})))
    monkeypatch.setattr(cli,'build_assets',lambda *a:dict(state=state))
    monkeypatch.setattr(sys,'argv',['fraud-buster','build','--input-manifest',str(path)])
    assert cli.main()==expected and json.loads(capsys.readouterr().out)['state']==state


def test_legacy_cli_bad_envelope_and_investigation(monkeypatch,tmp_path,capsys):
    import fraud_buster.cli as cli
    import fraud_buster.investigations.campaign as campaign
    path=tmp_path/'input';path.write_text('{}')
    monkeypatch.setattr(sys,'argv',['fraud-buster','build','--input-manifest',str(path)])
    assert cli.main()==2
    monkeypatch.setattr(sys,'argv',['fraud-buster','investigate','--config',str(path)])
    assert cli.main()==2
    path.write_text(json.dumps(dict(config={},settings={})))
    monkeypatch.setattr(campaign,'run_investigation',lambda *a:dict(state='complete'))
    assert cli.main()==0
    assert 'invalid_input' in capsys.readouterr().out


def test_worktree_provenance_includes_untracked_changes(monkeypatch):
    from fraud_buster.operations import screening_intake as module
    seen=[]
    def status(argv,**kwargs):
        seen.append(argv)
        return SimpleNamespace(stdout='?? untracked-intake.py\n')
    monkeypatch.setattr(module.subprocess,'run',status)
    assert module._worktree_dirty() is True
    assert '--untracked-files=normal' in seen[0]
    monkeypatch.setattr(module.subprocess,'run',lambda *a,**kw:SimpleNamespace(stdout=''))
    assert module._worktree_dirty() is False
    def unavailable(*a,**kw):raise OSError('git unavailable')
    monkeypatch.setattr(module.subprocess,'run',unavailable)
    assert module._worktree_dirty() is None
