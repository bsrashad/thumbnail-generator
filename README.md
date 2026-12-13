# Thumbnail Generator

A Django app that generates image thumbnails in the background using Celery and Redis. The upload page tracks job status and displays the original alongside a thumbnail that fits within 200 × 200 pixels.

## Run locally

With Docker running, start the services from the repository root.

```powershell
docker compose up -d --build --wait
```

Open [localhost:8001](http://localhost:8001/) and upload a photo up to 5 MB. The API also limits images to 20 million pixels. Smaller images keep their original size.

Run the test suite with `docker compose exec web python manage.py test`. Stop the stack with `docker compose down`. The database, images, and Redis data persist in named volumes.

## Verify background processing

1. Run `docker compose stop worker`, then upload a photo. The job stays **Queued**. Open **View job data** to see the job ID and status.
2. Run `docker compose exec -T redis redis-cli LLEN thumbnail-generator:thumbnails` to count the waiting messages. If the queue was empty before the upload, this returns `1`.
3. Run `docker compose start worker`. The job changes to **Completed** and the thumbnail appears. Run `docker compose logs --tail=20 worker` to see the task receipt and completion.

To verify broker failure handling, run `docker compose stop redis` and upload a photo. The API returns HTTP `503` and records the job as failed. Restore the broker with `docker compose start redis` before uploading again.

## How it works

1. Django validates and saves the original, then commits a job row in SQLite.
2. Django publishes the job ID to Redis and returns HTTP `202` with the status URL. The page polls that URL.
3. The Celery worker loads the original from shared storage. Pillow applies the photo's orientation and creates a PNG thumbnail while keeping the proportions.
4. The worker replaces the thumbnail file atomically, marks the job complete in SQLite, and acknowledges the successful task. A repeat delivery skips a completed job.

Read [views.py](thumbnails/views.py) for the HTTP flow, [tasks.py](thumbnails/tasks.py) for the worker and its retry logic, and [images.py](thumbnails/images.py) for validation and resizing.

## Hosted deployment

The Compose stack uses SQLite and shared file storage for local use. A hosted deployment can use PostgreSQL for job records and object storage for images, with the API and workers deployed independently. Add authenticated file access and monitor queue age and job failures. A persistent outbox can track and retry publication if a process stops between committing a job and sending its task message to Redis.
