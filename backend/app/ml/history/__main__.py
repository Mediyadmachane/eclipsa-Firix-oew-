import argparse
import json
from pathlib import Path

from app.core.config import settings

from .acquire import ASSETS, MANIFEST, acquire, pending_reason
from .dataset import build, collect_case


def main():
    parser = argparse.ArgumentParser(description="Separate historical pilot workspace")
    parser.add_argument(
        "--root", type=Path, default=settings().report_dir / "historical/pilot-v1"
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("manifest")
    fetch = sub.add_parser("fetch")
    fetch.add_argument("assets", nargs="*")
    add = sub.add_parser("register")
    add.add_argument("asset", choices=ASSETS)
    add.add_argument("original", type=Path)
    add.add_argument("delivery", type=Path)
    case = sub.add_parser("collect-case")
    case.add_argument("metadata", type=Path)
    case.add_argument("original", type=Path)
    export = sub.add_parser("export")
    export.add_argument("--decisions", type=Path)
    args = parser.parse_args()
    if args.command == "manifest":
        print(json.dumps(MANIFEST, indent=2))
    elif args.command == "fetch":
        failed = False
        pending = False
        for key in args.assets or ASSETS:
            if key not in ASSETS:
                parser.error("Unknown manifest asset")
            try:
                received = acquire(args.root, ASSETS[key])
                print(
                    key,
                    "cached and checksum-verified"
                    if received
                    else pending_reason(ASSETS[key]),
                )
                pending |= received is None
            except (OSError, ValueError) as exc:
                print(key, str(exc))
                failed = True
        return 1 if failed else 2 if pending else 0
    elif args.command == "register":
        metadata = json.loads(args.delivery.read_bytes())
        if (
            ASSETS[args.asset]["source"] == "effis"
            and not {"id", "start", "end"} <= metadata.get("fields", {}).keys()
        ):
            parser.error(
                "EFFIS delivery must map id, start and end to actual provider fields"
            )
        acquire(args.root, ASSETS[args.asset], local=args.original, delivery=metadata)
    elif args.command == "collect-case":
        print(collect_case(args.root, args.metadata, args.original))
    else:
        output = build(args.root, args.decisions)
        print(output)
        print((output / "coverage.json").read_text())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
