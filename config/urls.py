from django.urls import path

from thumbnails import views

urlpatterns = [
    path("", views.home, name="home"),
    path("health/", views.health),
    path("jobs/", views.submit_job, name="submit-job"),
    path("jobs/<uuid:job_id>/", views.job_status, name="job-status"),
    path("jobs/<uuid:job_id>/image/<str:variant>/", views.job_image, name="job-image"),
]
