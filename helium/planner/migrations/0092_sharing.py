from django.db import migrations, models

import helium.common.utils.cryptoutils


def fill_share_tokens(apps, schema_editor):
    for model_name in ('CourseGroup', 'Course'):
        model = apps.get_model('planner', model_name)
        rows = list(model.objects.filter(share_token__isnull=True).only('pk'))
        for row in rows:
            row.share_token = helium.common.utils.cryptoutils.generate_secret_token()
        model.objects.bulk_update(rows, ['share_token'], batch_size=1000)


class Migration(migrations.Migration):

    dependencies = [
        ('planner', '0091_planner_help_text'),
    ]

    operations = [
        migrations.AddField(
            model_name='coursegroup',
            name='share_enabled',
            field=models.BooleanField(db_default=False, default=False, help_text="Whether its share link can be opened and imported. Users with a `share_token` can import a copy, sanitized of sensitive data (grades, completion, priorities, notes, reminders, attachments). Off by default."),
        ),
        migrations.AddField(
            model_name='course',
            name='share_enabled',
            field=models.BooleanField(db_default=False, default=False, help_text="Whether its share link can be opened and imported. Users with a `share_token` can import a copy, sanitized of sensitive data (grades, completion, priorities, notes, reminders, attachments). Off by default."),
        ),
        migrations.AddField(
            model_name='coursegroup',
            name='share_token',
            field=models.CharField(blank=True, help_text='The token in its share link, replaced when the link is rotated.', max_length=32, null=True),
        ),
        migrations.AddField(
            model_name='course',
            name='share_token',
            field=models.CharField(blank=True, help_text='The token in its share link, replaced when the link is rotated.', max_length=32, null=True),
        ),
        migrations.RunPython(fill_share_tokens, migrations.RunPython.noop),
        migrations.AlterField(
            model_name='coursegroup',
            name='share_token',
            field=models.CharField(blank=True, default=helium.common.utils.cryptoutils.generate_secret_token, help_text='The token in its share link, replaced when the link is rotated.', max_length=32, null=True, unique=True),
        ),
        migrations.AlterField(
            model_name='course',
            name='share_token',
            field=models.CharField(blank=True, default=helium.common.utils.cryptoutils.generate_secret_token, help_text='The token in its share link, replaced when the link is rotated.', max_length=32, null=True, unique=True),
        ),
    ]
