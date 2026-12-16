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

The function runs with 2048 MB and a 120 s timeout because raw scans are up to ~12 MB JPEGs.

Deploy with `sam deploy --resolve-s3` (SAM CLI 1.126 can't `sam build` python3.13; the function has no dependencies beyond the layer, so deploying the source directly works).

## Backfilling web versions
`scripts/backfill_web_versions.py` creates `web/<key>` for every processed photo (not under `web/`) that doesn't have one yet. It is idempotent; `--force` recreates all, `--dry-run` only lists. Originals are only read.
```
python3 -m venv /tmp/venv && /tmp/venv/bin/pip install boto3 Pillow
/tmp/venv/bin/python scripts/backfill_web_versions.py [--force] [--dry-run] [--workers 8]
```
