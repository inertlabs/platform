import logging
from functools import partial
from urllib.parse import urlencode

from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.admin import TabularInline, action
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction
from django.shortcuts import redirect
from django.urls import reverse
from redis.exceptions import RedisError
from rest_framework.exceptions import ValidationError as APIValidationError

from helium.common import enums
from helium.common.admin import admin_site, BaseModelAdmin, ObjectActionsMixin, logged_action
from helium.common.utils import redisutils, taskutils
from helium.importexport.models import ImportJob
from helium.importexport.services import importjobservice
from helium.importexport.tasks import run_import_job
from helium.planner.models import Course

logger = logging.getLogger(__name__)

_COUNT_LABELS = {
    'homework': 'Assignments',
    'events': 'Events',
    'notes': 'Notes',
    'courses': 'Classes',
    'course_groups': 'Terms',
    'resources': 'Resources',
    'reminders': 'Reminders',
}


def _format_counts(counts):
    return ', '.join(f'{label}: {counts.get(section, 0):,}' for section, label in _COUNT_LABELS.items())


class ImportJobForm(forms.ModelForm):
    class Meta:
        model = ImportJob
        fields = ('file', 'course')
        labels = {'course': 'Class'}
        help_texts = {
            'file': "A Helium backup (.json) or a calendar (.ics), or a .zip of one. Its items are added to what's "
                    "already in the account. Nothing is imported until you start it on the next page.",
            'course': "For a calendar, the class its entries are added to as assignments. Leave it empty to add them "
                      "as events.",
        }

    user = None

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.user:
            self.fields['course'].queryset = Course.objects.for_user(self.user.pk)
            for link in ('add', 'change', 'delete', 'view'):
                setattr(self.fields['course'].widget, f'can_{link}_related', False)

    def clean(self):
        cleaned_data = super().clean()
        if self.user and not self.errors:
            try:
                self.instance.file_counts = importjobservice.file_counts(
                    importjobservice.load(cleaned_data['file']), self.user, cleaned_data['course'])
            except APIValidationError as error:
                raise ValidationError(importjobservice.error_messages(error.detail))
        return cleaned_data


@logged_action
@action(description='Start import')
def start_import(modeladmin, request, queryset):
    job = queryset.get()

    if importjobservice.has_active_job(job.user_id):
        modeladmin.message_user(request, 'An import for this user is already queued or running.', messages.ERROR)
    elif importjobservice.queue(job.pk):
        transaction.on_commit(partial(_dispatch_import, modeladmin, request, job.pk))


def _dispatch_import(modeladmin, request, job_id):
    if taskutils.safe_apply_async(run_import_job, args=(job_id,), priority=settings.CELERY_PRIORITY_LOW) is None:
        importjobservice.unqueue(job_id)
        modeladmin.message_user(request, "The import couldn't be queued. Try again in a moment.", messages.ERROR)
        return

    modeladmin.message_user(request, 'The import is queued. Refresh this page to see when it finishes.')


class ImportJobAdmin(ObjectActionsMixin, BaseModelAdmin):
    """
    An import's pages, reached from its user's page.
    """
    form = ImportJobForm
    change_form_template = 'admin/import_job_change_form.html'
    object_actions = [(start_import, 'Start import')]

    def has_module_permission(self, request):
        return False

    def get_form(self, request, obj=None, change=False, **kwargs):
        form = super().get_form(request, obj, change, **kwargs)
        form.user = None if change else self._get_import_user(request)
        return form

    def get_fields(self, request, obj=None):
        if obj is None:
            return 'file', 'course'

        fields = ('status', 'get_file_counts')
        if obj.course:
            fields += ('get_course',)
        if obj.status == enums.IMPORT_JOB_READY:
            fields += ('get_account_counts', 'get_waiting_tasks', 'get_before_starting')
        else:
            fields += ('started_at', 'finished_at')
        if obj.status == enums.IMPORT_JOB_FINISHED:
            fields += ('get_imported_counts',)
        if obj.status == enums.IMPORT_JOB_FAILED:
            fields += ('error',)
        return fields + ('created_by', 'created_at')

    def get_readonly_fields(self, request, obj=None):
        return self.get_fields(request, obj) if obj else ()

    def save_model(self, request, obj, form, change):
        if not change:
            obj.user = form.user
            obj.created_by = request.user
            super().save_model(request, obj, form, change)

    def add_view(self, request, form_url='', extra_context=None):
        user = self._get_import_user(request)
        if user is None:
            return redirect('admin:helium_auth_user_changelist')

        return super().add_view(request, form_url, {**(extra_context or {}), 'title': 'Import', 'import_user': user,
                                                    'show_save_and_continue': False})

    def response_add(self, request, obj, post_url_continue=None):
        return redirect('admin:importexport_importjob_change', obj.pk)

    def change_view(self, request, object_id, form_url='', extra_context=None):
        job = self.get_object(request, object_id)
        return super().change_view(request, object_id, form_url,
                                   {**(extra_context or {}), 'title': 'Import', 'subtitle': None,
                                    'import_user': job.user if job else None})

    def changelist_view(self, request, extra_context=None):
        return redirect('admin:helium_auth_user_changelist')

    @staticmethod
    def _get_import_user(request):
        user_id = request.GET.get('user', '')
        return get_user_model().objects.filter(pk=user_id).first() if user_id.isdigit() else None

    def get_object_actions(self, request, object_id):
        ready = ImportJob.objects.filter(pk=object_id, status=enums.IMPORT_JOB_READY).exists()
        return self.object_actions if ready else ()

    def get_course(self, obj):
        return obj.course.title

    get_course.short_description = 'Into the class'

    def get_file_counts(self, obj):
        return _format_counts(obj.file_counts)

    get_file_counts.short_description = 'In the file'

    def get_account_counts(self, obj):
        return _format_counts(importjobservice.account_counts(obj.user_id))

    get_account_counts.short_description = 'Already in the account'

    def get_imported_counts(self, obj):
        return _format_counts(obj.imported_counts)

    get_imported_counts.short_description = 'Imported'

    def get_waiting_tasks(self, obj):
        try:
            return f'{sum(redisutils.get_celery_queue_depths().values()):,}'
        except RedisError:
            logger.warning('The task queue could not be read.', exc_info=True)
            return 'Unknown'

    get_waiting_tasks.short_description = 'Tasks waiting'

    def get_before_starting(self, obj):
        return ("A large import can take several minutes. Add a worker first, and don't deploy while it runs: that "
                "stops the import, and nothing is imported.")

    get_before_starting.short_description = 'Before starting'


class UserImportJobInline(TabularInline):
    model = ImportJob
    fk_name = 'user'
    extra = 0
    can_delete = False
    show_change_link = True
    fields = ('status', 'created_by', 'created_at', 'started_at', 'finished_at')
    readonly_fields = fields

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@action(description='Import')
def import_for_user(modeladmin, request, queryset):
    return redirect(f"{reverse('admin:importexport_importjob_add')}?{urlencode({'user': queryset.get().pk})}")


admin_site.register(ImportJob, ImportJobAdmin)
