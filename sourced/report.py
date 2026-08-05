"""The verdict, as a build gate and as a page.

THE GATE HAS TWO CONDITIONS, and the second is the one that matters.

  COVERAGE   the fraction of claims with a resolvable source must meet the threshold.

  DENSITY    the claims found per hundred words must meet a floor.

Coverage alone is a stat that can be satisfied by finding fewer claims. An extractor that breaks,
or a regex that stops matching after an edit, reports a higher coverage and a greener build.
Density is what makes that visible: if a document suddenly yields a third as many claims, the gate
fails and says the extractor looks broken rather than congratulating the author.

A document that genuinely contains few factual assertions sets `min_density` in its manifest and
writes down why. That is a decision somebody made on the record, which is the point.
"""
from __future__ import annotations

import dataclasses
import html
import json

from . import anchors as anchor_mod
from . import claims as claim_mod


@dataclasses.dataclass(frozen=True)
class Verdict:
    path: str
    words: int
    claims: list
    anchors: list
    coverage: float
    density: float
    min_coverage: float
    min_density: float
    failures: list[str]

    @property
    def passed(self) -> bool:
        return not self.failures

    @property
    def sourced(self) -> int:
        return sum(1 for c in self.claims if c.sourced)

    @property
    def unresolved(self) -> list:
        return [a for a in self.anchors if not a.resolved]

    def to_json(self) -> dict:
        return {
            "path": self.path, "words": self.words,
            "claims": len(self.claims), "sourced": self.sourced,
            "anchors_total": len(self.anchors),
            "anchors_resolved": sum(1 for a in self.anchors if a.resolved),
            "coverage": round(self.coverage, 4),
            "density": round(self.density, 4),
            "min_coverage": self.min_coverage, "min_density": self.min_density,
            "passed": self.passed, "failures": self.failures,
            "unresolved_anchors": [{"kind": a.kind, "key": a.key, "why": a.why}
                                   for a in self.unresolved],
            "unsourced_claims": [{"text": c.text, "signals": list(c.signals),
                                  "offset": c.span[0]}
                                 for c in self.claims if not c.sourced],
        }


def lint(path: str, text: str, manifest: dict) -> Verdict:
    min_coverage = float(manifest.get("min_coverage", 1.0))
    min_density = float(manifest.get("min_density", claim_mod.MIN_DENSITY))
    own_host = manifest.get("own_host", "")

    resolved = anchor_mod.resolve_all(text, manifest, own_host)
    found = claim_mod.attach_anchors(claim_mod.extract(text), resolved)
    words = claim_mod.word_count(text)
    density = claim_mod.density(found, words)
    coverage = (sum(1 for c in found if c.sourced) / len(found)) if found else 1.0

    failures = []
    if coverage < min_coverage:
        n = sum(1 for c in found if not c.sourced)
        failures.append(f"coverage is {coverage:.0%}, below the required {min_coverage:.0%}: "
                        f"{n} of {len(found)} claims have no resolvable source")
    if density < min_density:
        failures.append(
            f"claim density is {density:.2f} per hundred words, below the floor of "
            f"{min_density:.2f}. Either this draft asserts almost nothing, or the extractor has "
            f"stopped finding claims. The second is more likely and would make coverage "
            f"meaningless, so this fails rather than passing quietly.")
    for a in resolved:
        if not a.resolved:
            failures.append(f"unresolved anchor: {a.why}")
    return Verdict(path, words, found, resolved, coverage, density,
                   min_coverage, min_density, failures)


def _e(s) -> str:
    return html.escape(str(s), quote=True)


CSS = """
:root{--ink:#16191d;--dim:#59626c;--faint:#8a939d;--rule:#e0e5ea;--bg:#f6f8fa;--card:#fff;
--ok:#2f7d52;--no:#b8362f;--warn:#9a6b13;--shadow:rgba(20,30,45,.06)}
@media(prefers-color-scheme:dark){:root{--ink:#e7ebef;--dim:#98a2ac;--faint:#6c7681;
--rule:#2a3038;--bg:#0f1216;--card:#181c22;--ok:#5cb383;--no:#e0736b;--warn:#d1a24a;
--shadow:rgba(0,0,0,.45)}}
:root[data-theme="dark"]{--ink:#e7ebef;--dim:#98a2ac;--faint:#6c7681;--rule:#2a3038;--bg:#0f1216;
--card:#181c22;--ok:#5cb383;--no:#e0736b;--warn:#d1a24a;--shadow:rgba(0,0,0,.45)}
:root[data-theme="light"]{--ink:#16191d;--dim:#59626c;--faint:#8a939d;--rule:#e0e5ea;
--bg:#f6f8fa;--card:#fff;--ok:#2f7d52;--no:#b8362f;--warn:#9a6b13;--shadow:rgba(20,30,45,.06)}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:15.5px/1.62 ui-sans-serif,system-ui,
-apple-system,Segoe UI,Roboto,Helvetica,sans-serif;-webkit-font-smoothing:antialiased}
.wrap{max-width:54rem;margin:0 auto;padding:2.5rem 1.25rem 5rem}
h1{font-size:1.45rem;font-weight:650;margin:0 0 1.6rem;letter-spacing:-.015em}
h2{font-size:.7rem;font-weight:650;letter-spacing:.1em;text-transform:uppercase;
color:var(--faint);margin:2.2rem 0 .7rem}
.doc{background:var(--card);border:1px solid var(--rule);border-radius:10px;
box-shadow:0 1px 3px var(--shadow);margin-bottom:1rem;overflow:hidden}
.head{display:flex;flex-wrap:wrap;align-items:baseline;gap:.9rem;padding:1.1rem 1.3rem;
border-bottom:1px solid var(--rule)}
.path{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:.92rem;font-weight:600}
.badge{font-size:.7rem;font-weight:700;letter-spacing:.06em;text-transform:uppercase;
padding:.2rem .5rem;border-radius:4px}
.badge.p{color:var(--ok);border:1px solid var(--ok)}
.badge.f{color:var(--no);border:1px solid var(--no)}
.stats{margin-left:auto;display:flex;gap:1.3rem;font-variant-numeric:tabular-nums;
font-size:.86rem;color:var(--dim)}
.stats b{color:var(--ink);font-weight:650}
.body{padding:1.1rem 1.3rem}
.fail{color:var(--no);margin:0 0 .55rem;font-size:.9rem}
.claim{border-left:2px solid var(--rule);padding:.1rem 0 .1rem .85rem;margin:0 0 .7rem;
font-size:.9rem;color:var(--dim)}
.claim.no{border-left-color:var(--no)}
.claim .sig{font-size:.68rem;letter-spacing:.06em;text-transform:uppercase;color:var(--faint);
display:block;margin-bottom:.12rem}
.none{color:var(--dim);font-size:.9rem;margin:0}
.note{color:var(--dim);font-size:.87rem;max-width:38rem;line-height:1.58}
.bar{display:flex;height:8px;border-radius:4px;overflow:hidden;background:var(--rule);
margin:.5rem 0 .1rem;max-width:16rem}
.bar i{display:block;background:var(--ok)}
footer{margin-top:3rem;padding-top:1.2rem;border-top:1px solid var(--rule);color:var(--faint);
font-size:.8rem;line-height:1.6}
"""


def render(verdicts: list[Verdict], title: str = "Source coverage") -> str:
    total_claims = sum(len(v.claims) for v in verdicts)
    total_sourced = sum(v.sourced for v in verdicts)
    overall = (total_sourced / total_claims) if total_claims else 1.0
    failed = sum(1 for v in verdicts if not v.passed)

    parts = [
        "<!-- Generated by sourced. -->",
        f"<title>{_e(title)}</title>",
        '<meta name="viewport" content="width=device-width,initial-scale=1">',
        f"<style>{CSS}</style>",
        '<div class="wrap">',
        f"<h1>{_e(title)}</h1>",
        f'<p class="note">{total_sourced:,} of {total_claims:,} factual claims across '
        f'{len(verdicts)} document{"s" if len(verdicts) != 1 else ""} resolve to a source. '
        f'{failed} document{"s" if failed != 1 else ""} would fail the build.</p>',
        f'<div class="bar"><i style="width:{overall * 100:.1f}%"></i></div>',
        f'<p class="note" style="font-size:.8rem">{overall:.1%} overall. A coverage figure means '
        f'nothing without the claim count beside it, which is why both are always shown.</p>',
    ]

    for v in verdicts:
        cls, label = ("p", "passes") if v.passed else ("f", "fails")
        parts += [
            '<div class="doc"><div class="head">',
            f'<span class="path">{_e(v.path)}</span>',
            f'<span class="badge {cls}">{label}</span>',
            f'<span class="stats"><span>coverage <b>{v.coverage:.0%}</b></span>'
            f'<span>claims <b>{len(v.claims)}</b></span>'
            f'<span>density <b>{v.density:.2f}</b>/100w</span>'
            f'<span>words <b>{v.words:,}</b></span></span>',
            '</div><div class="body">',
        ]
        for f in v.failures:
            parts.append(f'<p class="fail">{_e(f)}</p>')
        unsourced = [c for c in v.claims if not c.sourced]
        if unsourced:
            parts.append("<h2 style='margin-top:.6rem'>Claims with no resolvable source</h2>")
            for c in unsourced:
                parts.append(f'<p class="claim no"><span class="sig">{_e(c.why)}</span>'
                             f"{_e(c.text[:400])}</p>")
        elif v.passed:
            parts.append('<p class="none">Every claim resolves to a source.</p>')
        parts.append("</div></div>")

    parts += [
        "<footer>Claims are found by a deterministic pass over the prose, with no model in the "
        "loop, so this report is reproducible. Density is published beside coverage because a "
        "coverage figure rises when the extractor breaks, and a build that goes green on failure "
        "is worse than one that goes red.</footer></div>",
    ]
    return "\n".join(parts) + "\n"


def load_manifest(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except FileNotFoundError:
        return {}
