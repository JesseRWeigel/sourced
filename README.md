# sourced

A build gate for drafts. It walks a markdown file, finds the sentences that assert something about
the world, and fails the build when one of them has no citation that resolves to anything.

**[See a coverage report](https://jesserweigel.github.io/sourced/)**

```bash
python3 -m sourced draft.md --manifest sources.json          # exits 1 if a claim is unsourced
python3 -m sourced 'docs/**/*.md' --out coverage.html        # a report across a whole site
python3 -m sourced draft.md --json                           # for CI
```

No dependencies, no model required. Python 3.10.

---

## The coverage number lies unless you publish the claim count with it

"96 percent of claims in this article are sourced" is the stat this tool exists to produce, and on
its own it is close to meaningless. An extractor that finds four claims in a two thousand word
essay reports 100 percent coverage. Worse, an extractor that quietly breaks reports a *higher*
number than it did last week, and the build goes green. Nobody investigates a green build.

So the gate has two conditions, and the second is the one that matters:

- **Coverage.** The fraction of claims with a resolvable source must meet the threshold.
- **Density.** Claims found per hundred words must meet a floor.

`corpus/sparse.md` is in the repository to demonstrate the case. It reports **100 percent coverage
and zero claims**, and it fails:

```
FAIL  corpus/sparse.md  coverage 100%  claims 0  density 0.00/100w  words 181
        claim density is 0.00 per hundred words, below the floor of 0.80. Either this draft
        asserts almost nothing, or the extractor has stopped finding claims. The second is more
        likely and would make coverage meaningless, so this fails rather than passing quietly.
```

The floor is measured rather than picked. Across 87 real technical drafts totalling 134,744 words,
claim density runs min 0.52, p05 1.10, median 1.55, max 2.38. A floor of 1.00 would reject 2 of
the 87 and 0.50 would reject none, so 0.80 sits below the honest tail while still tripping on
anything that halves the median. `scripts/calibrate.py` regenerates those numbers on your own
corpus.

## What counts as a claim

A deterministic pass, no model in the loop, so the result is reproducible and CI does not need a
GPU. A sentence is a claim when it carries a factual signature: a percentage, a sum of money, a
quantity with a unit, a year, an attribution verb, a comparative, or a superlative. A bare number
on its own is not enough, because step numbers and version numbers are not claims.

Measured against 30 hand-labelled sentences written before the rule was tuned:

| | |
|---|--:|
| precision | 88% |
| recall | 100% |
| F1 | 0.93 |

Both remaining false positives are single-soft-signal sentences: "the intent is to describe an
approach rather than to report findings" trips the attribution verb, and "the opposite ordering
reads as slower and is usually better" trips the comparative. A regular expression cannot separate
those from "China installed more capacity than the rest of the world combined", which carries
exactly the same signature and is a real claim. That ambiguous class is what the optional model
pass is for, and it is stated here rather than hidden.

A stricter rule was measured and rejected. Requiring a hard signal, or two soft ones, or a soft one
with a number, gave 100 percent precision and 57 percent recall, F1 0.73. It missed "census data
shows the population declined" and five others like it. The balanced rule is the better tool.

## Two bugs worth knowing about, both found by the corpus

**A heading has no full stop.** Sentence splitting alone ran `# Solar capacity in 2024` straight
into the paragraph beneath it, the combined text began with a `#`, the structural filter correctly
observed that a heading asserts nothing, and the real claim in the next sentence vanished. The
document then reported perfect coverage of the claims that survived. Blocks are now separated on
markdown's own boundaries before any sentence splitting happens.

**"Below" is usually a preposition.** The cross-reference filter matched a bare `below`, so "the
cost fell below $100 per kilowatt hour" was classified as a pointer to a table and deleted. Every
sentence of that shape was being dropped. The filter now requires the cross-reference sense, "see
below", "the table below", "below:".

Both are the same failure: the extractor silently finding less, and coverage improving because of
it. That is why density is a gate rather than a note.

## Resolution, not just brackets

An anchor that points at nothing looks like a citation to a reader and satisfies a linter that
counts brackets. Every anchor is resolved, and every refusal states what to type:

- a footnote must have a definition
- a reference link must have a target
- a `{cite:key}` must exist in the manifest
- a heading link is navigation, not a source
- a link to the document's own site cites the author
- a relative link points inside the project

Only a **resolved** anchor can mark a claim as sourced. Breaking that is one of the sabotages, and
it was the one that got through on the first run: counting unresolved anchors raises `sourced` and
`coverage` together, so they stay arithmetically consistent with each other while both are wrong.
The independent checker now asserts that a document with no resolved anchor cannot have a sourced
claim.

Coverage also cannot be raised by deleting citations. Removing every source from a document must
not change how many claims are found, or the extractor would be measuring its own output, and
`verify.sh` checks it.

## Verification

```bash
bash scripts/verify.sh
```

Eight layers, deterministic and offline. The independent checker in
`scripts/check_independent.py` imports nothing from the package and rechecks every verdict from
the documents themselves: that the arithmetic holds, that the gate is exactly its stated
conditions, that every reported claim really occurs in the file, that every failure carries a
reason, and that dangling footnotes are found by a second, separately written pair of regular
expressions. `scripts/check_imports.py` proves the independence by walking the import graph with
`ast`.

**Sabotages have to earn their result.** Each must clear three gates in order: the patch applied
and the file changed, the measured output over the corpus differs from the baseline, and only
then, a check noticed. Four of the nine failed to clear a gate on the first run and the harness
said so rather than scoring them green:

- one never applied, because bash has no `r'...'` string prefix and the `r` became part of the
  pattern
- removing the density floor changed nothing, until `corpus/sparse.md` existed to fall below it
- treating code as prose changed nothing, until a corpus document contained a URL inside a fence
- counting unresolved anchors changed the output and no check noticed, which was a genuine hole

Layer 4 guards the corpus itself: it fails the build unless some document passes, some fails, some
has partial coverage, footnote and inline anchors both fail to resolve somewhere, at least three
distinct claim signals appear, some document falls below the density floor, and some document has
full coverage with zero claims. A corpus that stops exercising a rule makes every check about that
rule vacuous, and vacuous checks pass.

### Status

```
sourced verification
python: Python 3.12.3

1. the unit suite
  ok    Ran 30 tests passed

2. the gate runs over the corpus and its exit code means something
        a sourced draft exits 0, an unsourced one exits 1
  ok    the exit code distinguishes a passing draft from a failing one
        good.md cov 100% claims 3 den 2.83 | bad.md cov 0% claims 3 den 4.76 | mixed.md cov 67% claims 3 den 2.46 | sparse.md cov 100% claims 0 den 0.00

3. an independent checker rechecks every verdict
          68 independent checks over 4 documents
  ok    every verdict survives an independent recheck
          walked 1 file(s) from check_independent.py
          independent: nothing in the closure lives under sourced/
  ok    the checker's import graph never reaches the package

4. the corpus actually exercises the rules
          4 documents, unresolved kinds ['footnote', 'inline'], 6 distinct claim signals
  ok    the corpus is decisive

5. coverage cannot be raised by deleting citations
          corpus/good.md: 3 claims cited, 3 claims with every source removed
          corpus/mixed.md: 3 claims cited, 3 claims with every source removed
  ok    the claim count is unchanged when every source is deleted

6. the page carries no external subresource
          5,885 bytes, density shown beside coverage
  ok    the page is self contained

7. sabotage: break it on purpose and watch a check fail
        each must APPLY, then CHANGE the measured output, then be CAUGHT
        unresolved-anchors-count     unit 0, independent 1
  ok    sabotage "unresolved-anchors-count" is caught
        heading-swallows-the-claim   unit 1, independent 1
  ok    sabotage "heading-swallows-the-claim" is caught
        footnote-definitions-become-claims unit 1, independent 1
  ok    sabotage "footnote-definitions-become-claims" is caught
        density-floor-removed        unit 1, independent 1
  ok    sabotage "density-floor-removed" is caught
        self-links-count-as-sources  unit 1, independent 0
  ok    sabotage "self-links-count-as-sources" is caught
        own-site-counts-as-a-source  unit 1, independent 0
  ok    sabotage "own-site-counts-as-a-source" is caught
        missing-footnote-resolves-anyway unit 1, independent 1
  ok    sabotage "missing-footnote-resolves-anyway" is caught
        code-blocks-count-as-citations unit 1, independent 1
  ok    sabotage "code-blocks-count-as-citations" is caught
        coverage-is-not-a-fraction   unit 1, independent 1
  ok    sabotage "coverage-is-not-a-fraction" is caught

8. nothing private is committed
  ok    no tracked file contains a home directory path

17 passed, 0 failed
VERIFY OK
```

## What is not done

- The optional model pass is designed but not implemented. The ambiguous single-soft-signal class
  is currently resolved by the regular expressions alone, at the precision reported above.
- Claims are matched to anchors by proximity: an anchor inside the sentence, or after it but not
  past the start of the next claim. A citation placed at the end of a paragraph covering three
  earlier sentences will only credit the last of them.
- The labelled set is 30 sentences. That is enough to choose between two rules and not enough for
  a confidence interval on the precision figure.
- Only markdown. No AsciiDoc, no reStructuredText, no HTML input.
- The manifest is not validated against the sources it names. A `{cite:key}` resolves when the key
  exists, whether or not the thing behind it says what the sentence claims. That is a different
  and much harder tool.

## Licence

MIT.
