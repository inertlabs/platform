from django.urls import path

from helium.importexport.views.apis.exportviews import ExportResourceView
from helium.importexport.views.apis.importviews import ImportResourceView
from helium.importexport.views.apis.sharelinkviews import SharedScheduleView

urlpatterns = [
    # Import/Export URLs
    path('importexport/import/', ImportResourceView.as_view({'post': 'import_data'}),
         name='importexport_import'),
    path('importexport/import/ics/', ImportResourceView.as_view({'post': 'import_ics_data'}),
         name='importexport_import_ics'),
    path('importexport/export/', ExportResourceView.as_view({'get': 'export_data'}),
         name='importexport_export'),
    path('importexport/export/ics/', ExportResourceView.as_view({'get': 'export_ics_data'}),
         name='importexport_export_ics'),
    path('importexport/export/shared/', ExportResourceView.as_view({'get': 'export_shared_data'}),
         name='importexport_export_shared'),

    # Shared schedules
    path('importexport/share/<str:share_token>/', SharedScheduleView.as_view({'get': 'preview'}),
         name='importexport_share_detail'),
    path('importexport/share/<str:share_token>/import/', SharedScheduleView.as_view({'post': 'import_shared'}),
         name='importexport_share_import'),

    path('importexport/import/exampleschedule/', ImportResourceView.as_view({'post': 'import_exampleschedule'}),
         name='importexport_import_exampleschedule'),
]
