"""Write web/vercel.json: Vercel hosting config for the dashboard.

Vercel serves the static build and proxies /api/* to the CivicShield HTTP API
(API Gateway in ap-south-1), so the browser only ever talks to one origin: no
CORS, and the demo key is sent only in a request header, never baked into JS.
The API domain is read from the CivicShield-Api stack output. Re-run (and commit)
after the API stack is recreated, e.g. after a destroy + deploy.

Usage: py tasks.py vercel-config
"""

from __future__ import annotations

import json
from pathlib import Path

import boto3

OUT = Path(__file__).resolve().parents[1] / "web" / "vercel.json"
SECURITY_HEADERS = [
    {"key": "X-Content-Type-Options", "value": "nosniff"},
    {"key": "X-Frame-Options", "value": "DENY"},
    {"key": "Referrer-Policy", "value": "strict-origin-when-cross-origin"},
    {"key": "Strict-Transport-Security", "value": "max-age=31536000; includeSubDomains"},
    {"key": "Permissions-Policy", "value": "camera=(), microphone=(), geolocation=(self)"},
]


def api_domain() -> str:
    outputs = boto3.client("cloudformation").describe_stacks(StackName="CivicShield-Api")["Stacks"][
        0
    ]["Outputs"]
    return next(o["OutputValue"] for o in outputs if o["OutputKey"] == "ApiDomain")


def config(domain: str) -> dict:
    return {
        "$schema": "https://openapi.vercel.sh/vercel.json",
        "framework": "vite",
        "installCommand": "npm ci --no-fund --no-audit",
        "buildCommand": "npm run build",
        "outputDirectory": "dist",
        "rewrites": [
            {"source": "/api/:path*", "destination": f"https://{domain}/api/:path*"},
        ],
        "headers": [
            {"source": "/(.*)", "headers": SECURITY_HEADERS},
            {
                "source": "/assets/(.*)",
                "headers": [
                    {"key": "Cache-Control", "value": "public, max-age=31536000, immutable"}
                ],
            },
        ],
    }


def main() -> None:
    domain = api_domain()
    OUT.write_text(json.dumps(config(domain), indent=2) + "\n", encoding="utf-8")
    print(f"wrote {OUT} (/api/* -> https://{domain})")


if __name__ == "__main__":
    main()
