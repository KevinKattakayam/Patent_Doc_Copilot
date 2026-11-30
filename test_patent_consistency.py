"""Regression tests for local claim and figure consistency checks."""

from io import BytesIO
import unittest
from unittest.mock import patch

from export_to_pdf import create_patent_pdf
from patent_validator import PatentValidator, figure_labels, numbered_claims


class PatentConsistencyTests(unittest.TestCase):
    def test_numbered_claims_accept_wrapped_text_and_ignore_decimal_values(self):
        claims = (
            "WE CLAIM:\n\n"
            "Claim 1: A valve comprising a sensor (101a) and a channel measuring\n"
            "   1.5 mm across.\n"
            "2) The valve of claim 1.\n"
            "3. The valve of claims 1 or 2."
        )
        blocks = numbered_claims(claims)
        self.assertEqual([number for number, _ in blocks], [1, 2, 3])
        self.assertIn("1.5 mm across", blocks[0][1])
        self.assertFalse(PatentValidator.validate_claims("A sensor operates at 2.5 volts.").is_valid)
        self.assertEqual(PatentValidator.review_consistency({
            "claims": claims,
            "detailed_description": "[0001] A sensor (101A) is mounted in the valve.",
        }), [])

    def test_reports_numbering_dependencies_and_cross_section_references(self):
        sections = {
            "claims": (
                "1. A valve comprising a sensor (10).\n"
                "3. The valve of claims 1, 2, or 5 comprising a filter (12a).\n"
                "3. The valve of claim 3."
            ),
            "detailed_description": "FIGS. 1 and 4B show the sensor (10).",
            "brief_description": "Figure 1 shows the valve. Figure 2 shows the channel.",
        }
        issues = PatentValidator.review_consistency(sections, embedded_figure_count=2)
        self.assertEqual(len(issues), 6)
        self.assertTrue(any("Found 1, 3, 3" in issue for issue in issues))
        self.assertTrue(any("refers to 2, 5" in issue for issue in issues))
        self.assertTrue(any("refers to 3" in issue for issue in issues))
        self.assertTrue(any("(12A)" in issue for issue in issues))
        self.assertTrue(any("cites figures 4B" in issue for issue in issues))
        self.assertTrue(any("Figures 4B have no matching PNG sheet" in issue for issue in issues))

    def test_pdf_uses_explicit_labels_for_placeholders(self):
        brief = "Fig. 10b shows the housing. Figures 3 and 10B show the valve."
        self.assertEqual(figure_labels(brief), ["3", "10B"])
        with patch("export_to_pdf.SimpleDocTemplate") as doc, BytesIO() as output:
            create_patent_pdf({"Brief Description of the Drawings": brief}, output)
        story = doc.return_value.build.call_args.args[0]
        placeholders = [
            item.getPlainText() for item in story
            if hasattr(item, "getPlainText") and "INSERT FIGURE" in item.getPlainText()
        ]
        self.assertEqual(placeholders, [
            "[INSERT FIGURE 3 DRAWING HERE]",
            "[INSERT FIGURE 10B DRAWING HERE]",
        ])


if __name__ == "__main__":
    unittest.main()
