"""Pack src/shared/model/flood_xgb.json as model.tar.gz and upload it to S3.

The tarball holds a single file, `xgboost-model.json`, which is the layout the
AWS SageMaker XGBoost 1.7-1 container loads in algorithm mode (the `.json`
extension tells xgboost to parse JSON). The archive is byte-for-byte
reproducible (fixed mtimes), and the S3 key contains the model's hash, so
re-running this is a no-op.

Usage: py tasks.py upload-model   (runs automatically in deploy-ml)
"""

from __future__ import annotations

import gzip
import io
import sys
import tarfile
from pathlib import Path

import boto3
from botocore.exceptions import ClientError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from shared.artifacts import model_s3_key  # noqa: E402
from shared.constants import MODEL_FILE, SSM_PREFIX  # noqa: E402

MODEL_PATH = ROOT / "src" / "shared" / "model" / MODEL_FILE
ARCNAME = "xgboost-model.json"


def build_tarball(model_bytes: bytes) -> bytes:
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w", format=tarfile.USTAR_FORMAT) as tar:
        info = tarfile.TarInfo(ARCNAME)
        info.size, info.mtime, info.mode = len(model_bytes), 0, 0o644
        tar.addfile(info, io.BytesIO(model_bytes))
    return gzip.compress(raw.getvalue(), mtime=0)


def main() -> None:
    model_bytes = MODEL_PATH.read_bytes()
    key = model_s3_key(model_bytes)
    bucket = boto3.client("ssm").get_parameter(Name=f"{SSM_PREFIX}/data/bucket-name")["Parameter"][
        "Value"
    ]
    s3 = boto3.client("s3")
    try:
        s3.head_object(Bucket=bucket, Key=key)
        print(f"already uploaded: s3://{bucket}/{key}")
        return
    except ClientError as exc:
        if exc.response["Error"]["Code"] not in ("404", "NoSuchKey", "NotFound"):
            raise
    body = build_tarball(model_bytes)
    s3.put_object(Bucket=bucket, Key=key, Body=body, ContentType="application/gzip")
    print(f"uploaded s3://{bucket}/{key} ({len(body)} bytes)")


if __name__ == "__main__":
    main()
