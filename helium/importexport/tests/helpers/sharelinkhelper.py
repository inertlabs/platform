from urllib.parse import urlencode

from django.urls import reverse


def given_sharing(scope, share_enabled=True):
    type(scope).objects.filter(pk=scope.pk).update(share_enabled=share_enabled)
    scope.refresh_from_db()

    return scope


def post_import_share(client, share_token, **query):
    url = reverse('importexport_share_import', kwargs={'share_token': share_token})
    if query:
        url = f'{url}?{urlencode(query)}'

    return client.post(url)
