import json
from fiscal_sentry.jobs.query_worker import limits, _execute
from fiscal_sentry.operations.demo_seed import _context


def test_query_engine_applies_lower_resource_limits(tmp_path):
    settings={'analytics_threads':1,'analytics_memory_limit_bytes':64*1024**2,
              'spill_limit_bytes':8*1024**2}
    budget=limits(settings)
    path,rows,_,truncated=_execute("SELECT current_setting('threads') AS threads, current_setting('memory_limit') AS memory, current_setting('max_temp_directory_size') AS spill",[],budget,tmp_path)
    result=json.loads(path.read_text())
    assert result=={'threads':1,'memory':'64.0 MiB','spill':'8.0 MiB'}
    assert rows==1 and not truncated
    assert budget['row_limit']==10000 and budget['timeout_seconds']==60


def test_seed_context_applies_lower_resource_limits(tmp_path):
    settings={'build_root':tmp_path,'artifact_root':tmp_path,
              'analytics_threads':1,'analytics_memory_limit_bytes':64*1024**2,
              'spill_limit_bytes':8*1024**2}
    context=_context({'revision_ids':['a'*64]},settings)
    assert context['resource_limits']=={'threads':1,'memory_mb':67,'spill_mb':8,'timeout_seconds':120}
