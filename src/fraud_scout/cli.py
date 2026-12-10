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
    investigate=commands.add_parser('investigate')
    investigate.add_argument('--config',type=Path,required=True)
    investigate.add_argument('--resume')
    args=parser.parse_args()
    try:
        if args.command=='investigate':
            from fraud_scout.investigations.campaign import run_investigation
            envelope=json.loads(args.config.read_text())
            if not isinstance(envelope,dict) or set(envelope) not in ({'config','settings'},{'config','settings','reviews'}):raise ValueError('Expected config and settings')
            result=run_investigation(envelope['config'],envelope['settings'],args.resume,envelope.get('reviews'))
            print(canonical_json(result).decode())
            return 0 if result['state']=='complete' else 2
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
