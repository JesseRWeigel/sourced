"""Finding the sentences that assert something about the world.

Not every sentence needs a source. "This section explains the setup" asserts nothing. "Adoption
grew 40 percent in 2024" asserts a great deal. The linter is only as good as this distinction, and
getting it wrong in either direction ruins it: too loose and every heading needs a footnote, too
tight and the document passes with nothing checked.

TWO STAGES, AND THE ORDER MATTERS.

  1. A cheap deterministic pass marks sentences that carry a factual signature: a number, a date,
     a percentage, a named quantity, a comparative, an attribution verb, a superlative. This runs
     with no model, is reproducible, and is what `verify.sh` measures.

  2. A local model is asked about the sentences the first pass was unsure of. This is optional,
     cached, and never the only thing standing between a claim and the build passing. A linter
     that cannot run without a GPU is a linter that gets removed from CI.

THE STAT THAT LIES. Coverage, the fraction of claims with a resolvable source, is the number this
tool exists to publish. On its own it is self-referential and dangerous: an extractor that finds
four claims in a two thousand word essay will report 100 percent coverage, and an extractor that
silently degrades makes the build greener rather than redder. Nobody investigates a green build.

So coverage is always reported with DENSITY, claims found per hundred words, and the linter fails
when density drops below a floor. A document that genuinely contains almost no factual assertions
declares that in its manifest and says why. Silence is not permitted to look like success.
"""
from __future__ import annotations

import dataclasses
import re

# Sentence splitting that survives the abbreviations technical prose is full of. A naive split on
# ". " turns "et al. 2019 showed" into two sentences and invents a claim out of half of one.
ABBREV = r"(?<!\bet al)(?<!\bi\.e)(?<!\be\.g)(?<!\bcf)(?<!\bvs)(?<!\bFig)(?<!\bNo)(?<!\bDr)" \
         r"(?<!\bMr)(?<!\bMs)(?<!\bSt)(?<!\bvol)(?<!\bpp)(?<!\bca)"
SENTENCE_END = re.compile(ABBREV + r"(?<=[.!?])[\"')\]]*\s+(?=[A-Z\"'(\[])")

# Signatures of an assertion about the world.
NUMBER = re.compile(r"(?<![\w.])\d[\d,]*(?:\.\d+)?%?(?![\w])")
YEAR = re.compile(r"\b(1[89]\d{2}|20\d{2})\b")
PERCENT = re.compile(r"\b\d+(?:\.\d+)?\s*(?:%|percent|per cent)\b", re.I)
COMPARATIVE = re.compile(r"\b(more|less|fewer|greater|higher|lower|faster|slower|larger|"
                         r"smaller|better|worse|cheaper|twice|half|double|triple)\b", re.I)
SUPERLATIVE = re.compile(r"\b(most|least|best|worst|largest|smallest|fastest|slowest|only|"
                         r"first|never|always|every|all)\b", re.I)
ATTRIBUTION = re.compile(r"\b(according to|reported|found that|showed that|shows that|"
                         r"concluded|estimates?|estimated|study|studies|research|survey|"
                         r"data|census|report(?:s|ed)?|analysis)\b", re.I)
# Units, including time and temperature. Those two were missing at first and cost real recall:
# "the longest run took 8 hours" and "temperatures above 30 degrees were recorded" are both plain
# factual claims and both were being dropped. Measured on the labelled set, adding them moved
# recall from 86 percent to 100 percent with no loss of precision.
UNIT = re.compile(r"\b\d+(?:\.\d+)?\s*(?:kg|g|mg|km|m|cm|mm|mi|ft|lb|oz|t|tonnes?|tons?"
                  r"|s|ms|ns|sec|secs|seconds?|min|mins|minutes?|h|hrs?|hours?|days?|weeks?"
                  r"|months?|years?|decades?"
                  r"|hz|khz|mhz|ghz|gb|mb|kb|tb|pb|w|kw|mw|gw|twh|gwh|kwh|wh|v|a|mah"
                  r"|degrees?|celsius|fahrenheit|c|f|k|usd|eur|gbp)\b", re.I)
MONEY = re.compile(r"[$£€]\s?\d|\b\d+(?:\.\d+)?\s*(?:dollars|euros|pounds|billion|million|"
                   r"trillion|thousand)\b", re.I)

# Sentences that assert nothing about the world however many numbers they contain.
STRUCTURAL = re.compile(r"^\s*(#{1,6}\s|\||>|\d+\.\s|[-*+]\s*$)")
# Cross-references, which assert nothing. "below" and "above" must NOT appear here as bare words:
# "the cost fell below $100" and "temperatures above 30 degrees" are ordinary factual claims, and
# an earlier version dropped every one of them. That is the exact failure this tool exists to
# catch, an extractor quietly finding fewer claims and reporting better coverage for it.
SELF_REFERENTIAL = re.compile(
    r"\b(this (section|chapter|post|article|page|document|table|figure|guide)"
    r"|(see|shown|listed|described|detailed|summarised|summarized|given|set out|explained)"
    r"\s+(below|above)"
    r"|(table|figure|chart|diagram|section|list|example)\s+(below|above)"
    r"|(below|above)\s*[:.]"
    r"|as follows|see also|read more|in this (post|article|section))\b", re.I)
HYPOTHETICAL = re.compile(r"\b(suppose|imagine|for example, if|say you|let us say|hypothetical|"
                          r"would be|could be|might be|if you)\b", re.I)
FIRST_PERSON_OPINION = re.compile(r"\b(I think|I believe|in my (view|opinion|experience)|"
                                  r"I prefer|I like|I find)\b", re.I)

# Claims per hundred words below which the extractor is assumed to have stopped working.
#
# Measured, not picked. Across 87 real technical drafts totalling 134,744 words:
#
#     min 0.52   p05 1.10   p25 1.37   median 1.55   p75 1.85   max 2.38
#
# A floor of 1.00 would fail 2 of those 87, and 0.50 would fail none. This is a tripwire for a
# broken extractor rather than a rule about writing style, so it sits below the observed tail but
# high enough to catch a real degradation: 0.80 fails 1 of 87 genuinely claim-light drafts, and
# trips on anything that halves the median. `scripts/calibrate.py` regenerates these numbers.
MIN_DENSITY = 0.8


@dataclasses.dataclass(frozen=True)
class Claim:
    text: str
    span: tuple[int, int]
    signals: tuple[str, ...]
    sourced: bool = False
    anchor: str = ""

    @property
    def why(self) -> str:
        return ", ".join(self.signals)


BLOCK_LINE = re.compile(r"^\s*(#{1,6}\s|\[\^[^\]\s]+\]:|\[[^\]^][^\]]*\]:\s*\S+$|\||[-*+=]{3,}\s*$)")


def blocks(text: str) -> list[tuple[str, int]]:
    """Prose blocks with their offsets, with markdown structure removed.

    This exists because of a bug worth keeping in mind. Sentence splitting alone looks for a full
    stop, and a markdown heading has none. So "# Solar capacity in 2024" ran straight into the
    paragraph beneath it, the combined text began with a "#", the structural filter correctly said
    a heading asserts nothing, and the real claim in the following sentence vanished. The document
    then reported perfect coverage of the claims that survived.

    A silently shrinking extractor is the worst failure this tool can have, because it makes the
    build greener. Blocks are therefore separated first, on the boundaries markdown actually uses,
    and only then split into sentences.

    Footnote and reference definitions are dropped here. A bibliography line is full of years and
    numbers and would otherwise be extracted as an unsourced claim citing itself.
    """
    from .anchors import strip_code
    body = strip_code(text)
    out: list[tuple[str, int]] = []
    buf: list[str] = []
    buf_start = 0
    offset = 0
    for line in body.splitlines(keepends=True):
        stripped = line.strip()
        boundary = (not stripped) or bool(BLOCK_LINE.match(line))
        if boundary:
            if buf:
                out.append(("".join(buf), buf_start))
                buf = []
        else:
            if not buf:
                buf_start = offset
            buf.append(line)
        offset += len(line)
    if buf:
        out.append(("".join(buf), buf_start))
    return out


def sentences(text: str) -> list[tuple[str, tuple[int, int]]]:
    """Sentences with their offsets into the original document.

    Offsets are kept so a claim can be reported at a line number and matched against anchors that
    sit inside or just after it. A linter that says "some claim somewhere is unsourced" is one
    nobody can act on.
    """
    out = []
    for block, base in blocks(text):
        start = 0
        for m in SENTENCE_END.finditer(block):
            chunk = block[start:m.start() + 1]
            if chunk.strip():
                out.append((chunk.strip(), (base + start, base + m.start() + 1)))
            start = m.end()
        tail = block[start:]
        if tail.strip():
            out.append((tail.strip(), (base + start, base + len(block))))
    return out


def signals_for(sentence: str) -> tuple[str, ...]:
    """Which factual signatures this sentence carries. Empty means it asserts nothing checkable."""
    if STRUCTURAL.match(sentence) or SELF_REFERENTIAL.search(sentence):
        return ()
    if HYPOTHETICAL.search(sentence) or FIRST_PERSON_OPINION.search(sentence):
        return ()
    found = []
    for name, pattern in (("percentage", PERCENT), ("money", MONEY), ("unit", UNIT),
                          ("year", YEAR), ("attribution", ATTRIBUTION),
                          ("comparative", COMPARATIVE), ("superlative", SUPERLATIVE),
                          ("number", NUMBER)):
        if pattern.search(sentence):
            found.append(name)
    # A bare number with nothing else is weak evidence: version numbers, list indices and step
    # counts all match. It only counts when something else in the sentence agrees.
    if found == ["number"]:
        return ()
    return tuple(found)


def extract(text: str) -> list[Claim]:
    """Every sentence that asserts something, deterministically and with no model."""
    out = []
    for sentence, span in sentences(text):
        sig = signals_for(sentence)
        if sig:
            out.append(Claim(sentence, span, sig))
    return out


def word_count(text: str) -> int:
    from .anchors import strip_code
    return len(re.findall(r"\b[\w'-]+\b", strip_code(text)))


def density(claims: list[Claim], words: int) -> float:
    """Claims per hundred words. The number that keeps coverage honest."""
    return 0.0 if words <= 0 else 100.0 * len(claims) / words


def attach_anchors(claims: list[Claim], anchors, lookahead: int = 200) -> list[Claim]:
    """Decide which claims are sourced.

    A claim counts as sourced when a RESOLVED anchor sits inside it or within `lookahead`
    characters after it, which is where a footnote marker ending a sentence lands. Unresolved
    anchors are deliberately not counted: an anchor pointing at nothing looks like a citation to a
    reader and satisfies a linter that only counts brackets, which is the exact failure this tool
    exists to prevent.
    """
    resolved = sorted((a for a in anchors if a.resolved), key=lambda a: a.span[0])
    starts = sorted(c.span[0] for c in claims)
    out = []
    for c in claims:
        # The lookahead must not reach past the next claim. Without that bound it crosses a
        # paragraph break and credits this sentence with the citation belonging to the next one,
        # which quietly turns an unsourced claim into a sourced one.
        nxt = next((s for s in starts if s > c.span[1]), None)
        limit = c.span[1] + lookahead if nxt is None else min(c.span[1] + lookahead, nxt)
        hit = next((a for a in resolved
                    if c.span[0] <= a.span[0] <= limit), None)
        out.append(dataclasses.replace(c, sourced=hit is not None,
                                       anchor=hit.target if hit else ""))
    return out
