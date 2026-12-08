"""Build the optional research image with the existing Docker engine."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from quantlab.research_runtime import build_image

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--home', type=Path)
    arguments = parser.parse_args()
    try:
        result = build_image(runtime_home=arguments.home, progress=lambda line: print(line, file=sys.stderr, flush=True))
    except (ValueError, RuntimeError) as error:
        print(json.dumps({'status': 'failed', 'message': str(error)}))
        raise SystemExit(1)
    print(json.dumps(result, sort_keys=True))
