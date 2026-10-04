"""Build a pinned local foundation/count chain from a JSON envelope."""
import argparse
import json
from pathlib import Path

from fraud_scout.contracts.errors import FraudScoutError
from fraud_scout.contracts.identity import canonical_json
from fraud_scout.pipelines.assets import build_assets


def main():
    parser=argparse.ArgumentParser(prog='fraud-scout')
    commands=parser.add_subparsers(dest='command',required=True)
    build=commands.add_parser('build')
    build.add_argument('--input-manifest',type=Path,required=True)
    args=parser.parse_args()
    try:
        envelope=json.loads(args.input_manifest.read_text())
        if not isinstance(envelope,dict) or set(envelope)!={'inputs','context'}:
            raise ValueError('Manifest requires exactly inputs and context')
        result=build_assets(envelope['inputs'],envelope['context'])
    except (OSError,ValueError,FraudScoutError) as exc:
        result={'state':'failed','features_built':False,'error_code':getattr(exc,'code','invalid_input')}
    print(canonical_json(result).decode())
    return 0 if result['state']=='complete' else 2


if __name__=='__main__':
    raise SystemExit(main())
