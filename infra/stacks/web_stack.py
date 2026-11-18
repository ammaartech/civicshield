"""Web stack: private S3 bucket + CloudFront (Origin Access Control) for the
React dashboard, with /api/* routed to the HTTP API on the same domain.

Cost / security notes
- S3 stays private (Block Public Access on); only this distribution can read it, via OAC.
- PriceClass_200: includes India edge locations, excludes the priciest regions.
- Static assets are cached (Vite file names contain content hashes); /api/* is never
  cached. Each deploy invalidates "/*" (1,000 invalidation paths/month are free).
- Same-origin API: no CORS needed, and the API gets CloudFront's TLS + HTTP/2/3.
- The BucketDeployment's helper Lambda gets an explicit 7-day log group.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from aws_cdk import CfnOutput, Duration, RemovalPolicy, Stack
from aws_cdk import aws_cloudfront as cf
from aws_cdk import aws_cloudfront_origins as origins
from aws_cdk import aws_logs as logs
from aws_cdk import aws_s3 as s3
from aws_cdk import aws_s3_deployment as s3deploy
from aws_cdk import aws_ssm as ssm
from constructs import Construct

from . import SSM_PREFIX

DIST = Path(__file__).resolve().parents[2] / "web" / "dist"
PLACEHOLDER = (
    "<!doctype html><title>CivicShield</title>"
    "<p>Dashboard not built. Run <code>py tasks.py deploy-web</code>.</p>"
)


class WebStack(Stack):
    def __init__(self, scope: Construct, construct_id: str, *, api_domain: str, **kwargs: Any):
        super().__init__(scope, construct_id, **kwargs)

        bucket = s3.Bucket(
            self,
            "WebBucket",
            bucket_name=f"civicshield-web-{self.account}",
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            encryption=s3.BucketEncryption.S3_MANAGED,
            enforce_ssl=True,
            object_ownership=s3.ObjectOwnership.BUCKET_OWNER_ENFORCED,
            removal_policy=RemovalPolicy.DESTROY,  # `tasks.py destroy` empties it first
        )

        api_origin = origins.HttpOrigin(
            api_domain,
            protocol_policy=cf.OriginProtocolPolicy.HTTPS_ONLY,
            origin_ssl_protocols=[cf.OriginSslPolicy.TLS_V1_2],
        )
        self.distribution = cf.Distribution(
            self,
            "Dashboard",
            comment="CivicShield dashboard + /api",
            default_root_object="index.html",
            price_class=cf.PriceClass.PRICE_CLASS_200,
            http_version=cf.HttpVersion.HTTP2_AND_3,
            default_behavior=cf.BehaviorOptions(
                origin=origins.S3BucketOrigin.with_origin_access_control(bucket),
                viewer_protocol_policy=cf.ViewerProtocolPolicy.REDIRECT_TO_HTTPS,
                cache_policy=cf.CachePolicy.CACHING_OPTIMIZED,
                response_headers_policy=cf.ResponseHeadersPolicy.SECURITY_HEADERS,
                compress=True,
            ),
            additional_behaviors={
                "/api/*": cf.BehaviorOptions(
                    origin=api_origin,
                    viewer_protocol_policy=cf.ViewerProtocolPolicy.HTTPS_ONLY,
                    allowed_methods=cf.AllowedMethods.ALLOW_ALL,
                    cache_policy=cf.CachePolicy.CACHING_DISABLED,
                    origin_request_policy=cf.OriginRequestPolicy.ALL_VIEWER_EXCEPT_HOST_HEADER,
                    response_headers_policy=cf.ResponseHeadersPolicy.SECURITY_HEADERS,
                ),
            },
            error_responses=[
                # S3 answers 403 for unknown keys under OAC: serve the app shell instead.
                cf.ErrorResponse(http_status=403, response_http_status=200,
                                 response_page_path="/index.html", ttl=Duration.seconds(10)),
            ],  # fmt: skip
        )

        source = (
            s3deploy.Source.asset(str(DIST))
            if (DIST / "index.html").exists()
            else s3deploy.Source.data("index.html", PLACEHOLDER)
        )
        s3deploy.BucketDeployment(
            self,
            "DeployDashboard",
            sources=[source],
            destination_bucket=bucket,
            distribution=self.distribution,
            distribution_paths=["/*"],
            prune=True,
            memory_limit=256,
            log_group=logs.LogGroup(
                self,
                "DeployLogs",
                retention=logs.RetentionDays.ONE_WEEK,
                removal_policy=RemovalPolicy.DESTROY,
            ),
        )

        url = f"https://{self.distribution.distribution_domain_name}"
        ssm.StringParameter(
            self,
            "Param-web-url",
            parameter_name=f"{SSM_PREFIX}/web/url",
            string_value=url,
            tier=ssm.ParameterTier.STANDARD,
        )
        CfnOutput(self, "DashboardUrl", value=url)
