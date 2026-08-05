"""Measure claim density across a corpus of real drafts, to set the floor from evidence.

    python3 scripts/calibrate.py <dir-of-markdown> [more dirs]

Prints the distribution and what each candidate floor would reject. The floor in claims.py exists
to notice a broken extractor, so it belongs below the observed tail and above the level a real
degradation would reach. Picking it by feel produces either a tripwire that never fires or one
that fires on every honest draft, and both get switched off.
"""
from __future__ import annotations

import glob
import os
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sourced import claims as cm  # noqa: E402

MIN_WORDS = 200


def main(dirs: list[str]) -> int:
    rows = []
    for d in dirs:
        for p in sorted(glob.glob(os.path.join(d, "**", "*.md"), recursive=True)):
            try:
                t = open(p, encoding="utf-8", errors="ignore").read()
            except OSError:
                continue
            w = cm.word_count(t)
            if w < MIN_WORDS:
                continue
            rows.append((w, len(cm.extract(t))))
    if not rows:
        print(f"no markdown of at least {MIN_WORDS} words found under {dirs}", file=sys.stderr)
        return 2
    d = sorted(100.0 * c / w for w, c in rows)
    def pct(p):
        return d[min(len(d) - 1, int(p * len(d)))]
    print(f"{len(rows)} drafts, {sum(w for w, _ in rows):,} words")
    print(f"claims per 100 words: min {d[0]:.2f}  p05 {pct(.05):.2f}  p25 {pct(.25):.2f}  "
          f"median {statistics.median(d):.2f}  p75 {pct(.75):.2f}  max {d[-1]:.2f}")
    for floor in (0.5, 0.8, 1.0, 1.2):
        n = sum(1 for x in d if x < floor)
        print(f"  a floor of {floor:.2f} would reject {n} of {len(d)} ({n / len(d):.1%})")
    return 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__, file=sys.stderr)
        sys.exit(2)
    sys.exit(main(sys.argv[1:]))
