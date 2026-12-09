"""Install and optionally execute the retained real-data node studies."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from quantlab.bundled_studies import BUILDERS, execute, install, read_bundle
from quantlab.service import Service


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, required=True)
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument("--study", choices=BUILDERS)
    selection.add_argument("--workflow", type=Path, help="One of the supplied complete .study.json workflow files")
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    if args.output and args.output.exists():
        raise FileExistsError("Choose a new report filename; existing evidence is preserved")
    identifier = read_bundle(args.workflow)["id"] if args.workflow else args.study
    service = Service(args.home)
    if args.run and not service.research_runtime().get("ready"):
        raise RuntimeError("Build the optional research runtime in this --home before running the Python output node")
    result = install(service, identifier)
    if args.run:
        result = execute(service, result)
    text = json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8") as stream:
            stream.write(text)
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
