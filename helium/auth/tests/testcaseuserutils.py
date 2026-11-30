from django.test import TestCase, override_settings

from helium.auth.tests.helpers import userhelper
from helium.auth.utils.userutils import generate_unique_username_from_email, is_admin_allowed_email


class TestCaseUserUtils(TestCase):
    def test_generate_unique_username_from_email_uses_local_part(self):
        username = generate_unique_username_from_email('Student.Name+1@example.com')
        self.assertEqual(username, 'student.name+1')

    def test_generate_unique_username_from_email_appends_counter_on_collision(self):
        userhelper.given_a_user_exists(username='student', email='existing@example.com')
        username = generate_unique_username_from_email('student@example.com')
        self.assertEqual(username, 'student1')

    def test_admin_allowed_email_for_default_domains(self):
        # THEN
        self.assertTrue(is_admin_allowed_email('staff@heliumedu.com'))
        self.assertFalse(is_admin_allowed_email('staff@mycollege.edu'))

    @override_settings(ADMIN_ALLOWED_DOMAINS=['mycollege.edu'])
    def test_admin_allowed_email_for_configured_domains(self):
        # THEN
        self.assertTrue(is_admin_allowed_email('staff@mycollege.edu'))
        self.assertFalse(is_admin_allowed_email('staff@heliumedu.com'))
