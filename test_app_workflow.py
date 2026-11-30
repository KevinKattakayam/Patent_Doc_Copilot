"""Local regression checks for the Streamlit drafting and export workflow."""

from contextlib import ExitStack
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile

from streamlit.testing.v1 import AppTest

from export_to_pdf import create_patent_docx, create_patent_pdf


RAW_ABSTRACT = "A monitoring system comprising a moisture sensor and an irrigation valve."
ENHANCED_ABSTRACT = "A moisture sensor signals the irrigation valve when the reading drops below <threshold>."
TITLE = "Moisture Monitoring System with Automatic Irrigation Control"
CLAIMS = "WE CLAIM:\n\n1. A monitoring system comprising a sensor and a valve.\n\n2. The system of claim 1 including a radio."
APP_PATH = Path(__file__).with_name("app.py")


class DraftWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("requests.sessions.Session.request", side_effect=AssertionError("Unexpected network request")))

    def run_app(self, app, action=None):
        if action is not None:
            action()
        app.run(timeout=45)
        self.assertFalse(list(app.exception))

    def button(self, app, label):
        return next(button for button in app.button if button.label == label)

    def enter_abstract(self, app, abstract=RAW_ABSTRACT):
        self.run_app(app, lambda: app.text_area(key="raw_abstract").set_value(abstract))

    def test_generation_uses_current_abstract_and_claims_context(self):
        app = AppTest.from_file(str(APP_PATH))
        self.run_app(app)
        self.enter_abstract(app)
        notes = "Figure 1 shows the moisture sensor (10) and valve (20)."
        self.run_app(app, lambda: app.text_area(key="drawing_summary").set_value(notes))

        with ExitStack() as mocks:
            enhance = mocks.enter_context(patch("enhance_abstract.enhance_abstract", return_value={
                "status": "success", "enhanced_abstract": ENHANCED_ABSTRACT,
            }))
            registry = {"components": {"sensor": 10, "valve": 20}}
            create_registry = mocks.enter_context(patch("component_registry.create_unified_registry"))
            create_registry.return_value.to_dict.return_value = registry
            mocks.enter_context(patch("generate_title.generate_title_from_abstract", return_value={"title": TITLE}))
            generate_claims = mocks.enter_context(patch("generate_claims.generate_claims_from_abstract", return_value=CLAIMS))
            mocks.enter_context(patch("generate_summary.summarize_abstract", return_value="Summary"))
            mocks.enter_context(patch("generate_field_of_invention.generate_field_of_invention", return_value={"text": "Irrigation"}))
            mocks.enter_context(patch("generate_background.generate_background_locally", return_value={"text": "Background"}))
            mocks.enter_context(patch("generate_objects.generate_objects_of_invention", return_value={"text": "Objects"}))
            brief = mocks.enter_context(patch("generate_brief_description.generate_brief_description", return_value={"text": notes}))
            industrial = mocks.enter_context(patch("generate_industrial_applicability.generate_industrial_applicability", return_value={"text": "Agriculture"}))
            detailed = mocks.enter_context(patch("generate_detailed_description.generate_detailed_description", return_value={"text": "A detailed technical description."}))

            self.run_app(app, self.button(app, "✨ Enhance to IPO Format").click)
            enhance.assert_called_once_with(RAW_ABSTRACT)
            self.run_app(app, self.button(app, "⚡ Generate ALL Patent Sections").click)

        create_registry.assert_called_once_with(ENHANCED_ABSTRACT, notes)
        generate_claims.assert_called_once_with(ENHANCED_ABSTRACT, component_registry=registry)
        brief.assert_called_once_with(ENHANCED_ABSTRACT, figure_descriptions=notes)
        industrial.assert_called_once_with(ENHANCED_ABSTRACT, field_of_invention="Irrigation")
        self.assertEqual(detailed.call_args.kwargs["claims"], CLAIMS)
        self.assertEqual(detailed.call_args.kwargs["component_registry"], registry)
        self.assertIn("All nine draft sections generated.", " ".join(message.value for message in app.success))

        verify = Mock(return_value="Review report")
        with patch.dict("sys.modules", {"patent_verifier": SimpleNamespace(verify_patent_5_sections=verify)}):
            self.run_app(app, self.button(app, "✅ Run 5-Agent Verification").click)
            self.assertEqual(verify.call_args.args[0]["abstract"], ENHANCED_ABSTRACT)

        self.run_app(app, self.button(app, "Generate PDF").click)
        self.assertTrue(app.session_state.export_files[1]["PDF"].startswith(b"%PDF"))
        self.run_app(app, self.button(app, "Generate DOCX").click)
        with ZipFile(BytesIO(app.session_state.export_files[1]["DOCX"])) as docx:
            body = docx.read("word/document.xml")
        self.assertIn(b"&lt;threshold&gt;", body)
        self.assertEqual(body.count(b"WE CLAIM:"), 1)
        self.assertEqual(len(app.get("download_button")), 2)

        self.enter_abstract(app, "A different invention description for a new draft.")
        self.assertEqual(app.session_state.title, "")
        self.assertEqual(app.session_state.claims, "")
        self.assertEqual(app.session_state.export_files[1], {})
        self.assertEqual(len(app.get("download_button")), 0)

    def test_drawings_belong_to_the_session_and_form_downloads_persist(self):
        app = AppTest.from_file(str(APP_PATH))
        other = AppTest.from_file(str(APP_PATH))
        for session in (app, other):
            self.run_app(session)
            self.enter_abstract(session)

        with patch("programmatic_diagram_generator.llm_generate", return_value="Moisture Sensor\nIrrigation Valve\nRadio Antenna"):
            for session in (app, other):
                self.run_app(session, self.button(session, "📐 Generate PNG Diagrams").click)

        paths = list(app.session_state.programmatic_diagrams.values())
        other_paths = list(other.session_state.programmatic_diagrams.values())
        self.assertTrue(paths)
        self.assertTrue(all(Path(path).is_file() for path in paths + other_paths))
        self.assertTrue(set(paths).isdisjoint(other_paths))
        self.addCleanup(app.session_state.drawing_workspace.cleanup)

        self.run_app(app, self.button(app, "Generate DOCX").click)
        with ZipFile(BytesIO(app.session_state.export_files[1]["DOCX"])) as docx:
            media = [name for name in docx.namelist() if name.startswith("word/media/")]
        self.assertEqual(len(media), len(paths))
        self.run_app(other, self.button(other, "🔄 Reset All").click)
        self.assertFalse(any(Path(path).exists() for path in other_paths))
        self.assertTrue(all(Path(path).is_file() for path in paths))

        app.session_state.title = TITLE
        app.text_input(key="applicant_name").set_value("Example Applicant")
        app.text_area(key="applicant_address").set_value("Example Street, Coimbatore")
        self.run_app(app)
        self.run_app(app, self.button(app, "Generate IPO Form Templates").click)
        self.run_app(app)
        forms = app.session_state.filing_forms[1]
        self.assertEqual(set(forms), {"form_1", "form_3", "form_5"})
        self.assertTrue(all("EXAMPLE APPLICANT" in form.upper() for form in forms.values()))
        self.assertEqual(app.session_state.export_files[1], {})
        self.assertEqual(len(app.get("download_button")), len(paths) + 3)

    def test_exporters_keep_support_for_file_and_stream_outputs(self):
        sections = {"Title": TITLE, "Abstract": ENHANCED_ABSTRACT, "Claims": CLAIMS}
        with TemporaryDirectory() as directory:
            for exporter, prefix in ((create_patent_pdf, b"%PDF"), (create_patent_docx, b"PK")):
                with self.subTest(exporter=exporter.__name__), BytesIO() as output:
                    self.assertIs(exporter(sections, output, applicant_name="Example <Applicant>"), output)
                    self.assertTrue(output.getvalue().startswith(prefix))
                    path = Path(directory, exporter.__name__)
                    self.assertEqual(exporter(sections, str(path)), str(path))
                    self.assertTrue(path.read_bytes().startswith(prefix))

    def test_prior_art_results_link_to_publications(self):
        app = AppTest.from_file(str(APP_PATH))
        self.run_app(app)
        self.enter_abstract(app)
        publication = "https://patents.google.com/patent/US1234567"
        results = {
            "patents_found": [
                {"patent_number": "US1234567", "url": publication, "verified": True, "similarity_score": 0},
                {"patent_number": "US1234568", "verified": False},
            ],
            "search_terms_used": ["sensor", '"valve"'],
        }
        with patch("prior_art_checker.check_prior_art", return_value=results) as search:
            self.run_app(app, self.button(app, "🔍 Quick Search (API)").click)
            comparison = {
                "patents_found": results["patents_found"][:1],
                "full_analysis": "Review the sensor placement in US1234567.",
            }
            with patch("prior_art_multi_agent.analyze_prior_art_with_agents", return_value=comparison):
                self.run_app(app, self.button(app, "Compare Publications").click)
            search.assert_called_once_with(RAW_ABSTRACT)

        self.assertTrue(any(publication in entry.value for entry in app.markdown))
        self.assertTrue(any("q=sensor+%22valve%22" in entry.value for entry in app.markdown))
        self.assertTrue(any("0% text similarity" in entry.label for entry in app.expander))
        self.assertTrue(any("Unconfirmed lead" in entry.label for entry in app.expander))
        self.assertTrue(any(comparison["full_analysis"] == entry.value for entry in app.markdown))
        self.assertEqual(len(app.get("download_button")), 1)

    def test_editor_saves_sections_and_refreshes_downloads(self):
        app = AppTest.from_file(str(APP_PATH))
        self.run_app(app)
        self.enter_abstract(app)
        app.session_state.title = TITLE
        app.session_state.claims = CLAIMS
        self.run_app(app)
        self.run_app(app, self.button(app, "Generate DOCX").click)
        self.assertIn("DOCX", app.session_state.export_files[1])

        edited_title = "Edited Moisture Monitoring System"
        app.text_area(key="section_editor_text").set_value(edited_title)
        self.run_app(app, self.button(app, "Save Section").click)
        self.assertEqual(app.session_state.title, edited_title)
        self.assertEqual(app.session_state.export_files[1], {})

        self.run_app(app, lambda: app.selectbox(key="section_editor_selection").set_value("claims"))
        self.assertEqual(app.text_area(key="section_editor_text").value, CLAIMS)
        revised_claims = "1. A monitoring system comprising a capacitive moisture sensor."
        app.text_area(key="section_editor_text").set_value(revised_claims)
        self.run_app(app, self.button(app, "Save Section").click)
        self.run_app(app, self.button(app, "Generate DOCX").click)
        with ZipFile(BytesIO(app.session_state.export_files[1]["DOCX"])) as document:
            body = document.read("word/document.xml")
        self.assertIn(edited_title.upper().encode(), body)
        self.assertIn(revised_claims.encode(), body)

    def test_consistency_review_updates_after_saving_claims(self):
        app = AppTest.from_file(str(APP_PATH))
        self.run_app(app)
        self.enter_abstract(app)
        app.session_state.claims = "1. A system comprising a sensor (10).\n2. The system of claim 8."
        app.session_state.detailed_description = "The system comprises the sensor (10)."
        self.run_app(app)
        self.assertTrue(any("Claim 2 refers to 8" in message.value for message in app.warning))

        self.run_app(app, lambda: app.selectbox(key="section_editor_selection").set_value("claims"))
        edited = "1. A system comprising a sensor (10).\n2. The system of claim 1."
        app.text_area(key="section_editor_text").set_value(edited)
        self.run_app(app, self.button(app, "Save Section").click)
        self.assertFalse(any("Claim 2 refers to 8" in message.value for message in app.warning))
        self.assertTrue(any("No issues found by these checks" in message.value for message in app.markdown))


if __name__ == "__main__":
    unittest.main()
