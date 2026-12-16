#!/usr/bin/env python3
"""Create web-sized copies (web/<key>) and thumbnails (thumb/<key>) for every photo
in the processed bucket.

For each object in the bucket that is not under web/ or thumb/ (and is not a folder
marker), creates whichever of web/<key> and thumb/<key> is missing. Safe to re-run;
--force recreates all. The originals are only read, never modified.

Usage (needs boto3 and Pillow, and AWS credentials that can read/write the bucket):
    python scripts/backfill_web_versions.py [--bucket mjburns-processed-photos] [--only web|thumb] [--force] [--dry-run] [--workers 8]
"""
import argparse
import statistics
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import boto3

# web_version.py is shared with the Lambda.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "photo_processing"))
from web_version import (  # noqa: E402
    is_derived_key, put_thumbnail, put_web_version, thumb_key, web_key,
)

# kind -> (key of the copy, function that creates it)
KINDS = {
    "web": (web_key, put_web_version),
    "thumb": (thumb_key, put_thumbnail),
}


def list_keys(s3, bucket, prefix=""):
    keys = {}
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=prefix):
        for item in page.get("Contents", []):
            keys[item["Key"]] = item["Size"]
    return keys


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--bucket", default="mjburns-processed-photos")
    parser.add_argument("--only", choices=sorted(KINDS), help="create only this kind of copy")
    parser.add_argument("--force", action="store_true", help="recreate copies that already exist")
    parser.add_argument("--dry-run", action="store_true", help="only print what would be done")
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()

    s3 = boto3.client("s3")
    everything = list_keys(s3, args.bucket)
    originals = {k: v for k, v in everything.items() if not is_derived_key(k) and not k.endswith("/")}
    kinds = [args.only] if args.only else sorted(KINDS)
    # key -> kinds of copy it still needs
    todo = {}
    for k in sorted(originals):
        need = [kind for kind in kinds if args.force or KINDS[kind][0](k) not in everything]
        if need:
            todo[k] = need
    print(f"{len(originals)} originals, {len(todo)} need copies ({', '.join(kinds)})")
    if args.dry_run:
        for k, need in todo.items():
            for kind in need:
                print(f"  would create {KINDS[kind][0](k)}")
        return 0

    def work(key):
        # Read the original once and make every copy it needs from it.
        data = s3.get_object(Bucket=args.bucket, Key=key)["Body"].read()
        made = {kind: KINDS[kind][1](s3, args.bucket, key, data) for kind in todo[key]}
        return key, len(data), made

    sizes, failed = [], []
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(work, k): k for k in todo}
        for i, fut in enumerate(as_completed(futures), 1):
            key = futures[fut]
            try:
                _, orig, made = fut.result()
                sizes.extend(made.values())
                copies = ", ".join(f"{kind} {size / 1e3:.0f} KB" for kind, size in made.items())
                print(f"[{i}/{len(todo)}] {key}: {orig / 1e6:.2f} MB -> {copies}")
            except Exception as e:  # keep going; report at the end
                failed.append(key)
                print(f"[{i}/{len(todo)}] FAILED {key}: {e}", file=sys.stderr)

    if sizes:
        print(f"created {len(sizes)} copies: avg {statistics.mean(sizes) / 1e3:.0f} KB, "
              f"min {min(sizes) / 1e3:.0f} KB, max {max(sizes) / 1e3:.0f} KB")
    if failed:
        print(f"{len(failed)} failed: {failed}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
