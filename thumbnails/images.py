import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from PIL import Image, ImageOps

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_IMAGE_PIXELS = 20_000_000
THUMBNAIL_SIZE = (200, 200)
IMAGE_EXTENSIONS = {"JPEG": "jpg", "PNG": "png"}


def validate_upload(upload):
    if upload is None:
        raise ValueError("Choose a JPEG or PNG image.")
    if upload.size > MAX_UPLOAD_BYTES:
        raise ValueError("Choose an image that is 5 MB or smaller.")
    try:
        with Image.open(upload, formats=list(IMAGE_EXTENSIONS)) as image:
            if image.width * image.height > MAX_IMAGE_PIXELS:
                raise ValueError("Choose an image with at most 20 million pixels.")
            image.load()
            return IMAGE_EXTENSIONS[image.format]
    except (OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise ValueError("Choose a valid JPEG or PNG image.") from exc
    finally:
        upload.seek(0)


def write_thumbnail(source, destination):
    with Image.open(source) as original:
        ImageOps.exif_transpose(original, in_place=True)
        # A common output mode supports RGB, CMYK, and transparent inputs.
        with original.convert("RGBA") as thumbnail:
            thumbnail.thumbnail(THUMBNAIL_SIZE, Image.Resampling.LANCZOS)
            temporary_path = None
            try:
                with NamedTemporaryFile(dir=destination.parent, suffix=".tmp", delete=False) as output:
                    temporary_path = Path(output.name)
                    thumbnail.save(output, format="PNG")
                os.replace(temporary_path, destination)
            finally:
                if temporary_path is not None:
                    temporary_path.unlink(missing_ok=True)
