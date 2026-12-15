"""مسیرهای اپ transcriber"""

from django.urls import path

from . import views

app_name = "transcriber"

urlpatterns = [
    path("", views.index, name="index"),
    path("history/", views.history, name="history"),
    path("t/<int:pk>/", views.detail, name="detail"),
    path("api/upload/", views.upload, name="upload"),
    path("api/status/<int:pk>/", views.status, name="status"),
    path("t/<int:pk>/delete/", views.delete, name="delete"),
    path("t/<int:pk>/download/txt/", views.download_txt, name="download_txt"),
    path("t/<int:pk>/download/docx/", views.download_docx, name="download_docx"),
    path("t/<int:pk>/download/srt/", views.download_srt, name="download_srt"),
]
