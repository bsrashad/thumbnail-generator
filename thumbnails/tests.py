from io import BytesIO
from tempfile import TemporaryDirectory
from unittest.mock import patch

from celery.exceptions import Retry
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from kombu.exceptions import OperationalError as BrokerError
from PIL import Image

from .images import MAX_UPLOAD_BYTES
from .models import ImageJob
from .tasks import generate_thumbnail


def uploaded_photo(image_format="PNG", size=(400, 200)):
    with BytesIO() as output, Image.new("RGB", size, "teal") as image:
        image.save(output, format=image_format)
        return SimpleUploadedFile("photo", output.getvalue())


class ThumbnailTests(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        settings = override_settings(MEDIA_ROOT=directory.name)
        settings.enable()
        self.addCleanup(settings.disable)

    def submit(self, image=None):
        with patch.object(generate_thumbnail, "apply_async") as publish:
            response = self.client.post("/jobs/", {"image": image or uploaded_photo()})
        return response, publish

    def test_new_upload_is_saved_before_publishing(self):
        def check_saved_job(args, retry):
            job = ImageJob.objects.get(pk=args[0])
            self.assertTrue(job.original.storage.exists(job.original.name))
            self.assertEqual(job.status, ImageJob.Status.QUEUED)
            self.assertFalse(retry)

        with patch.object(generate_thumbnail, "apply_async", side_effect=check_saved_job) as publish:
            response = self.client.post("/jobs/", {"image": uploaded_photo("JPEG")})
        publish.assert_called_once()
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.headers["Location"], response.json()["status_url"])
        job = self.client.get(response.headers["Location"]).json()
        self.assertEqual(job["status"], "queued")
        self.assertIsNone(job["thumbnail_url"])

    def test_invalid_and_oversized_uploads_never_enqueue(self):
        invalid = SimpleUploadedFile("photo.png", b"not an image")
        oversized = SimpleUploadedFile("large.jpg", b"x" * (MAX_UPLOAD_BYTES + 1))
        for upload in (invalid, oversized):
            with self.subTest(upload=upload.name):
                response, publish = self.submit(upload)
                self.assertEqual(response.status_code, 400)
                self.assertTrue(response.json()["error"])
                publish.assert_not_called()
        self.assertFalse(ImageJob.objects.exists())

    def test_browser_upload_requires_csrf_token(self):
        browser = Client(enforce_csrf_checks=True)
        self.assertEqual(browser.post("/jobs/", {"image": uploaded_photo()}).status_code, 403)
        self.assertContains(browser.get("/"), "csrfmiddlewaretoken")
        with patch.object(generate_thumbnail, "apply_async"):
            result = browser.post(
                "/jobs/", {"image": uploaded_photo()}, headers={"X-CSRFToken": browser.cookies["csrftoken"].value}
            )
        self.assertEqual(result.status_code, 202)

    def test_task_produces_both_images_and_keeps_proportions(self):
        response, _ = self.submit()
        body = response.json()
        generate_thumbnail.apply(args=[body["id"]], throw=True)
        job = self.client.get(body["status_url"]).json()
        self.assertEqual(job["status"], "completed")
        for url, expected_size in ((job["original_url"], (400, 200)), (job["thumbnail_url"], (200, 100))):
            image = self.client.get(url)
            self.assertEqual(image.headers["Content-Type"], "image/png")
            with Image.open(BytesIO(b"".join(image.streaming_content))) as photo:
                self.assertEqual(photo.size, expected_size)
            image.close()

    def test_completed_job_skips_duplicate_delivery(self):
        response, _ = self.submit()
        job_id = response.json()["id"]
        generate_thumbnail.apply(args=[job_id], throw=True)
        job = ImageJob.objects.get(pk=job_id)
        with patch("thumbnails.tasks.write_thumbnail") as write:
            generate_thumbnail.apply(args=[job_id], throw=True)
        write.assert_not_called()
        self.assertEqual(ImageJob.objects.get(pk=job_id).thumbnail.name, job.thumbnail.name)

    def test_queue_failure_returns_status_and_records_failure(self):
        with patch.object(generate_thumbnail, "apply_async", side_effect=BrokerError):
            response = self.client.post("/jobs/", {"image": uploaded_photo()})
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["status"], "failed")
        self.assertEqual(ImageJob.objects.get().status, ImageJob.Status.FAILED)

    def test_temporary_io_error_retries_then_can_complete(self):
        response, _ = self.submit()
        job_id = response.json()["id"]
        with patch("thumbnails.tasks.write_thumbnail", side_effect=OSError("temporary error")):
            with self.assertRaises(Retry) as retry:
                generate_thumbnail.apply(args=[job_id], throw=True)
        self.assertEqual(retry.exception.when, 1)
        self.assertEqual(ImageJob.objects.get(pk=job_id).status, ImageJob.Status.PROCESSING)
        generate_thumbnail.apply(args=[job_id], retries=1, throw=True)
        self.assertEqual(ImageJob.objects.get(pk=job_id).status, ImageJob.Status.COMPLETED)

    def test_exhausted_retries_record_a_terminal_failure(self):
        response, _ = self.submit()
        job_id = response.json()["id"]
        with patch("thumbnails.tasks.write_thumbnail", side_effect=OSError("disk error")):
            with self.assertRaises(OSError):
                generate_thumbnail.apply(args=[job_id], retries=2, throw=True)
        job = ImageJob.objects.get(pk=job_id)
        self.assertEqual(job.status, ImageJob.Status.FAILED)
        self.assertIn("could not be created", job.error)
