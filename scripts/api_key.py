"""Create (or show, or rotate) the dashboard's demo key in SSM Parameter Store.

The key guards POST /api/cycle/run and /api/simulate. It is a SecureString
(Standard tier, free, encrypted with the AWS-managed aws/ssm key), never in git
and never in the JS bundle: the presenter types it into the dashboard once.

Usage: py tasks.py api-key [--rotate]
"""

from __future__ import annotations

import secrets
import sys
from pathlib import Path

import boto3

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from shared.constants import SSM_PREFIX, TAGS  # noqa: E402

NAME = f"{SSM_PREFIX}/api/demo-key"
TAG_LIST = [{"Key": k, "Value": v} for k, v in TAGS.items()]


def main() -> None:
    ssm = boto3.client("ssm")
    rotate = "--rotate" in sys.argv
    try:
        value = ssm.get_parameter(Name=NAME, WithDecryption=True)["Parameter"]["Value"]
        if not rotate:
            print(f"demo key ({NAME}): {value}")
            return
    except ssm.exceptions.ParameterNotFound:
        pass
    value = secrets.token_urlsafe(12)
    if rotate:
        ssm.put_parameter(Name=NAME, Value=value, Type="SecureString", Overwrite=True)
    else:
        ssm.put_parameter(
            Name=NAME, Value=value, Type="SecureString", Tier="Standard", Tags=TAG_LIST
        )
    print(f"demo key ({NAME}): {value}")
    print("Type it into the dashboard's Operator tab. The API caches it for up to 5 min.")


if __name__ == "__main__":
    main()
