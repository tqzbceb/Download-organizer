import os
import tempfile
import unittest

from download_organizer.core.api_server import ApiRequestHandler


class ApiSecurityTests(unittest.TestCase):
    def setUp(self):
        self.old_download_dir = ApiRequestHandler.download_dir
        self.old_browser_dirs = ApiRequestHandler.browser_dirs

    def tearDown(self):
        ApiRequestHandler.download_dir = self.old_download_dir
        ApiRequestHandler.browser_dirs = self.old_browser_dirs

    def test_rejects_web_page_origins(self):
        self.assertFalse(ApiRequestHandler._is_allowed_origin("https://example.com"))

    def test_allows_extension_origins(self):
        self.assertTrue(ApiRequestHandler._is_allowed_origin("chrome-extension://abcdef"))

    def test_resolves_only_files_inside_download_roots(self):
        with tempfile.TemporaryDirectory() as downloads, tempfile.TemporaryDirectory() as outside:
            inside_file = os.path.join(downloads, "Documents", "report.pdf")
            outside_file = os.path.join(outside, "secret.txt")
            os.makedirs(os.path.dirname(inside_file), exist_ok=True)
            with open(inside_file, "w", encoding="utf-8") as f:
                f.write("ok")
            with open(outside_file, "w", encoding="utf-8") as f:
                f.write("private")

            ApiRequestHandler.download_dir = downloads
            ApiRequestHandler.browser_dirs = {}

            self.assertEqual(
                os.path.normcase(ApiRequestHandler._resolve_allowed_file(inside_file)),
                os.path.normcase(inside_file),
            )
            self.assertIsNone(ApiRequestHandler._resolve_allowed_file(outside_file))


if __name__ == "__main__":
    unittest.main()
