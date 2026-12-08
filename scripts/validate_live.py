"""Explicit live requests, separate from offline regression tests."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from quantlab.live_validation import validate_sources

p=argparse.ArgumentParser()
p.add_argument("--sources",help="Comma-separated source IDs; default entire original catalog")
p.add_argument("--workers",type=int,default=4)
args=p.parse_args()
receipt=validate_sources(source_ids=args.sources.split(",") if args.sources else None,workers=args.workers,on_progress=lambda item:print(json.dumps(item),flush=True))
print(json.dumps({"validation_id":receipt["id"],"summary":receipt["summary"]},indent=2),flush=True)
