# photo-processing


## Deplyoment
```
sam deploy --guided
```

### After Initial Deployment
add s3 event to lambda config

## add to lambda layer
```
pip3 install --target layer/python/lib/python3.9/site-packages <PACKAGE> --platform manylinux2014_x86_64 --only-binary=:all: --upgrade   
```
## What the Lambda does
`PhotoProcessingFunction` is triggered by uploads to `mjburns-raw-photos` (S3 `ObjectCreated` notification on the raw bucket only; it was added by hand, see above). For each upload it writes:
* `mjburns-processed-photos/<key>`: the full-size watermarked photo (`Content-Type: image/jpeg`)
* `mjburns-processed-photos/web/<key>`: a web-sized copy of the watermarked photo, used by mburnsdev.com: EXIF orientation applied, long edge at most 1600 px (never upscaled), RGB, progressive optimized JPEG quality 82, no metadata, `Content-Type: image/jpeg`, `Cache-Control: public, max-age=31536000, immutable` (see `photo_processing/web_version.py`). About 320 KB on average vs ~1.5 MB for the full size.
* `mjburns-processed-photos/thumb/<key>`: a thumbnail for the site's photo grid, made the same way with the long edge at most 480 px and JPEG quality 72. About 22 KB on average.

The function runs with 2048 MB and a 120 s timeout because raw scans are up to ~12 MB JPEGs.

Deploy with `sam deploy --resolve-s3` (SAM CLI 1.126 can't `sam build` python3.13; the function has no dependencies beyond the layer, so deploying the source directly works).

## Backfilling web versions and thumbnails
`scripts/backfill_web_versions.py` creates whichever of `web/<key>` and `thumb/<key>` is missing for every processed photo (not under `web/` or `thumb/`). It is idempotent; `--only web|thumb` limits it to one kind, `--force` recreates all, `--dry-run` only lists. Originals are only read.

To take a photo off the site, delete `<key>`, `web/<key>` and `thumb/<key>` from the processed bucket (the raw original stays in `mjburns-raw-photos`) and invalidate `/<key>`, `/web/<key>` and `/thumb/<key>` in CloudFront. (The site's `/photos` prefix is stripped before caching, so `/photos/...` invalidation paths match nothing.)
```
python3 -m venv /tmp/venv && /tmp/venv/bin/pip install boto3 Pillow
/tmp/venv/bin/python scripts/backfill_web_versions.py [--only web|thumb] [--force] [--dry-run] [--workers 8]
```
