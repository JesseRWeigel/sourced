"""Citation anchors: finding them in a draft, and resolving them against a source manifest.

An anchor is the link between a sentence and the thing that backs it. This supports the forms
people actually write in markdown, because a linter that only understands one of them reports a
document as unsourced when it is fully sourced, and gets turned off within a day:

    [^1]                        a footnote reference
    [text](https://…)           an inline link
    [text][ref]                 a reference-style link
    <https://…>                 an autolink
    {cite:smith2019}            an explicit manifest key, for sources that are not URLs

RESOLUTION IS THE POINT. An anchor that points at nothing is worse than no anchor, because it
looks like a citation to a reader and satisfies a naive linter. So every anchor is resolved:
a footnote must have a definition, a reference link must have a target, a manifest key must exist
in the manifest, and a URL must appear in the manifest unless the manifest declares that bare URLs
are self-sourcing.

WHAT AN ANCHOR IS NOT. A link to another heading in the same document is navigation. A link to a
sibling page of the same site is not a source for a factual claim about the world. Both are
excluded and both exclusions are stated, because counting them would inflate coverage with
citations that cite the author.
"""
from __future__ import annotations

import dataclasses
import re

FOOTNOTE_REF = re.compile(r"\[\^([^\]\s]+)\]")
FOOTNOTE_DEF = re.compile(r"^\[\^([^\]\s]+)\]:\s*(.+)$", re.M)
INLINE_LINK = re.compile(r"\[([^\]]*)\]\((\S+?)(?:\s+\"[^\"]*\")?\)")
REF_LINK = re.compile(r"\[([^\]]*)\]\[([^\]]+)\]")
REF_DEF = re.compile(r"^\[([^\]^][^\]]*)\]:\s*(\S+)", re.M)
AUTOLINK = re.compile(r"<(https?://[^>\s]+)>")
CITE_KEY = re.compile(r"\{cite:([A-Za-z0-9_.:-]+)\}")

# Fenced and inline code are stripped before anchors are looked for. A URL inside a code sample is
# an example, not a citation, and counting it lets a document pass by including a snippet.
FENCE = re.compile(r"^```.*?^```", re.M | re.S)
INLINE_CODE = re.compile(r"`[^`\n]*`")


@dataclasses.dataclass(frozen=True)
class Anchor:
    kind: str            # footnote | inline | reference | autolink | cite
    key: str             # the footnote name, reference name, manifest key, or URL
    span: tuple[int, int]
    resolved: bool = False
    target: str = ""
    why: str = ""        # why it did not resolve, when it did not


def strip_code(text: str) -> str:
    """Replace code with spaces of the same length, so offsets into the document stay correct."""
    def blank(m):
        return " " * (m.end() - m.start())
    return INLINE_CODE.sub(blank, FENCE.sub(blank, text))


def find_anchors(text: str) -> list[Anchor]:
    """Every citation anchor in the draft, in document order."""
    body = strip_code(text)
    found: list[Anchor] = []
    # Definitions are not references. A footnote definition line contains its own name and would
    # otherwise be counted as a citation of itself.
    def_spans = [m.span() for m in FOOTNOTE_DEF.finditer(body)] + \
                [m.span() for m in REF_DEF.finditer(body)]

    def in_definition(span):
        return any(a <= span[0] < b for a, b in def_spans)

    for m in FOOTNOTE_REF.finditer(body):
        if not in_definition(m.span()):
            found.append(Anchor("footnote", m.group(1), m.span()))
    for m in INLINE_LINK.finditer(body):
        if not in_definition(m.span()):
            found.append(Anchor("inline", m.group(2), m.span()))
    for m in REF_LINK.finditer(body):
        if not in_definition(m.span()):
            found.append(Anchor("reference", m.group(2), m.span()))
    for m in AUTOLINK.finditer(body):
        found.append(Anchor("autolink", m.group(1), m.span()))
    for m in CITE_KEY.finditer(body):
        found.append(Anchor("cite", m.group(1), m.span()))
    return sorted(found, key=lambda a: a.span[0])


def footnote_definitions(text: str) -> dict[str, str]:
    return {m.group(1): m.group(2).strip() for m in FOOTNOTE_DEF.finditer(strip_code(text))}


def reference_definitions(text: str) -> dict[str, str]:
    return {m.group(1).lower(): m.group(2).strip() for m in REF_DEF.finditer(strip_code(text))}


def is_self_reference(target: str, own_host: str = "") -> tuple[bool, str]:
    """Is this a link to the document itself or to its own site?

    Both are excluded from counting as sources. A heading anchor cites the author, and so does a
    link to a sibling page of the same site. Allowing either lets a document reach full coverage
    by linking to itself, which is the failure mode that makes a coverage number worthless.
    """
    t = target.strip()
    if t.startswith("#"):
        return True, "an in-document heading link, which is navigation rather than a source"
    if own_host and re.match(rf"https?://(www\.)?{re.escape(own_host)}(/|$)", t, re.I):
        return True, f"a link to {own_host}, the document's own site"
    if not re.match(r"https?://", t) and not t.startswith("/") and "." not in t.split("/")[0]:
        return False, ""
    return False, ""


def resolve(anchor: Anchor, footnotes: dict[str, str], references: dict[str, str],
            manifest: dict, own_host: str = "") -> Anchor:
    """Turn an anchor into a resolved one, or record exactly why it failed.

    Every branch returns a reason. "3 unresolved anchors" tells an author nothing; "footnote 4 is
    referenced but never defined" tells them what to type.
    """
    entries = manifest.get("sources", {})
    bare_urls_ok = bool(manifest.get("allow_bare_urls", True))

    def fail(why):
        return dataclasses.replace(anchor, resolved=False, why=why)

    def ok(target):
        self_ref, why = is_self_reference(target, own_host)
        if self_ref:
            return fail(why)
        return dataclasses.replace(anchor, resolved=True, target=target)

    if anchor.kind == "footnote":
        target = footnotes.get(anchor.key)
        if target is None:
            return fail(f"footnote [^{anchor.key}] is referenced but never defined")
        return ok(target)

    if anchor.kind == "reference":
        target = references.get(anchor.key.lower())
        if target is None:
            return fail(f"reference link [{anchor.key}] has no definition")
        return ok(target)

    if anchor.kind == "cite":
        if anchor.key not in entries:
            return fail(f"{{cite:{anchor.key}}} is not a key in the source manifest")
        entry = entries[anchor.key]
        target = entry.get("url") or entry.get("doi") or entry.get("title") or anchor.key
        return ok(str(target))

    # inline or autolink: a URL
    target = anchor.key
    self_ref, why = is_self_reference(target, own_host)
    if self_ref:
        return fail(why)
    if not re.match(r"https?://", target):
        return fail(f"{target!r} is a relative link, so it points inside this project rather "
                    f"than at a source")
    known = any((e.get("url") or "").rstrip("/") == target.rstrip("/") for e in entries.values())
    if known or bare_urls_ok:
        return ok(target)
    return fail(f"{target} is not listed in the source manifest, and this manifest sets "
                f"allow_bare_urls to false")


def resolve_all(text: str, manifest: dict, own_host: str = "") -> list[Anchor]:
    footnotes = footnote_definitions(text)
    references = reference_definitions(text)
    return [resolve(a, footnotes, references, manifest, own_host) for a in find_anchors(text)]
