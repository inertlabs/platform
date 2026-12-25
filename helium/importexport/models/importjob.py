import os
import uuid

from django.conf import settings
from django.db import models

from helium.common import enums
from helium.common.models.base import BaseModel


def get_path_for_import_job(instance, filename):
    return os.path.join('imports', str(instance.user_id), uuid.uuid4().hex, filename)


class ImportJob(BaseModel):
    """
    A backup or calendar imported in the background. Its file is deleted once the import ends.
    """
    user = models.ForeignKey(settings.AUTH_USER_MODEL, related_name='import_jobs', on_delete=models.CASCADE)

    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, related_name='+', blank=True, null=True,
                                   on_delete=models.SET_NULL)

    file = models.FileField(upload_to=get_path_for_import_job)

    course = models.ForeignKey('planner.Course', related_name='+', blank=True, null=True, on_delete=models.SET_NULL)

    status = models.PositiveIntegerField(choices=enums.IMPORT_JOB_STATUS_CHOICES, default=enums.IMPORT_JOB_READY,
                                         db_index=True)

    file_counts = models.JSONField(default=dict)

    imported_counts = models.JSONField(blank=True, null=True)

    error = models.TextField(blank=True)

    started_at = models.DateTimeField(blank=True, null=True)

    finished_at = models.DateTimeField(blank=True, null=True)

    class Meta:
        verbose_name = 'import'
        ordering = ('-created_at',)

    def __str__(self):  # pragma: no cover
        return f'Import {self.pk} ({self.user.email})'

    def get_user(self):
        return self.user
