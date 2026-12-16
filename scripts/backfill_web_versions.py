#!/usr/bin/env python3
"""Create web-sized copies (web/<key>) for every photo in the processed bucket.

For each object in the bucket that is not under web/ (and is not a folder marker),
creates web/<key> unless it already exists. Safe to re-run; --force recreates all.
The originals are only read, never modified.

Usage (needs boto3 and Pillow, and AWS credentials that can read/write the bucket):
    python scripts/backfill_web_versions.py [--bucket mjburns-processed-photos] [--force] [--dry-run] [--workers 8]
"""
import argparse
import statistics
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import boto3

# web_version.py is shared with the Lambda.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "photo_processing"))
from web_version import WEB_PREFIX, is_web_key, put_web_version, web_key  # noqa: E402


def list_keys(s3, bucket, prefix=""):
    keys = {}
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=prefix):
        for item in page.get("Contents", []):
            keys[item["Key"]] = item["Size"]
    return keys


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--bucket", default="mjburns-processed-photos")
    parser.add_argument("--force", action="store_true", help="recreate web versions that already exist")
    parser.add_argument("--dry-run", action="store_true", help="only print what would be done")
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()

    s3 = boto3.client("s3")
    everything = list_keys(s3, args.bucket)
    originals = {k: v for k, v in everything.items() if not is_web_key(k) and not k.endswith("/")}
    existing = {k for k in everything if k.startswith(WEB_PREFIX)}
    todo = sorted(k for k in originals if args.force or web_key(k) not in existing)
    print(f"{len(originals)} originals, {len(existing)} existing web versions, {len(todo)} to create")
    if args.dry_run:
        for k in todo:
            print(f"  would create {web_key(k)}")
        return 0

    def work(key):
        data = s3.get_object(Bucket=args.bucket, Key=key)["Body"].read()
        return key, len(data), put_web_version(s3, args.bucket, key, data)

    sizes, failed = [], []
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(work, k): k for k in todo}
        for i, fut in enumerate(as_completed(futures), 1):
            key = futures[fut]
            try:
                _, orig, web = fut.result()
                sizes.append(web)
                print(f"[{i}/{len(todo)}] {web_key(key)}: {orig / 1e6:.2f} MB -> {web / 1e3:.0f} KB")
            except Exception as e:  # keep going; report at the end
                failed.append(key)
                print(f"[{i}/{len(todo)}] FAILED {key}: {e}", file=sys.stderr)

    if sizes:
        print(f"created {len(sizes)}: avg {statistics.mean(sizes) / 1e3:.0f} KB, "
              f"min {min(sizes) / 1e3:.0f} KB, max {max(sizes) / 1e3:.0f} KB")
    if failed:
        print(f"{len(failed)} failed: {failed}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
