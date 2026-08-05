"""Recheck the linter's verdicts against the documents, importing nothing from the package.

Independent means a different route to the same answer. The package finds anchors with one set of
regular expressions and splits sentences with another; this counts them a different way and
verifies the properties a coverage report has to satisfy no matter how it was computed:

  ARITHMETIC        coverage equals sourced over claims, density equals claims per hundred words
  BOUNDS            coverage is in [0,1], density is not negative, sourced never exceeds claims
  GATE              passed is exactly (coverage >= min) and (density >= min) and no unresolved
  REASONS           every failure and every unresolved anchor carries a non-empty explanation
  GROUNDING         every unsourced claim's text really occurs in the document
  NO INVENTION      every unresolved anchor key really occurs in the document
  DANGLING          a footnote referenced without a definition is found here too, by a separate
                    pair of regular expressions

    python3 scripts/check_independent.py <report.json> <file>...
"""
from __future__ import annotations

import json
import re
import sys

problems: list[str] = []
checks = 0


def ok(cond: bool, msg: str) -> None:
    global checks
    checks += 1
    if not cond:
        problems.append(msg)


# A second, deliberately different transcription.
FN_REF = re.compile(r"\[\^([^\]\s]+)\]")
FN_DEF = re.compile(r"^\[\^([^\]\s]+)\]:", re.M)
WORD = re.compile(r"[A-Za-z0-9'-]+")


def main(report_path: str, files: list[str]) -> int:
    with open(report_path, encoding="utf-8") as fh:
        report = json.load(fh)
    texts = {}
    for f in files:
        with open(f, encoding="utf-8") as fh:
            texts[f] = fh.read()

    ok(len(report) == len(files),
       f"the report has {len(report)} documents but {len(files)} were linted")
    ok(bool(report), "the report is empty, so nothing was checked")

    saw_pass = saw_fail = False
    for doc in report:
        path = doc["path"]
        text = texts.get(path)
        ok(text is not None, f"{path} is in the report but was not supplied")
        if text is None:
            continue

        c, s = doc["claims"], doc["sourced"]
        ok(0 <= s <= c, f"{path}: {s} sourced of {c} claims")
        # The report rounds to 4 decimal places, so the comparison allows half a unit in the last
        # reported place as well as a relative term. That quantization is a known property of the
        # format rather than slack invented to make a check pass, and the relative term is what
        # keeps the test meaningful as the numbers grow.
        def close(got, want):
            return abs(got - want) <= max(abs(want) * 1e-6, 5e-5)

        want_cov = (s / c) if c else 1.0
        ok(close(doc["coverage"], want_cov),
           f"{path}: coverage {doc['coverage']} but {s}/{c} is {want_cov}")
        ok(0.0 <= doc["coverage"] <= 1.0, f"{path}: coverage out of range")

        words = len(WORD.findall(re.sub(r"^```.*?^```", "", text, flags=re.M | re.S)))
        ok(abs(doc["words"] - words) <= max(words * 0.05, 3),
           f"{path}: reported {doc['words']} words, counted {words}")
        want_den = (100.0 * c / doc["words"]) if doc["words"] else 0.0
        ok(close(doc["density"], want_den),
           f"{path}: density {doc['density']} but {c} claims in {doc['words']} words is {want_den}")

        # The gate must be exactly the stated conditions.
        want_pass = (doc["coverage"] >= doc["min_coverage"]
                     and doc["density"] >= doc["min_density"]
                     and not doc["unresolved_anchors"])
        ok(doc["passed"] == want_pass,
           f"{path}: passed={doc['passed']} but the stated conditions give {want_pass}")
        ok(bool(doc["failures"]) != doc["passed"],
           f"{path}: passed={doc['passed']} with {len(doc['failures'])} failures listed")
        saw_pass = saw_pass or doc["passed"]
        saw_fail = saw_fail or not doc["passed"]

        for f in doc["failures"]:
            ok(len(f.strip()) > 20, f"{path}: a failure message says only {f!r}")
        for a in doc["unresolved_anchors"]:
            ok(bool(a["why"].strip()), f"{path}: an unresolved anchor gives no reason")
            ok(a["key"] in text, f"{path}: unresolved anchor key {a['key']!r} is not in the file")

        # Every reported claim must really be in the document.
        for cl in doc["unsourced_claims"]:
            probe = " ".join(cl["text"].split())[:60]
            flat = " ".join(text.split())
            ok(probe in flat, f"{path}: reported claim not found in the file: {probe!r}")
            ok(bool(cl["signals"]), f"{path}: a claim was reported with no signal")

        # A claim can only be sourced by an anchor that RESOLVED. With no resolved anchor in the
        # document, nothing can be sourced. This is what catches a linter that counts brackets
        # rather than citations, which is the failure the tool exists to prevent and which the
        # arithmetic checks above cannot see: counting unresolved anchors raises both `sourced`
        # and `coverage` together, so they stay consistent with each other while both are wrong.
        ok(doc["anchors_resolved"] > 0 or doc["sourced"] == 0,
           f"{path}: {doc['sourced']} claims are reported sourced but no anchor in the document "
           f"resolves to anything")
        ok(doc["anchors_resolved"] + len(doc["unresolved_anchors"]) == doc["anchors_total"],
           f"{path}: {doc['anchors_total']} anchors, {doc['anchors_resolved']} resolved, "
           f"{len(doc['unresolved_anchors'])} listed unresolved, which do not add up")

        # Dangling footnotes, found independently.
        refs = set(FN_REF.findall(text)) - set(FN_DEF.findall(text))
        reported = {a["key"] for a in doc["unresolved_anchors"] if a["kind"] == "footnote"}
        ok(refs <= reported,
           f"{path}: footnotes {sorted(refs - reported)} are referenced without a definition "
           f"and were not reported")

    ok(saw_pass, "no document passed, so a passing verdict was never exercised")
    ok(saw_fail, "no document failed, so a failing verdict was never exercised")

    print(f"  {checks} independent checks over {len(report)} documents")
    for p in problems:
        print(f"  FAIL {p}")
    return 1 if problems else 0


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print(__doc__, file=sys.stderr)
        sys.exit(2)
    sys.exit(main(sys.argv[1], sys.argv[2:]))
