from django.urls import path
from . import views

urlpatterns = [
    path("", views.index, name="converter"),
    path("upload/", views.upload_file, name="converter-upload"),
    path("download/", views.download_file, name="converter-download"),
]
