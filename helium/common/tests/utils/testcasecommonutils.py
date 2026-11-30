from unittest import mock

from django.test import SimpleTestCase, override_settings

from helium.common.utils import commonutils

SES_HOST = 'email-smtp.us-east-1.amazonaws.com'
OTHER_HOST = 'smtp.mycollege.edu'


@override_settings(DISABLE_EMAILS=False)
@mock.patch('helium.common.utils.commonutils._get_ses_client')
class TestCaseCommonUtils(SimpleTestCase):
    @override_settings(EMAIL_HOST=SES_HOST)
    def test_sends_with_ses_for_ses_host(self, mock_ses_client):
        # THEN
        self.assertTrue(commonutils.sends_with_ses())

    @override_settings(EMAIL_HOST=OTHER_HOST)
    def test_sends_with_ses_for_other_host(self, mock_ses_client):
        # THEN
        self.assertFalse(commonutils.sends_with_ses())

    @override_settings(EMAIL_HOST=SES_HOST)
    def test_clear_ses_suppression_with_ses_host(self, mock_ses_client):
        # WHEN
        cleared = commonutils.clear_ses_suppression_if_exists('student@mycollege.edu')

        # THEN
        self.assertTrue(cleared)
        mock_ses_client.return_value.delete_suppressed_destination.assert_called_once_with(
            EmailAddress='student@mycollege.edu')

    @override_settings(EMAIL_HOST=OTHER_HOST)
    def test_clear_ses_suppression_skipped_with_other_host(self, mock_ses_client):
        # WHEN
        cleared = commonutils.clear_ses_suppression_if_exists('student@mycollege.edu')

        # THEN
        self.assertFalse(cleared)
        mock_ses_client.assert_not_called()

    @override_settings(EMAIL_HOST=SES_HOST)
    def test_add_to_ses_suppression_list_with_ses_host(self, mock_ses_client):
        # WHEN
        added = commonutils.add_to_ses_suppression_list('student@mycollege.edu')

        # THEN
        self.assertTrue(added)
        mock_ses_client.return_value.put_suppressed_destination.assert_called_once_with(
            EmailAddress='student@mycollege.edu', Reason='BOUNCE')

    @override_settings(EMAIL_HOST=OTHER_HOST)
    def test_add_to_ses_suppression_list_skipped_with_other_host(self, mock_ses_client):
        # WHEN
        added = commonutils.add_to_ses_suppression_list('student@mycollege.edu')

        # THEN
        self.assertFalse(added)
        mock_ses_client.assert_not_called()
