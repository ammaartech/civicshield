"""Launch ONE SageMaker training job for ml/train.py (script mode, managed spot).

Container: AWS-managed XGBoost 1.7-1 framework image. ml.m5.large, managed spot,
max_run 900 s, max_wait 1800 s. Output model.tar.gz -> s3://<data bucket>/models/training/.

Quota-aware (CLAUDE.md Section 6.3): reads the account's SageMaker quotas first.
  spot quota > 0       -> spot job
  else on-demand > 0   -> on-demand job with the same caps
  else                 -> exits with code 2 and explains the local fallback
                          (py tasks.py train && py tasks.py deploy-ml)
Nothing is launched without --yes (each job costs roughly USD 0.01-0.05).

Usage: py tasks.py train-sagemaker [--yes]
"""

from __future__ import annotations

import argparse
import io
import sys
import tarfile
import time
from pathlib import Path

import boto3

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from shared.constants import SSM_PREFIX  # noqa: E402

REGION = "ap-south-1"
INSTANCE = "ml.m5.large"
IMAGE = "720646828776.dkr.ecr.ap-south-1.amazonaws.com/sagemaker-xgboost:1.7-1"
QUOTA_SPOT = f"{INSTANCE} for spot training job usage"
QUOTA_ON_DEMAND = f"{INSTANCE} for training job usage"
QUOTA_CODES = {QUOTA_SPOT: "L-29688C85", QUOTA_ON_DEMAND: "L-611FA074"}
TAGS = [{"Key": k, "Value": v} for k, v in
        {"project": "civicshield", "env": "demo", "owner": "faisal"}.items()]  # fmt: skip


def training_quotas() -> dict[str, float]:
    """Current values of the two ml.m5.large training quotas (looked up by code:
    listing every SageMaker quota is slow and can time out)."""
    sq = boto3.client("service-quotas", region_name=REGION)
    found: dict[str, float] = {}
    for name, code in QUOTA_CODES.items():
        try:
            found[name] = sq.get_service_quota(ServiceCode="sagemaker", QuotaCode=code)["Quota"][
                "Value"
            ]
        except sq.exceptions.NoSuchResourceException:
            found[name] = 0.0
    return found


def _source_tarball() -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name in ("train.py", "evaluate.py"):
            tar.add(ROOT / "ml" / name, arcname=name)
    return buf.getvalue()


def main() -> int:
    ap = argparse.ArgumentParser(description="Launch one SageMaker training job")
    ap.add_argument("--yes", action="store_true", help="actually launch (costs money)")
    args = ap.parse_args()

    quotas = training_quotas()
    spot, on_demand = quotas.get(QUOTA_SPOT, 0.0), quotas.get(QUOTA_ON_DEMAND, 0.0)
    print(f"quota '{QUOTA_SPOT}': {spot:g}; '{QUOTA_ON_DEMAND}': {on_demand:g}")
    if spot <= 0 and on_demand <= 0:
        print(
            "\nBoth training quotas are 0 on this account, so no SageMaker training job can run.\n"
            "Fallback (CLAUDE.md 6.3): train locally with the same script, package the model in\n"
            "the SageMaker XGBoost format and serve it from the serverless endpoint:\n"
            "    py tasks.py train && py tasks.py deploy-ml\n"
            "To use SageMaker training later, request a quota increase in Service Quotas."
        )
        return 2
    use_spot = spot > 0

    ssm = boto3.client("ssm", region_name=REGION)

    def param(name: str) -> str:
        return ssm.get_parameter(Name=f"{SSM_PREFIX}/{name}")["Parameter"]["Value"]

    bucket, role = param("data/bucket-name"), param("ml/training-role-arn")
    dataset = ROOT / "ml" / "output" / "dataset.csv"
    if not dataset.exists():
        sys.exit("ml/output/dataset.csv missing: run `py tasks.py train` (or generate_dataset.py)")

    job = f"civicshield-xgb-{time.strftime('%Y%m%d-%H%M%S')}"
    print(f"\nJob {job}: {INSTANCE}, {'spot' if use_spot else 'on-demand'}, max_run 900 s")
    if not args.yes:
        print("Dry run. Re-run with --yes to launch (approx. USD 0.01-0.05).")
        return 0

    s3 = boto3.client("s3", region_name=REGION)
    s3.upload_file(str(dataset), bucket, "processed/training/dataset.csv")
    src_key = f"models/training/source/{job}/sourcedir.tar.gz"
    s3.put_object(Bucket=bucket, Key=src_key, Body=_source_tarball())

    stopping = {"MaxRuntimeInSeconds": 900}
    if use_spot:
        stopping["MaxWaitTimeInSeconds"] = 1800
    boto3.client("sagemaker", region_name=REGION).create_training_job(
        TrainingJobName=job,
        AlgorithmSpecification={"TrainingImage": IMAGE, "TrainingInputMode": "File"},
        HyperParameters={
            "sagemaker_program": "train.py",
            "sagemaker_submit_directory": f"s3://{bucket}/{src_key}",
        },
        RoleArn=role,
        InputDataConfig=[{
            "ChannelName": "train",
            "ContentType": "text/csv",
            "DataSource": {"S3DataSource": {
                "S3DataType": "S3Prefix",
                "S3Uri": f"s3://{bucket}/processed/training/",
                "S3DataDistributionType": "FullyReplicated",
            }},
        }],  # fmt: skip
        OutputDataConfig={"S3OutputPath": f"s3://{bucket}/models/training/output/"},
        ResourceConfig={"InstanceType": INSTANCE, "InstanceCount": 1, "VolumeSizeInGB": 5},
        StoppingCondition=stopping,
        EnableManagedSpotTraining=use_spot,
        Tags=TAGS,
    )
    print(f"launched. Watch: aws sagemaker describe-training-job --training-job-name {job}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
