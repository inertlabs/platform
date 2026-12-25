from django.db.models.signals import post_delete
from django.dispatch import receiver

from helium.importexport.models import ImportJob


@receiver(post_delete, sender=ImportJob)
def delete_import_job_file(sender, instance, **kwargs):
    if instance.file:
        instance.file.delete(False)
