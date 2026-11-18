"""Content-addressed S3 key for the model artifact.

Shared by ml/package_model.py (uploads it) and infra/stacks/ml_stack.py (points
the SageMaker model at it), so both always agree. A new model file -> a new key
-> CloudFormation creates a new SageMaker model and updates the endpoint in place.
"""

from __future__ import annotations

import hashlib

from .constants import S3_MODELS


def model_s3_key(model_bytes: bytes) -> str:
    digest = hashlib.sha256(model_bytes).hexdigest()[:12]
    return f"{S3_MODELS}flood-xgb-{digest}/model.tar.gz"
