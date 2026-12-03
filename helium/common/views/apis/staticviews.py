from django.conf import settings
from django.http import HttpRequest, HttpResponse
from django.views import static
from django.views.generic import TemplateView


class RedocStaticView(TemplateView):
    template_name = 'redoc-static.html'


class HostAwareTemplateView(TemplateView):
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['scheme'] = self.request.scheme
        context['host'] = self.request.get_host()
        return context


class RobotsView(HostAwareTemplateView):
    template_name = 'robots.txt'
    content_type = 'text/plain'


class SitemapView(HostAwareTemplateView):
    template_name = 'sitemap.xml'
    content_type = 'application/xml'


def serve_media(request: HttpRequest, path: str) -> HttpResponse:
    """
    Serve a user-uploaded file from ``MEDIA_ROOT`` as a download, the local counterpart of
    :class:`conf.storages.S3MediaStorage`, so no file renders in the browser, whatever its type.

    No filename is set: it would be user input, and the path already ends with the original name.

    :param request: The request for the file.
    :param path: Path of the file below ``MEDIA_ROOT``.
    :return: The file response, as a sandboxed download.
    :raises Http404: If no file exists at ``path``.
    """
    response = static.serve(request, path, document_root=settings.MEDIA_ROOT)
    response['Content-Disposition'] = 'attachment'
    response['Content-Security-Policy'] = 'sandbox'
    return response
