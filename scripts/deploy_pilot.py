#!/usr/bin/env python3
"""Validate physical host roots before letting Compose create writable mounts."""
import argparse
import json
import os
import subprocess
from fraud_buster.operations.host_paths import validate_host_roots,_FIELDS


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('command',choices=['config','build','up','down','logs'])
    parser.add_argument('arguments',nargs=argparse.REMAINDER)
    args=parser.parse_args()
    try:roots=validate_host_roots(os.environ)
    except (ValueError,OSError):parser.error('Host roots must exist and be disjoint, including symlink aliases')
    env=os.environ.copy()
    env.update({_FIELDS[key]:value for key,value in roots.items()})
    env['FRAUD_BUSTER_HOST_ROOTS_JSON']=json.dumps(roots,sort_keys=True)
    return subprocess.call(['docker','compose','-f','deploy/compose.yaml',args.command,*args.arguments],env=env)

if __name__=='__main__':raise SystemExit(main())
