from django.urls import path
from . import views

urlpatterns = [
    path('',            views.admin_dashboard, name='admin_dashboard'),
    path('entry/',      views.entry,           name='entry'),
    path('exit/',       views.exit_vehicle,    name='exit_vehicle'),
    path('live/',       views.live,            name='live'),
    path('history/',    views.history,         name='history'),
    path('analytics/',  views.analytics_view,  name='analytics'),
    path('api/slots/',  views.api_slots,       name='api_slots'),
]
