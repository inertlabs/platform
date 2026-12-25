import logging

from celery.schedules import crontab
from django.conf import settings
from django.contrib.auth import get_user_model
from django.utils import timezone

from conf.celery import app
from helium.common import enums
from helium.common.periodic import register_periodic
from helium.common.utils import metricutils
from helium.importexport.services import examplescheduleguardservice, examplescheduleimportservice, importjobservice

logger = logging.getLogger(__name__)


@app.task(bind=True)
def import_example_schedule(self, user_id, example_schedule=True):
    UserModel = get_user_model()

    published_at_ms = metricutils.get_published_at_ms(self)
    metrics = metricutils.task_start("user.import.schedule.example", priority="high", published_at_ms=published_at_ms)
    if settings.SENTRY_ENABLED:
        import sentry_sdk
        sentry_sdk.set_user({"id": user_id})

    user = None
    try:
        user = UserModel.objects.get(pk=user_id)

        if example_schedule:
            # Lives here, not in the service: a task owns its process, a request does not
            with examplescheduleimportservice.suppress_post_save_signals():
                examplescheduleimportservice.import_example_schedule(user)

        user.settings.setup_state = enums.SETUP_COMPLETE
        user.settings.save(update_fields=['setup_state', 'updated_at'])

        if published_at_ms is not None:
            metricutils.timing("user.setup.total_duration",
                               int(timezone.now().timestamp() * 1000) - published_at_ms)

        value = 1
    except UserModel.DoesNotExist:
        logger.info(f'User {user_id} does not exist. Nothing to do.')

        value = 0

    metricutils.task_stop(metrics, user=user, value=value)


@app.task(bind=True)
def adopt_stale_example_schedules(self):
    published_at_ms = metricutils.get_published_at_ms(self)
    metrics = metricutils.task_start("user.exampleschedule.adopt", priority="low", published_at_ms=published_at_ms)

    adopted = examplescheduleguardservice.adopt_stale()

    metricutils.task_stop(metrics, value=adopted)

    return {'adopted': adopted}


@app.task(bind=True, soft_time_limit=settings.IMPORT_JOB_TASK_TIME_LIMIT,
          time_limit=settings.IMPORT_JOB_TASK_TIME_LIMIT + 60)
def run_import_job(self, job_id):
    published_at_ms = metricutils.get_published_at_ms(self)
    metrics = metricutils.task_start("user.import.job", priority="low", published_at_ms=published_at_ms)

    job = importjobservice.run(job_id)

    metricutils.task_stop(metrics, user=job.user if job else None,
                          value=1 if job and job.status == enums.IMPORT_JOB_FINISHED else 0)

    return {
        'user_id': job.user_id,
        'status': job.get_status_display(),
        'imported': job.imported_counts,
    } if job else None


@app.task(bind=True)
def sweep_import_jobs(self):
    published_at_ms = metricutils.get_published_at_ms(self)
    metrics = metricutils.task_start("user.import.job.sweep", priority="low", published_at_ms=published_at_ms)

    failed = importjobservice.sweep()

    metricutils.task_stop(metrics, value=failed)

    return {'failed': failed}


register_periodic(adopt_stale_example_schedules, crontab(hour=5, minute=0),
                  priority=settings.CELERY_PRIORITY_LOW,
                  description="Adopt example schedules older than the adoption age")
register_periodic(sweep_import_jobs, 60 * 60,
                  priority=settings.CELERY_PRIORITY_LOW,
                  description="Fail stopped imports and delete unstarted ones")
