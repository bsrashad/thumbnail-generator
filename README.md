# Thumbnail Generator

A small Django app that uses Celery and Redis to resize uploaded photos in the background. Upload a JPEG or PNG, watch the job status, and view the original beside a thumbnail that fits within 200 × 200 pixels.

## Run locally

Start Docker Desktop, then run these commands from the `thumbnail-generator` folder.

```powershell
docker compose up -d --build --wait
```

Open [localhost:8001](http://localhost:8001/) and upload a photo up to 5 MB. The API also limits images to 20 million pixels. Smaller images keep their original size.

```powershell
docker compose logs --tail=25 worker
docker compose exec web python manage.py test
```

Use `docker compose down` when you're done. The database and image files persist in a named volume.

## Two-minute interview demo

1. Upload a photo and show the original and generated thumbnail. Open **View job data** to see the JSON status and image URLs.
2. Run `docker compose stop worker`, then upload another photo. The page stays **Queued** because Redis is holding the job.
3. Run `docker compose start worker`. The page updates to **Completed** and displays the thumbnail. Use `docker compose logs --tail=20 worker` to show the worker receiving and completing the task.

To show how the API handles a broker outage, stop **Redis** with `docker compose stop redis` and upload a photo. The page shows that the queue is unavailable and the API records the job as failed. Restore the broker with `docker compose start redis` and upload again.

## How it works

1. Django validates and saves the original, then commits a job row in SQLite.
2. Django publishes the job ID to Redis and returns HTTP `202` with the status URL. The page polls that URL.
3. The Celery worker loads the original from shared storage. Pillow applies the photo's orientation and creates a PNG thumbnail while keeping the proportions.
4. The worker replaces the thumbnail file atomically, marks the job complete in SQLite, and acknowledges the successful task. A repeat delivery skips a completed job.

Read [views.py](thumbnails/views.py) for the HTTP flow, [tasks.py](thumbnails/tasks.py) for the worker and its retry logic, and [images.py](thumbnails/images.py) for validation and resizing.

**Interview explanation.** “The API saves the upload and returns a job ID. Redis holds the job message, and a separate Celery worker does the image processing. The browser can show the current status through Django. I can stop the worker and prove that an accepted job waits in Redis until processing resumes.”

## Hosted deployment

This Compose stack is a local demo. A hosted version would use PostgreSQL for job records and shared object storage for originals and thumbnails, with the API and workers deployed independently. Add authenticated access to uploaded files and monitor queue age and failed jobs. If accepted jobs need to survive an interruption between committing the database row and publishing to Redis, use a persistent outbox to track and retry publication.
