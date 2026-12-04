"""cdk-nag (AwsSolutions pack) suppressions, each with its written reason (CLAUDE.md 8).

Every finding left after the fixes was reviewed. These are deliberate trade-offs
for a serverless academic demo, not unknown risks. `make synth` fails on any NEW
finding, because a new resource or permission must be justified here first.
"""

from __future__ import annotations

from aws_cdk import Stack
from cdk_nag import NagPackSuppression, NagSuppressions

COMMON = {
    "AwsSolutions-IAM4": (
        "Lambda roles use only the AWS-managed AWSLambdaBasicExecutionRole (write own "
        "CloudWatch logs), the minimal policy for that purpose. All data access is in "
        "separate, resource-scoped inline policies."
    ),
    "AwsSolutions-L1": (
        "Python 3.12 is pinned on purpose (CLAUDE.md 7): it matches the local toolchain, "
        "the Powertools v3 python3.12 arm64 layer and CI. Runtime upgrades are a "
        "deliberate change, not an automatic one."
    ),
}

BY_STACK: dict[str, dict[str, str]] = {
    "CivicShield-Data": {
        "AwsSolutions-S1": (
            "Server access logs would need a second bucket and add per-request log objects. "
            "The bucket is private, TLS-only, SSE-S3, and reached only by our own Lambdas "
            "through IAM. CloudTrail management events cover the audit need for a demo."
        ),
        "AwsSolutions-DDB3": (
            "Point-in-time recovery is not needed: every item is regenerated each 15-minute "
            "cycle and expires by TTL after 7 days. Nothing is irreplaceable."
        ),
    },
    "CivicShield-ML": {
        "AwsSolutions-IAM5": (
            "ecr:GetAuthorizationToken supports no resource-level permissions, so AWS "
            "requires '*'. The training role writes only to models/training/output/* and "
            "logs only to /aws/sagemaker/TrainingJobs*, because SageMaker names each job's "
            "objects and log streams itself."
        ),
    },
    "CivicShield-Pipeline": {
        "AwsSolutions-IAM5": (
            "Wildcards are S3 key prefixes the functions own (raw/sensors/*, raw/weather/*, "
            "processed/sensors/latest/*), the IoT topic family civicshield/sensors/*, the "
            "state machine's grant to invoke its own Lambdas (function:<name>:* covers "
            "versions), iot:DescribeEndpoint and ses:ListEmailIdentities (no resource-level "
            "permissions), ses:SendEmail on this account's SES identities (the sandbox "
            "authorises sender and each verified recipient by identity), the alert settings "
            "under SSM /civicshield/alerts/*, and Step Functions log delivery "
            "(logs:*LogDelivery*, which AWS requires on '*')."
        ),
        "AwsSolutions-SF2": (
            "X-Ray tracing is off on purpose (CLAUDE.md 7: Tracer off). It is paid per "
            "trace, and every step already logs structured JSON (Powertools) plus a full "
            "execution log (level ALL) with 7-day retention."
        ),
    },
    "CivicShield-Api": {
        "AwsSolutions-IAM5": (
            "ses:ListEmailIdentities supports no resource-level permissions, so AWS "
            "requires '*' (used to avoid duplicate subscriptions and cap them at 50). "
            "ses:CreateEmailIdentity/TagResource are scoped to this account's SES identities "
            "(identity/*), because each subscriber's address names its own identity."
        ),
        "AwsSolutions-APIG1": (
            "Access logging IS enabled: JSON access logs to /aws/apigateway/civicshield-api "
            "(7 days), set on the CfnStage via a property override that cdk-nag cannot see."
        ),
        "AwsSolutions-APIG4": (
            "Read routes are a public, read-only dashboard feed by design. The routes "
            "that cause work (POST /api/cycle/run, /api/simulate, /api/warm) check a secret "
            "demo key (SSM SecureString, constant-time compare). /api/route is public but "
            "only calls the paid road router with the demo key. /api/subscribe is public "
            "but SES requires the address owner to click a verification link. All routes "
            "are throttled (5 rps, burst 10), and an IAM/JWT authorizer would require a "
            "sign-in flow the demo does not need."
        ),
    },
    "CivicShield-Web": {
        "AwsSolutions-S1": (
            "Static site bucket, private behind CloudFront OAC: access logs add cost only."
        ),
        "AwsSolutions-CFR1": "No geo restriction: a public academic demo.",
        "AwsSolutions-CFR2": (
            "No WAF: about USD 5+/month per web ACL, far above this project's budget."
        ),
        "AwsSolutions-CFR3": (
            "CloudFront standard logs add cost; CloudWatch metrics are enough for a demo."
        ),
        "AwsSolutions-CFR4": (
            "Uses the default *.cloudfront.net certificate, which does not allow pinning "
            "the minimum TLS version. A custom domain + ACM certificate would."
        ),
        "AwsSolutions-IAM5": (
            "BucketDeployment's CDK-managed helper needs object wildcards in the web bucket."
        ),
    },
    "CivicShield-Monitoring": {},
}


def suppress(stack: Stack) -> None:
    rules = {**COMMON, **BY_STACK.get(stack.stack_name, {})}
    NagSuppressions.add_stack_suppressions(
        stack, [NagPackSuppression(id=rule, reason=reason) for rule, reason in rules.items()]
    )
