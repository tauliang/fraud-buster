#!/usr/bin/env python3
"""Reverify publisher-pinned files; write a private report, never source rows."""
import argparse
import json
import os
from pathlib import Path
from fiscal_sentry.contracts.identity import canonical_json
from fiscal_sentry.operations.qualification import BASELINES,qualify_pilot


def resolve_raw_root(argument,environ):
    value=argument if argument is not None else environ.get('HHS_DATA_ROOT')
    if not value:raise ValueError('Supply --raw-root or HHS_DATA_ROOT; no repository-local default exists')
    root=Path(value)
    if not root.is_absolute() or root.is_symlink() or not root.is_dir() or root.resolve()!=root:
        raise ValueError('Raw root must be an existing absolute canonical nonsymlink directory')
    return root


def pinned_sources(catalog,raw_root,adapter_root):
    sources=[]
    for data in catalog['datasets']:
        key=data['key'];adapter=json.loads((adapter_root/(key+'.v1.json')).read_text())
        fields=adapter['required_columns']
        npi=[col for col,spec in fields.items() if spec['logical'] in {'npi','billing_npi','servicing_npi','prescribing_npi'}]
        grain=({'hcpcs':['BILLING_PROVIDER_NPI_NUM','SERVICING_PROVIDER_NPI_NUM','HCPCS_CODE','CLAIM_FROM_MONTH'],
                'ndc':['BILLING_PROVIDER_NPI_NUM','PRESCRIBING_PROVIDER_NPI_NUM','NATIONAL_DRUG_CODE','CLAIM_FROM_MONTH']}).get(key,list(fields))
        row={'key':key,'path':str(raw_root/data['name']),'sha256':data['checksum'].removeprefix('sha256:'),
             'bytes':data['size'],'rows':BASELINES[key][0],'release':data['release'],'npi_columns':npi,'grain_columns':grain}
        if key in ('hcpcs','ndc'):row.update(month_column='CLAIM_FROM_MONTH',amount_column='TOTAL_PAID')
        sources.append(row)
    return sources


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--raw-root',type=Path,help='Absolute raw directory; defaults to explicit HHS_DATA_ROOT environment variable')
    parser.add_argument('--manifest',type=Path,default=Path('docs/evidence/hhs-source-manifest.json'))
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--memory-mb',type=int,default=512)
    parser.add_argument('--spill-mb',type=int,default=10240)
    parser.add_argument('--timeout-seconds',type=int,default=900)
    args=parser.parse_args();catalog=json.loads(args.manifest.read_text())
    try:args.raw_root=resolve_raw_root(args.raw_root,os.environ)
    except ValueError as exc:parser.error(str(exc))
    sources=pinned_sources(catalog,args.raw_root,Path("config/adapters"))
    report=qualify_pilot({'contract_version':1,'sources':sources},
        {'memory_mb':args.memory_mb,'spill_mb':args.spill_mb,'threads':4,'timeout_seconds':args.timeout_seconds,'require_full_sources':True})
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_bytes(canonical_json(report))
    print(json.dumps({'state':report['state'],'quality_state':report['quality']['state'],'qualification_id':report['qualification_id'],'blockers':report['blockers']}))
    return 0 if report['quality']['state']=='verified' else 2

if __name__=='__main__':raise SystemExit(main())
