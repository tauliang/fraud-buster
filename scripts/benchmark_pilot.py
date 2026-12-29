#!/usr/bin/env python3
"""Run an operator build and authenticated GETs with five concurrent users."""
import argparse
import json
import os
from pathlib import Path
import signal
import subprocess
import tempfile
from time import monotonic
from urllib.parse import urlsplit
from urllib.request import Request,urlopen

import psutil
from fraud_buster.contracts.identity import canonical_id,canonical_json
from fraud_buster.operations.benchmark import benchmark_pilot


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--config',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();config=json.loads(args.config.read_text())
    command=config['pipeline_command'];endpoints=config['lookup_urls']
    if not isinstance(command,list) or not command or any(not isinstance(v,str) or not v for v in command):parser.error('pipeline_command must be an executable argument list')
    if not endpoints or any(urlsplit(u).scheme!='https' or urlsplit(u).username or urlsplit(u).password or '/v1/' not in urlsplit(u).path for u in endpoints):parser.error('Authenticated HTTPS /v1/ lookup URLs required')
    token=Path(config['bearer_token_file']).read_text().strip()
    if not token or any(c.isspace() for c in token):parser.error('Invalid bearer token file')
    budgets=config['qualification_settings'];sources=config['sources']
    basis='pending_publication'
    def lookup():
        for url in endpoints:
            with urlopen(Request(url,headers={'Authorization':'Bearer '+token}),timeout=min(10,budgets['timeout_seconds'])) as response:
                payload=response.read(1024**2+1)
                if response.status!=200 or len(payload)>1024**2 or json.loads(payload).get('contract_version')!=1:raise ValueError('Lookup failed validation')
    def build(started,cancel):
        with tempfile.TemporaryDirectory(prefix='fraud_buster-benchmark-') as scratch:
            root=Path(scratch);completion=root/'completion.json';env=os.environ.copy()
            env['FRAUD_BUSTER_BENCHMARK_COMPLETION']=str(completion)
            start=monotonic();peak_rss=0;peak_spill=0
            with (root/'private-build.log').open('wb') as log:
                process=subprocess.Popen(command,env=env,stdout=log,stderr=log,start_new_session=True)
                started.set()
                try:
                    while process.poll() is None:
                        if cancel.wait(.05) or monotonic()-start>budgets['timeout_seconds']:raise TimeoutError
                        parent=psutil.Process(process.pid)
                        try:rss=sum(p.memory_info().rss for p in [parent]+parent.children(recursive=True))
                        except psutil.NoSuchProcess:continue
                        peak_rss=max(peak_rss,rss)
                        spill_root=Path(config['spill_root'])
                        spill=sum(p.stat().st_size for p in spill_root.rglob('*') if p.is_file())
                        peak_spill=max(peak_spill,spill)
                        if rss>budgets['memory_mb']*1024**2 or spill>budgets['spill_mb']*1024**2:raise MemoryError('Build resource ceiling exceeded')
                    if process.returncode!=0:raise ValueError('Build failed')
                finally:
                    if process.poll() is None:
                        os.killpg(process.pid,signal.SIGTERM)
                        try:process.wait(timeout=5)
                        except subprocess.TimeoutExpired:os.killpg(process.pid,signal.SIGKILL);process.wait(timeout=5)
            if completion.stat().st_size>100*1024**2:raise ValueError('Completion exceeds the report budget')
            result=json.loads(completion.read_text())
            result['pipeline_seconds']=monotonic()-start
            result['resource_measurements']={'peak_process_tree_rss_bytes':peak_rss,'peak_spill_bytes':peak_spill}
            return result
    report=benchmark_pilot(build,lookup,{'users':5,'reads_per_user':config.get('reads_per_user',10),
        'timeout_seconds':budgets['timeout_seconds'],'basis_id':basis,'qualification_sources':sources,'qualification_settings':budgets,'expected_source_hashes':[s['sha256'] for s in sources]})
    args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_bytes(canonical_json(report))
    print(json.dumps({k:report[k] for k in ('state','error_code','p95_seconds','pipeline_seconds','all_reads_overlap_build')}))
    return 0 if report['state']=='measured' else 2

if __name__=='__main__':raise SystemExit(main())
