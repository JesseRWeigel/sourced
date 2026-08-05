"""Command line. Exit code 1 when a document fails, so it works as a build gate.

    python3 -m sourced draft.md --manifest sources.json
    python3 -m sourced 'docs/**/*.md' --manifest sources.json --out coverage.html
    python3 -m sourced draft.md --json
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys

from .report import lint, load_manifest, render


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="sourced",
                                description="Fail a draft when a factual claim has no source.")
    p.add_argument("paths", nargs="+", help="markdown files or globs")
    p.add_argument("--manifest", default="sources.json", help="the source manifest")
    p.add_argument("--out", default=None, help="write the coverage report here as HTML")
    p.add_argument("--json", dest="as_json", action="store_true", help="print JSON")
    p.add_argument("--min-coverage", type=float, default=None, help="override the manifest")
    p.add_argument("--min-density", type=float, default=None, help="override the manifest")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    manifest = load_manifest(args.manifest)
    if args.min_coverage is not None:
        manifest["min_coverage"] = args.min_coverage
    if args.min_density is not None:
        manifest["min_density"] = args.min_density

    files: list[str] = []
    for pattern in args.paths:
        hits = sorted(glob.glob(pattern, recursive=True)) if any(
            ch in pattern for ch in "*?[") else [pattern]
        files.extend(h for h in hits if os.path.isfile(h))
    if not files:
        print(f"no files matched {args.paths}", file=sys.stderr)
        return 2

    verdicts = []
    for path in files:
        with open(path, encoding="utf-8") as fh:
            verdicts.append(lint(path, fh.read(), manifest))

    if args.out:
        os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(render(verdicts))
        print(f"wrote {args.out}", file=sys.stderr)

    if args.as_json:
        print(json.dumps([v.to_json() for v in verdicts], indent=2, sort_keys=True))
    else:
        for v in verdicts:
            mark = "pass" if v.passed else "FAIL"
            print(f"{mark}  {v.path}  coverage {v.coverage:.0%}  "
                  f"claims {len(v.claims)}  density {v.density:.2f}/100w  words {v.words:,}")
            for f in v.failures:
                print(f"        {f}")
            for c in v.claims:
                if not c.sourced:
                    print(f"        unsourced [{c.why}] {c.text[:96]}")
    return 0 if all(v.passed for v in verdicts) else 1
