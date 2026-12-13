import logging
from pathlib import Path, PurePosixPath

from celery import shared_task
from django.db import OperationalError
from django.utils import timezone
from PIL import UnidentifiedImageError

from .images import write_thumbnail
from .models import ImageJob

logger = logging.getLogger(__name__)


@shared_task(bind=True, max_retries=2)
def generate_thumbnail(self, job_id):
    active = ImageJob.objects.filter(
        pk=job_id, status__in=[ImageJob.Status.QUEUED, ImageJob.Status.PROCESSING]
    )
    try:
        if not active.update(status=ImageJob.Status.PROCESSING, updated_at=timezone.now()):
            return
        job = active.get()
        source = Path(job.original.path)
        write_thumbnail(source, source.with_name("thumbnail.png"))
        thumbnail_name = PurePosixPath(job.original.name).with_name("thumbnail.png").as_posix()
        active.update(
            thumbnail=thumbnail_name, status=ImageJob.Status.COMPLETED, updated_at=timezone.now()
        )
        logger.info("Generated thumbnail for job %s", job_id)
    except ImageJob.DoesNotExist:
        return
    except UnidentifiedImageError:
        active.update(
            status=ImageJob.Status.FAILED,
            error="The saved image could not be read.",
            updated_at=timezone.now(),
        )
        raise
    except (OSError, OperationalError) as exc:
        if self.request.retries < self.max_retries:
            raise self.retry(exc=exc, countdown=2 ** self.request.retries)
        active.update(
            status=ImageJob.Status.FAILED,
            error="The thumbnail could not be created. Try uploading the image again.",
            updated_at=timezone.now(),
        )
        raise
    except Exception:
        active.update(
            status=ImageJob.Status.FAILED,
            error="The thumbnail could not be created.",
            updated_at=timezone.now(),
        )
        raise
