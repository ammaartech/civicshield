"""CivicShield CDK stacks plus settings shared by all of them."""

from __future__ import annotations

from aws_cdk import Tags
from constructs import IConstruct

from shared.constants import SSM_PREFIX, TAGS

__all__ = ["REGION", "SSM_PREFIX", "TAGS", "apply_tags", "data_bucket_name"]

REGION = "ap-south-1"


def data_bucket_name(account: str) -> str:
    """Name of the data bucket (DataStack). Other stacks import it by name rather
    than by cross-stack export, so stacks can be updated independently."""
    return f"civicshield-data-{account}"


def apply_tags(scope: IConstruct) -> None:
    """Tag every taggable resource under `scope` (Section 1: mandatory tags)."""
    for key, value in TAGS.items():
        Tags.of(scope).add(key, value)
