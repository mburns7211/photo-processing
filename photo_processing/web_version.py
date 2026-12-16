"""Web-sized copies and thumbnails of the processed photos.

The processed bucket holds the full-size watermarked photos at its root. Next to
each one we store a smaller copy under ``web/<same key>`` that the website shows
by default (the full-size file stays available as the "original"), and a
thumbnail under ``thumb/<same key>`` for the photo grid.

Used by the processing Lambda (``app.py``) and by ``scripts/backfill_web_versions.py``.
"""
from io import BytesIO

from PIL import Image, ImageOps

WEB_PREFIX = "web/"
THUMB_PREFIX = "thumb/"
DERIVED_PREFIXES = (WEB_PREFIX, THUMB_PREFIX)
# Long edge in px; smaller images are never upscaled. The viewer box is at most
# 520 px tall, so 1600 px is sharp even on 2x screens. These are grainy film
# scans: at 2000 px / q82 copies averaged ~550 KB (up to 1 MB), at 1600 px ~335 KB.
MAX_EDGE = 1600
QUALITY = 82
# Grid cells are at most ~300 CSS px wide, so 480 px is sharp on 2x phones and
# keeps a full grid of a few hundred photos to a few MB in total.
THUMB_EDGE = 480
THUMB_QUALITY = 72
CONTENT_TYPE = "image/jpeg"
CACHE_CONTROL = "public, max-age=31536000, immutable"


def web_key(key):
    """Key of the web version of a processed photo."""
    return WEB_PREFIX + key


def thumb_key(key):
    """Key of the thumbnail of a processed photo."""
    return THUMB_PREFIX + key


def is_web_key(key):
    return key.startswith(WEB_PREFIX)


def is_derived_key(key):
    """True for web/ copies and thumb/ thumbnails, i.e. anything we generate."""
    return key.startswith(DERIVED_PREFIXES)


def _resized_jpeg(data, max_edge, quality):
    """Return JPEG bytes of the image in ``data`` with its long edge at most ``max_edge``.

    Applies the EXIF orientation, never upscales, converts to RGB and saves a
    progressive, optimized JPEG without metadata.
    """
    with Image.open(BytesIO(data)) as im:
        im.draft("RGB", (max_edge, max_edge))  # lets the JPEG decoder downscale cheaply
        im = ImageOps.exif_transpose(im)
        im.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)  # never upscales
        if im.mode != "RGB":
            im = im.convert("RGB")
        out = BytesIO()
        # No exif/icc_profile arguments, so no metadata is written.
        im.save(out, "JPEG", quality=quality, optimize=True, progressive=True)
        return out.getvalue()


def make_web_version(data):
    """Return JPEG bytes of a web-sized copy (long edge MAX_EDGE) of the image bytes ``data``."""
    return _resized_jpeg(data, MAX_EDGE, QUALITY)


def make_thumbnail(data):
    """Return JPEG bytes of a grid thumbnail (long edge THUMB_EDGE) of the image bytes ``data``."""
    return _resized_jpeg(data, THUMB_EDGE, THUMB_QUALITY)


def _put(s3_client, bucket, key, body):
    s3_client.put_object(
        Bucket=bucket,
        Key=key,
        Body=body,
        ContentType=CONTENT_TYPE,
        CacheControl=CACHE_CONTROL,
    )
    return len(body)


def put_web_version(s3_client, bucket, key, data):
    """Create ``web/<key>`` in ``bucket`` from the image bytes ``data``. Returns its size."""
    return _put(s3_client, bucket, web_key(key), make_web_version(data))


def put_thumbnail(s3_client, bucket, key, data):
    """Create ``thumb/<key>`` in ``bucket`` from the image bytes ``data``. Returns its size."""
    return _put(s3_client, bucket, thumb_key(key), make_thumbnail(data))
