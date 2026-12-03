from django.test import RequestFactory, TestCase

from helium.common.tests.helpers import mediahelper
from helium.common.views.apis.staticviews import serve_media


class TestCaseStaticViews(TestCase):
    def tearDown(self):
        mediahelper.cleanup_media_files()

    def test_media_with_browser_executable_type_served_as_download(self):
        # GIVEN
        names = [
            mediahelper.given_media_file_exists('attachments/xss.xht', b'<html><script>alert(1)</script></html>'),
            mediahelper.given_media_file_exists('attachments/xss.html', b'<script>alert(1)</script>'),
            mediahelper.given_media_file_exists('attachments/xss.svg', b'<svg><script>alert(1)</script></svg>'),
        ]

        # WHEN
        responses = [serve_media(RequestFactory().get(f'/media/{name}'), name) for name in names]

        # THEN
        for name, response in zip(names, responses):
            self.assertEqual(response.status_code, 200, name)
            self.assertEqual(response['Content-Disposition'], 'attachment', name)
            self.assertEqual(response['Content-Security-Policy'], 'sandbox', name)
