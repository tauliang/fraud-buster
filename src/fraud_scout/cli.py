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
    intake=commands.add_parser('import-screen')
    intake.add_argument('--config',type=Path,required=True)
    intake.add_argument('--receipt',type=Path,required=True)
    demo=commands.add_parser('review-demo')
    demo.add_argument('--config',type=Path,required=True)
    args=parser.parse_args()
    if args.command=='import-screen':
        from fraud_scout.operations.screening_intake import main as import_screen
        return import_screen(['--config',str(args.config),'--receipt',str(args.receipt)])
    if args.command=='review-demo':
        from fraud_scout.operations.review_demo import main as review_demo
        return review_demo(['--config',str(args.config)])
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
