from django.urls import path

from . import views

app_name = "speech"

urlpatterns = [
    path("", views.index, name="index"),
    path("history/", views.history, name="history"),
    path("s/<int:pk>/", views.detail, name="detail"),
    path("s/<int:pk>/audio/", views.audio, name="audio"),
    path("s/<int:pk>/delete/", views.delete, name="delete"),
    path("api/create/", views.create, name="create"),
    path("api/status/<int:pk>/", views.status, name="status"),
]
