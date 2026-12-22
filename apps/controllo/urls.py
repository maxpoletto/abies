"""Controllo URL patterns."""

from django.urls import path

from apps.controllo import views

urlpatterns = [
    path('details/<str:identity>/', views.details_view, name='controllo-details'),
    path('data/', views.data_view, name='controllo-data'),
]
