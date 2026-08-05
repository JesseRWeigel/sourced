"""Tests. Every assertion is paired with a negative control.

Checking that the linter rejects a bad draft proves nothing on its own, because a linter that
rejects everything passes that check. Each rejection test therefore has a matching acceptance test
on the nearest good input.
"""
from __future__ import annotations

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sourced import anchors, claims, report  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CORPUS = os.path.join(ROOT, "corpus")
MANIFEST = json.load(open(os.path.join(CORPUS, "manifest.json"), encoding="utf-8"))


def read(name):
    with open(os.path.join(CORPUS, name), encoding="utf-8") as fh:
        return fh.read()


class TestAnchorForms(unittest.TestCase):
    def test_every_supported_form_is_found(self):
        text = ("A[^fn] B [x](https://a.example/p) C [y][r] D <https://b.example/q> "
                "E {cite:k}\n\n[^fn]: note\n[r]: https://c.example/r\n")
        kinds = sorted(a.kind for a in anchors.find_anchors(text))
        self.assertEqual(kinds, ["autolink", "cite", "footnote", "inline", "reference"])

    def test_a_definition_is_not_a_citation_of_itself(self):
        text = "Claim[^a].\n\n[^a]: Source, 2019.\n"
        self.assertEqual(len(anchors.find_anchors(text)), 1)

    def test_urls_inside_code_are_not_citations(self):
        fenced = "Text.\n\n```\ncurl https://example.com/api\n```\n"
        self.assertEqual(anchors.find_anchors(fenced), [])
        inline = "Run `curl <https://example.com>` first.\n"
        self.assertEqual(anchors.find_anchors(inline), [])
        # Negative control: the same URL outside code is found.
        self.assertEqual(len(anchors.find_anchors("See <https://example.com>.\n")), 1)

    def test_stripping_code_preserves_offsets(self):
        text = "abc `xy` def"
        self.assertEqual(len(anchors.strip_code(text)), len(text))


class TestResolution(unittest.TestCase):
    def test_a_missing_footnote_definition_fails_with_a_reason(self):
        got = anchors.resolve_all("Claim[^gone].\n", MANIFEST)
        self.assertFalse(got[0].resolved)
        self.assertIn("never defined", got[0].why)
        # Negative control.
        self.assertTrue(anchors.resolve_all("Claim[^a].\n\n[^a]: S\n", MANIFEST)[0].resolved)

    def test_a_missing_reference_definition_fails(self):
        self.assertFalse(anchors.resolve_all("Claim [t][nope].\n", MANIFEST)[0].resolved)
        self.assertTrue(anchors.resolve_all(
            "Claim [t][r].\n\n[r]: https://e.example/x\n", MANIFEST)[0].resolved)

    def test_an_unknown_cite_key_fails(self):
        self.assertFalse(anchors.resolve_all("Claim{cite:nope}.\n", MANIFEST)[0].resolved)
        self.assertTrue(anchors.resolve_all("Claim{cite:cea2024}.\n", MANIFEST)[0].resolved)

    def test_a_heading_link_is_not_a_source(self):
        got = anchors.resolve_all("Claim [see](#methods).\n", MANIFEST)
        self.assertFalse(got[0].resolved)
        self.assertIn("navigation", got[0].why)

    def test_a_link_to_the_documents_own_site_is_not_a_source(self):
        m = dict(MANIFEST, own_host="example.com")
        got = anchors.resolve_all("Claim [p](https://example.com/other).\n", m, "example.com")
        self.assertFalse(got[0].resolved)
        # Negative control: another host resolves.
        got2 = anchors.resolve_all("Claim [p](https://other.example/x).\n", m, "example.com")
        self.assertTrue(got2[0].resolved)

    def test_a_relative_link_is_not_a_source(self):
        self.assertFalse(anchors.resolve_all("Claim [p](../notes.md).\n", MANIFEST)[0].resolved)

    def test_bare_urls_can_be_required_to_be_in_the_manifest(self):
        strict = dict(MANIFEST, allow_bare_urls=False)
        self.assertFalse(anchors.resolve_all(
            "Claim <https://unlisted.example/x>.\n", strict)[0].resolved)
        # The one URL that is in the manifest still resolves under the strict setting.
        self.assertTrue(anchors.resolve_all(
            "Claim <https://www.cec.org.cn/annual-2024>.\n", strict)[0].resolved)

    def test_every_refusal_carries_a_reason(self):
        for text in ("Claim[^x].\n", "Claim [t][y].\n", "Claim{cite:z}.\n",
                     "Claim [s](#h).\n", "Claim [s](../a.md).\n"):
            got = anchors.resolve_all(text, MANIFEST)
            self.assertTrue(got[0].why.strip(), text)


class TestExtraction(unittest.TestCase):
    def test_a_heading_does_not_swallow_the_claim_beneath_it(self):
        """The bug that made coverage look perfect by finding fewer claims."""
        text = "# A heading with no full stop\n\nAdoption grew 40 percent in 2024.\n"
        got = claims.extract(text)
        self.assertEqual(len(got), 1)
        self.assertIn("Adoption grew", got[0].text)

    def test_a_footnote_definition_is_not_a_claim(self):
        text = "Claim about 40 percent[^a].\n\n[^a]: Agency report, 2024, page 12.\n"
        got = claims.extract(text)
        self.assertEqual(len(got), 1)
        self.assertNotIn("Agency report", got[0].text)

    def test_sentences_asserting_nothing_are_not_claims(self):
        for text in ("This section explains the setup.\n",
                     "Suppose you had 40 servers.\n",
                     "I think 40 percent is high.\n",
                     "See the table below.\n",
                     "# Chapter 3\n"):
            self.assertEqual(claims.extract(text), [], text)

    def test_a_bare_number_alone_is_not_a_claim(self):
        self.assertEqual(claims.extract("Go to step 3.\n"), [])
        # Negative control: a number with a unit is.
        self.assertEqual(len(claims.extract("The file was 3 GB.\n")), 1)

    def test_abbreviations_do_not_split_a_sentence(self):
        text = "Smith et al. 2019 found that adoption grew 40 percent.\n"
        self.assertEqual(len(claims.extract(text)), 1)

    def test_citations_do_not_change_how_many_claims_are_found(self):
        """The invariant that stops coverage being gamed.

        If adding or removing anchors changed the claim count, an author could raise coverage by
        deleting citations, and the extractor would be measuring its own output.
        """
        import re
        cited = read("good.md")
        # Remove the citations AND the bibliography lines they point at. Removing only the markers
        # leaves a definition line beginning with a bare colon, which is prose rather than a
        # definition, and the extractor would correctly find a new claim in it. That would be the
        # test corrupting the document rather than the extractor being citation sensitive.
        stripped = re.sub(r"^\[\^[^\]]+\]:.*$", "", cited, flags=re.M)
        stripped = re.sub(r"\[\^[^\]]+\]", "", stripped)
        stripped = re.sub(r"\{cite:[^}]+\}", "", stripped)
        stripped = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", stripped)
        self.assertEqual(len(claims.extract(cited)), len(claims.extract(stripped)),
                         "the extractor found a different number of claims once the citations "
                         "were removed, so coverage could be raised by deleting sources")

    def test_density_is_claims_per_hundred_words(self):
        self.assertAlmostEqual(claims.density([1] * 3, 300), 1.0, delta=0.001)
        self.assertEqual(claims.density([], 0), 0.0)


class TestGate(unittest.TestCase):
    def test_a_fully_sourced_draft_passes(self):
        v = report.lint("good.md", read("good.md"), MANIFEST)
        self.assertTrue(v.passed, v.failures)
        self.assertAlmostEqual(v.coverage, 1.0, delta=0.001)

    def test_an_unsourced_draft_fails(self):
        v = report.lint("bad.md", read("bad.md"), MANIFEST)
        self.assertFalse(v.passed)
        self.assertLess(v.coverage, 1.0)

    def test_both_drafts_yield_the_same_claims(self):
        """Same prose, different citations. The extractor must not notice the difference."""
        a = report.lint("good.md", read("good.md"), MANIFEST)
        b = report.lint("bad.md", read("bad.md"), MANIFEST)
        self.assertEqual(len(a.claims), len(b.claims))

    def test_a_broken_extractor_fails_the_build_rather_than_passing(self):
        """Coverage rises when the extractor breaks. Density is what catches it."""
        text = read("good.md")
        v = report.lint("x", text, dict(MANIFEST, min_density=99.0))
        self.assertFalse(v.passed)
        self.assertTrue(any("density" in f for f in v.failures))
        # Negative control: at the real floor the same document passes.
        self.assertTrue(report.lint("x", text, MANIFEST).passed)

    def test_an_unresolved_anchor_alone_fails_the_build(self):
        text = "Adoption grew 40 percent in 2024[^gone]. Costs fell 10 percent[^gone2].\n"
        v = report.lint("x", text, dict(MANIFEST, min_density=0.0))
        self.assertFalse(v.passed)
        self.assertTrue(any("unresolved" in f for f in v.failures))

    def test_a_document_with_no_claims_does_not_divide_by_zero(self):
        v = report.lint("x", "# Heading\n\nThis section explains the setup.\n",
                        dict(MANIFEST, min_density=0.0))
        self.assertEqual(len(v.claims), 0)
        self.assertAlmostEqual(v.coverage, 1.0, delta=0.001)

    def test_failures_name_what_to_fix(self):
        v = report.lint("bad.md", read("bad.md"), MANIFEST)
        self.assertTrue(all(len(f) > 25 for f in v.failures))
        self.assertTrue(any("never defined" in f for f in v.failures))


class TestRender(unittest.TestCase):
    def _page(self):
        return report.render([report.lint("good.md", read("good.md"), MANIFEST),
                              report.lint("bad.md", read("bad.md"), MANIFEST)])

    def test_no_external_subresource(self):
        import re
        page = self._page()
        for url in re.findall(r'src\s*=\s*["\']([^"\']+)', page, re.I):
            self.assertFalse(url.startswith(("http", "//")), url)
        self.assertNotIn("<script", page.lower())

    def test_the_page_shows_claim_count_beside_coverage(self):
        page = self._page()
        self.assertIn("coverage", page)
        self.assertIn("claims", page)
        self.assertIn("density", page)

    def test_html_in_a_claim_is_escaped(self):
        v = report.lint("x", "Growth was 40 percent in 2024 <img src=x onerror=alert(1)>.\n",
                        dict(MANIFEST, min_density=0.0))
        page = report.render([v])
        self.assertNotIn("<img src=x", page)

    def test_rendering_is_deterministic(self):
        self.assertEqual(self._page(), self._page())


if __name__ == "__main__":
    unittest.main(verbosity=2)
