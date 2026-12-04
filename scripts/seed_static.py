"""Upload data/static/*.json to s3://<data bucket>/static/.

The bucket name is read from SSM (/civicshield/data/bucket-name), which the
data stack writes, so nothing is hard-coded. Safe to re-run (overwrites).

Usage: py tasks.py seed   (runs automatically after `deploy-data`)
"""

from __future__ import annotations

import sys
from pathlib import Path

import boto3

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from shared.constants import S3_STATIC as PREFIX  # noqa: E402
from shared.constants import SSM_PREFIX  # noqa: E402

STATIC = ROOT / "data" / "static"
BUCKET_PARAM = f"{SSM_PREFIX}/data/bucket-name"


def main() -> None:
    bucket = boto3.client("ssm").get_parameter(Name=BUCKET_PARAM)["Parameter"]["Value"]
    s3 = boto3.client("s3")
    files = sorted(STATIC.glob("*.json"))
    for path in files:
        key = PREFIX + path.name
        s3.upload_file(str(path), bucket, key, ExtraArgs={"ContentType": "application/json"})
        print(f"uploaded s3://{bucket}/{key} ({path.stat().st_size} bytes)")
    listed = s3.list_objects_v2(Bucket=bucket, Prefix=PREFIX).get("Contents", [])
    print(f"{len(listed)} object(s) under s3://{bucket}/{PREFIX}")


if __name__ == "__main__":
    main()
