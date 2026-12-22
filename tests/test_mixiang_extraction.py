import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from archive_mixiang_email import extract_api_report, build_share_api_candidates


class ShareApiCandidateTests(unittest.TestCase):
    def test_builds_ordered_parameter_and_route_matrix(self):
        candidates = build_share_api_candidates("test-share-id")
        self.assertEqual(len(candidates), 32)
        # The first four routes use key; the next four use shareId.
        self.assertIn("key=test-share-id", candidates[0][1])
        self.assertIn("product=mx", candidates[0][1])
        self.assertIn("/api/assistant/write/share?", candidates[0][1])
        self.assertIn("shareId=test-share-id", candidates[8][1])
        self.assertEqual(candidates[0][0], "miaoxiang-to-c.eastmoney.com")

    def test_rejects_empty_share_id(self):
        with self.assertRaises(ValueError):
            build_share_api_candidates("")


class ExtractApiReportTests(unittest.TestCase):
    def test_extracts_nested_markdown_and_title(self):
        body = "# Daily report\n\n" + ("Market analysis paragraph. " * 20)
        payload = {"code": 0, "data": {"report": {"title": "Daily", "markdown": body}}}
        title, extracted = extract_api_report(payload)
        self.assertEqual(title, "Daily")
        self.assertEqual(extracted, body.strip())

    def test_extracts_content_from_list_envelope(self):
        body = "A sufficiently long report body. " * 15
        payload = {"data": [{"content": body}]}
        title, extracted = extract_api_report(payload)
        self.assertEqual(title, "妙想 Work 报告")
        self.assertEqual(extracted, body.strip())

    def test_rejects_error_payload_without_report(self):
        with self.assertRaisesRegex(RuntimeError, "best_candidate_chars"):
            extract_api_report({"code": -2, "status": -1, "message": "invalid share"})

    def test_prefers_longest_report_candidate(self):
        short = "short " * 60
        long = "long report " * 80
        payload = {"data": {"content": short, "result": {"markdown": long}}}
        _, extracted = extract_api_report(payload)
        self.assertEqual(extracted, long.strip())


if __name__ == "__main__":
    unittest.main()
