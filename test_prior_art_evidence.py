"""Regression tests for prior-art provenance and published text comparisons."""

import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import prior_art_checker as search
from browser_patent_search import GooglePatentsBrowser
from prior_art_multi_agent import analyze_prior_art_with_agents, search_lens_patents


ABSTRACT = "A monitoring system comprising a moisture sensor and an irrigation valve."


class PriorArtEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(search, "EMBEDDINGS_AVAILABLE", False))
        self.enterContext(patch.object(search, "OPENROUTER_API_KEY", ""))
        self.enterContext(patch.object(search, "SERPER_API_KEY", ""))
        self.enterContext(patch("requests.sessions.Session.request", side_effect=AssertionError("Unexpected network request")))
        self.searcher = search.EnterprisePriorArtSearch()

    def test_page_requires_publication_metadata_before_confirming(self):
        unconfirmed = search.PatentResult("US1234567", "AI title", abstract="Invented details")
        confirmed = search.PatentResult("US1234568", "AI title", abstract="Invented details")
        responses = [
            SimpleNamespace(status_code=200, text="<html>Search results</html>"),
            SimpleNamespace(status_code=200, text='<meta name="DC.title" content="Indexed title">'),
        ]
        with patch.object(self.searcher.session, "get", side_effect=responses), patch.object(search.time, "sleep"):
            self.searcher._verify_patents([unconfirmed, confirmed])
        self.assertFalse(unconfirmed.verified)
        self.assertTrue(confirmed.verified)
        self.assertEqual(confirmed.title, "Indexed title")
        self.assertEqual(confirmed.abstract, "")

    def test_similarity_preserves_zero_and_leaves_missing_scores_unset(self):
        patents = [search.PatentResult("US1234567", "First title"), search.PatentResult("US1234568", "Second title")]
        self.searcher._llm_similarity(ABSTRACT, patents)
        self.assertIsNone(patents[0].similarity_score)
        with patch.object(search, "OPENROUTER_API_KEY", "test"), patch.object(
            self.searcher, "_llm_call", return_value="1: 0"
        ):
            self.searcher._llm_similarity(ABSTRACT, patents)
        self.assertEqual(patents[0].similarity_score, 0)
        self.assertIsNone(patents[1].similarity_score)

    def test_browser_candidate_status_survives_filtering(self):
        candidates = GooglePatentsBrowser()._extract_patents("US1234567 US1234568", 5)
        self.assertTrue(candidates)
        self.assertFalse(any(candidate.verified for candidate in candidates))
        candidates[0].verified = True
        records = self.searcher._filter_relevant_patents(ABSTRACT, [vars(candidate) for candidate in candidates])
        self.assertEqual([record.verified for record in records], [True, False])

    def test_empty_search_has_no_patentability_metrics(self):
        with patch("prior_art_checker.EnterprisePriorArtSearch", return_value=self.searcher), patch.multiple(
            self.searcher,
            _search_browser=Mock(return_value=[]),
            _search_pqai=Mock(return_value=[]),
            _search_uspto=Mock(return_value=[]),
            _search_lens=Mock(return_value=[]),
        ):
            results = search.check_prior_art(ABSTRACT)
        self.assertEqual(results["patents_found"], [])
        self.assertIsNone(results["novelty_score"])
        self.assertIsNone(results["risk_level"])
        self.assertIsNone(results["confidence"])
        self.assertEqual(results["ipc_codes"], [])
        self.assertIn("returned no references", search.format_prior_art_report(results))

    def test_lens_returns_publication_identifiers_and_abstracts(self):
        record = {
            "lens_id": "100-234-567-890-123",
            "biblio": {
                "publication_reference": {"jurisdiction": "EP", "doc_number": "1234567", "kind": "A1"},
                "invention_title": [
                    {"lang": "de", "text": "Sensor"},
                    {"lang": "en", "text": "Irrigation sensor"},
                ],
            },
            "abstract": [{"lang": "en", "text": "A valve controlled by a sensor."}],
        }
        with patch("prior_art_multi_agent.LENS_API_KEY", "test"), patch("prior_art_multi_agent.requests.post") as post:
            post.return_value.json.return_value = {"data": [record]}
            patents = search_lens_patents("irrigation sensor")
        fields = post.call_args.kwargs["json"]["query"]["bool"]["should"]
        self.assertIn({"match": {"abstract": "irrigation sensor"}}, fields)
        self.assertEqual(patents[0]["patent_number"], "EP1234567A1")
        self.assertEqual(patents[0]["title"], "Irrigation sensor")
        self.assertEqual(patents[0]["abstract"], "A valve controlled by a sensor.")

    def test_comparison_uses_confirmed_records_and_includes_report_citations(self):
        confirmed = {"patent_number": "US1234567", "title": "Indexed Title", "verified": True}
        lead = {"patent_number": "US1234568", "title": "AI Lead", "verified": False}
        lens = {
            "patent_number": "US1234569", "title": "Lens Title", "source": "Lens.org",
            "verified": True, "link": "https://www.lens.org/lens/patent/example",
        }
        with patch("prior_art_multi_agent.search_lens_patents", return_value=[lens]) as lookup, patch(
            "prior_art_multi_agent.call_llm", return_value="Review the indexed sensor placement."
        ) as model:
            result = analyze_prior_art_with_agents(ABSTRACT, {
                "patents_found": [confirmed, lead],
                "search_terms_used": ["irrigation", "sensor"],
            })

        lookup.assert_called_once_with("irrigation sensor")
        prompt = model.call_args.args[0]
        self.assertIn(confirmed["patent_number"], prompt)
        self.assertIn(lens["patent_number"], prompt)
        self.assertNotIn(lead["patent_number"], prompt)
        report = search.format_prior_art_report({
            "patents_found": result["patents_found"], "comparison": result["full_analysis"],
        })
        self.assertIn(lens["link"], report)
        self.assertIn(result["full_analysis"], report)

    def test_comparison_skips_model_when_no_publication_is_confirmed(self):
        model = Mock()
        with patch("prior_art_multi_agent.search_lens_patents", return_value=[]), patch(
            "prior_art_multi_agent.call_llm", model
        ):
            result = analyze_prior_art_with_agents(ABSTRACT, {"patents_found": [{"verified": False}]})
        self.assertEqual(result["patents_found"], [])
        self.assertIsNone(result["novelty_score"])
        model.assert_not_called()


if __name__ == "__main__":
    unittest.main()
