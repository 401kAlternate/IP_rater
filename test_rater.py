import io
import json
import unittest
from wsgiref.util import setup_testing_defaults

import fitz
from docx import Document

from app import application
from rater import WEIGHTS, extract, rate


class RaterTest(unittest.TestCase):
    def setUp(self):
        self.payload = {
            "text": "A backtesting calculator measures how much lead time a market signal gives.",
            "asset": "Calculator", "buyer": "consultants", "job": "validate a signal",
            "rights": "Original", "ratings": dict.fromkeys(WEIGHTS, 3),
        }

    def test_document_only_has_no_price(self):
        result = rate(self.payload)
        self.assertEqual(result["score"], 60)
        self.assertEqual(result["confidence"], "Insufficient")
        self.assertIsNone(result["anchor"])

    def test_paid_prices_drive_scenario(self):
        self.payload.update(evidence=[
            {"kind": "Comparable asking price", "amount": 50000, "source": "listing"},
            {"kind": "Paid sale or pilot", "amount": 12000, "source": "pilot A"},
            {"kind": "Paid sale or pilot", "amount": 18000, "source": "pilot B"},
        ], sales=3, cost=4000, testPrice=16000)
        result = rate(self.payload)
        self.assertEqual(result["bounds"], [12000, 18000])
        self.assertEqual(result["anchor"], 15000)
        self.assertEqual(result["scenario"]["revenue"], 48000)
        self.assertEqual(result["scenario"]["contribution"], 36000)

    def test_unclear_rights_change_recommended_action(self):
        self.payload["rights"] = "Third-party material"
        self.assertIn("permission", rate(self.payload)["action"])

    def test_pdf_page_reference_and_blank_page(self):
        with fitz.open() as pdf:
            pdf.new_page().insert_text((30, 30), self.payload["text"])
            pdf.new_page()
            result = extract("pdf", pdf.write())
        self.assertIn("[Page 1]", result["text"])
        self.assertIn("text: 2", result["warnings"][0])

    def test_word_table_and_paragraph(self):
        doc = Document()
        doc.add_paragraph(self.payload["text"])
        doc.add_table(rows=1, cols=1).cell(0, 0).text = "Workflow evidence"
        buffer = io.BytesIO()
        doc.save(buffer)
        self.assertIn("[Block 2]\nWorkflow evidence", extract("docx", buffer.getvalue())["text"])

    def test_rate_http_endpoint(self):
        body = json.dumps(self.payload).encode()
        environ = {}
        setup_testing_defaults(environ)
        environ.update(PATH_INFO="/rate", REQUEST_METHOD="POST",
                       CONTENT_LENGTH=str(len(body)))
        environ["wsgi.input"] = io.BytesIO(body)
        statuses = []
        output = application(environ, lambda status, headers: statuses.append(status))
        self.assertEqual(statuses, ["200 OK"])
        self.assertEqual(json.loads(b"".join(output))["asset"]["type"], "Calculator")


class AutoFillTest(unittest.TestCase):
    def test_discover_extracts_commercial_fields(self):
        text = """Offer worksheet
Buyer: Operations consultants
Buyer task: Audit onboarding
Usage rights: Original
Currency: INR
Test price: ₹15,000
Expected sales: 3
Variable cost per sale: ₹4,000
Paid pilot: ₹12,000 invoice 42
Comparable price: USD 200 foreign listing
"""
        body = json.dumps({"text": text}).encode()
        environ = {}
        setup_testing_defaults(environ)
        environ.update(PATH_INFO="/discover", REQUEST_METHOD="POST",
                       CONTENT_LENGTH=str(len(body)))
        environ["wsgi.input"] = io.BytesIO(body)
        statuses = []
        output = application(environ, lambda status, headers: statuses.append(status))
        self.assertEqual(statuses, ["200 OK"])
        draft = json.loads(b"".join(output))[0]["suggested"]
        self.assertEqual((draft["buyer"], draft["job"]), ("Operations consultants", "Audit onboarding"))
        self.assertEqual((draft["testPrice"], draft["sales"], draft["cost"]), (15000, 3, 4000))
        self.assertEqual(len(draft["evidence"]), 1)
        self.assertEqual(draft["ratings"]["Demand evidence"], 3)

    def test_sample_sentence_identifies_job_without_fabricating_evidence(self):
        from autofill import suggest
        result = suggest("Duplicate this worksheet for each offer, workflow, or decision rule you want to stress-test.", "Template")
        self.assertIn("stress-test", result["job"])
        self.assertTrue(result["buyer"])
        self.assertEqual(result["rights"], "Unclear")
        self.assertGreater(result["testPrice"], 0)
        self.assertEqual(result["pricing"]["basis"], "General test-price band")
        self.assertEqual(result["evidence"], [])

    def test_multi_asset_prices_use_own_offer_and_scoped_evidence(self):
        from autofill import suggest
        text = ("A workflow and reusable template help operators to improve onboarding.\n"
                "Test price: ₹50,000\nTemplate | Test price: ₹999\n")
        template = suggest(text, "Template", single_offer=False)
        workflow = suggest(text, "Workflow", single_offer=False)
        self.assertEqual(template["testPrice"], 999)
        self.assertEqual(template["pricing"]["basis"], "Stated in document")
        self.assertEqual(workflow["pricing"]["basis"], "General test-price band")
        self.assertGreater(workflow["testPrice"], template["testPrice"])

    def test_timing_backtesting_matches_tool_56_and_prices_the_offer(self):
        from autofill import suggest
        from catalogue import index
        self.assertEqual([entry[0] for entry in index()], list(range(1, 151)))
        draft = suggest("Timing Backtesting Lab. A calculator that tests market-entry windows.", "Calculator")
        self.assertEqual(draft["benchmark"]["number"], 56)
        self.assertEqual(draft["pricing"]["basis"], "Catalogue-based test-price band")
        self.assertEqual(draft["pricing"]["range"], [6250, 25000])

    def test_catalogue_never_overrides_document_price(self):
        from autofill import suggest
        draft = suggest("Timing Backtesting Lab. A calculator for market-entry windows.\nTest price: ₹15,000", "Calculator")
        self.assertEqual(draft["benchmark"]["number"], 56)
        self.assertEqual(draft["testPrice"], 15000)
        self.assertEqual(draft["pricing"]["basis"], "Stated in document")

    def test_scenario_fills_independently_and_preserves_document_zero(self):
        from autofill import suggest
        draft = suggest("A reusable workflow for a service.\nVariable cost per sale: ₹0", "Workflow")
        self.assertEqual(draft["sales"], 1)
        self.assertEqual(draft["cost"], 0)
        self.assertEqual(draft["assumptions"]["sales"], "30-day test target")
        self.assertEqual(draft["assumptions"]["cost"], "Stated in document")

    def test_catalogue_offer_autofills_variable_cost(self):
        from autofill import suggest
        draft = suggest("Timing Backtesting Lab. A calculator for market-entry windows.", "Calculator")
        self.assertEqual(draft["benchmark"]["number"], 56)
        self.assertEqual(draft["sales"], 2)
        self.assertEqual(draft["cost"], round(draft["testPrice"] * 0.40, 2))
