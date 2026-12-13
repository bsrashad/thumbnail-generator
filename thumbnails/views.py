import logging

from django.db import DatabaseError
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST
from kombu.exceptions import OperationalError as BrokerError
from redis.exceptions import RedisError

from .images import validate_upload
from .models import ImageJob
from .tasks import generate_thumbnail

logger = logging.getLogger(__name__)


def describe_job(job):
    def image_url(variant):
        return reverse("job-image", kwargs={"job_id": job.id, "variant": variant})

    return {
        "id": str(job.id),
        "status": job.status,
        "status_url": reverse("job-status", kwargs={"job_id": job.id}),
        "original_url": image_url("original"),
        "thumbnail_url": image_url("thumbnail") if job.thumbnail else None,
        "error": job.error or None,
    }


@require_GET
def home(request):
    return render(request, "thumbnails/index.html")


@require_POST
def submit_job(request):
    upload = request.FILES.get("image")
    try:
        extension = validate_upload(upload)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)

    job = ImageJob()
    try:
        job.original.save(f"original.{extension}", upload, save=False)
        job.save(force_insert=True)
    except DatabaseError:
        job.original.delete(save=False)
        raise

    # The worker can load the job as soon as Redis delivers the message.
    try:
        generate_thumbnail.apply_async(args=[str(job.id)], retry=False)
    except (BrokerError, RedisError, OSError):
        logger.exception("Could not publish thumbnail job %s", job.id)
        message = "The thumbnail queue is unavailable. Try again in a moment."
        changed = ImageJob.objects.filter(pk=job.id, status=ImageJob.Status.QUEUED).update(
            status=ImageJob.Status.FAILED, error=message, updated_at=timezone.now()
        )
        if changed:
            job.refresh_from_db()
            return JsonResponse(describe_job(job), status=503)
        # A worker may have received the message before the publish timed out.
        job.refresh_from_db()

    body = describe_job(job)
    return JsonResponse(body, status=202, headers={"Location": body["status_url"]})


@require_GET
@never_cache
def job_status(request, job_id):
    return JsonResponse(describe_job(get_object_or_404(ImageJob, pk=job_id)))


@require_GET
def job_image(request, job_id, variant):
    job = get_object_or_404(ImageJob, pk=job_id)
    if variant == "original":
        image = job.original
    elif variant == "thumbnail" and job.status == ImageJob.Status.COMPLETED:
        image = job.thumbnail
    else:
        raise Http404
    try:
        return FileResponse(image.open("rb"))
    except FileNotFoundError as exc:
        raise Http404 from exc


@require_GET
def health(request):
    try:
        ImageJob.objects.exists()
    except DatabaseError:
        return JsonResponse({"status": "unavailable"}, status=503)
    return JsonResponse({"status": "ready"})
