"""Web-sized copies of the processed photos.

The processed bucket holds the full-size watermarked photos at its root. Next to
each one we store a smaller copy under ``web/<same key>`` that the website shows
by default (the full-size file stays available as the "original").

Used by the processing Lambda (``app.py``) and by ``scripts/backfill_web_versions.py``.
"""
from io import BytesIO

from PIL import Image, ImageOps

WEB_PREFIX = "web/"
# Long edge in px; smaller images are never upscaled. The viewer box is at most
# 520 px tall, so 1600 px is sharp even on 2x screens. These are grainy film
# scans: at 2000 px / q82 copies averaged ~550 KB (up to 1 MB), at 1600 px ~335 KB.
MAX_EDGE = 1600
QUALITY = 82
CONTENT_TYPE = "image/jpeg"
CACHE_CONTROL = "public, max-age=31536000, immutable"


def web_key(key):
    """Key of the web version of a processed photo."""
    return WEB_PREFIX + key


def is_web_key(key):
    return key.startswith(WEB_PREFIX)


def make_web_version(data):
    """Return JPEG bytes of a web-sized copy of the image in ``data`` (bytes).

    Applies the EXIF orientation, limits the long edge to MAX_EDGE, converts to
    RGB and saves a progressive, optimized JPEG without metadata.
    """
    with Image.open(BytesIO(data)) as im:
        im.draft("RGB", (MAX_EDGE, MAX_EDGE))  # lets the JPEG decoder downscale cheaply
        im = ImageOps.exif_transpose(im)
        im.thumbnail((MAX_EDGE, MAX_EDGE), Image.Resampling.LANCZOS)  # never upscales
        if im.mode != "RGB":
            im = im.convert("RGB")
        out = BytesIO()
        # No exif/icc_profile arguments, so no metadata is written.
        im.save(out, "JPEG", quality=QUALITY, optimize=True, progressive=True)
        return out.getvalue()


def put_web_version(s3_client, bucket, key, data):
    """Create ``web/<key>`` in ``bucket`` from the image bytes ``data``. Returns its size."""
    body = make_web_version(data)
    s3_client.put_object(
        Bucket=bucket,
        Key=web_key(key),
        Body=body,
        ContentType=CONTENT_TYPE,
        CacheControl=CACHE_CONTROL,
    )
    return len(body)
