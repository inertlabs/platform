from django.core.files.base import ContentFile
from django.core.files.storage import default_storage

stored_names = []


def given_media_file_exists(name, content):
    global stored_names

    stored_name = default_storage.save(name, ContentFile(content))

    stored_names.append(stored_name)

    return stored_name


def cleanup_media_files():
    global stored_names

    for stored_name in stored_names:
        default_storage.delete(stored_name)

    stored_names = []
