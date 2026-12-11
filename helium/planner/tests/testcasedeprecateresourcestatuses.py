import importlib

from django.apps import apps
from django.test import TestCase

from helium.auth.tests.helpers import userhelper
from helium.common import enums
from helium.planner.tests.helpers import resourcegrouphelper, resourcehelper

migration = importlib.import_module('helium.planner.migrations.0097_deprecate_resource_statuses')


class TestCaseDeprecateResourceStatuses(TestCase):
    def test_rewrites_deprecated_statuses_to_their_replacements(self):
        # GIVEN
        user = userhelper.given_a_user_exists()
        resource_group = resourcegrouphelper.given_resource_group_exists(user)
        shipped = resourcehelper.given_resource_exists(resource_group, status=enums.SHIPPED)
        received = resourcehelper.given_resource_exists(resource_group, status=enums.RECEIVED)
        rented = resourcehelper.given_resource_exists(resource_group, status=enums.RENTED)

        # WHEN
        migration.rewrite_deprecated_statuses(apps, None)

        # THEN
        shipped.refresh_from_db()
        received.refresh_from_db()
        rented.refresh_from_db()
        self.assertEqual(shipped.status, enums.ORDERED)
        self.assertEqual(received.status, enums.OWNED)
        self.assertEqual(rented.status, enums.RENTED)
