"""One-time setup for the OPTIONAL laptop sensor simulator (MQTT over TLS, X.509).

1. Creates an EC P-256 private key in simulator/certs/device.key (gitignored,
   never leaves this machine) and a CSR in simulator/device.csr. The CSR holds
   only the public key, so it is committed: the pipeline stack issues the
   certificate from it, keeping the certificate under IaC.
2. Downloads Amazon Root CA 1 (to verify the IoT endpoint's TLS certificate).
3. After `deploy-pipeline`, fetches the issued certificate PEM to
   simulator/certs/device.crt.

The dashboard's "Simulate scenario" button does NOT need any of this.

Usage: py tasks.py sim-setup   (runs: keys -> deploy-pipeline -> fetch cert)
"""

from __future__ import annotations

import sys
import urllib.request
from pathlib import Path

import boto3
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

ROOT = Path(__file__).resolve().parents[1]
CERTS = ROOT / "simulator" / "certs"
KEY, CRT, CA = CERTS / "device.key", CERTS / "device.crt", CERTS / "AmazonRootCA1.pem"
CSR = ROOT / "simulator" / "device.csr"
ROOT_CA_URL = "https://www.amazontrust.com/repository/AmazonRootCA1.pem"
THING = "civicshield-sensor-sim"


def make_keys() -> None:
    CERTS.mkdir(parents=True, exist_ok=True)
    if KEY.exists() and CSR.exists():
        print(f"key + CSR already exist ({KEY.name}, {CSR.name})")
    else:
        key = ec.generate_private_key(ec.SECP256R1())
        KEY.write_bytes(
            key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            )
        )
        KEY.chmod(0o600)
        csr = (
            x509.CertificateSigningRequestBuilder()
            .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, THING)]))
            .sign(key, hashes.SHA256())
        )
        CSR.write_bytes(csr.public_bytes(serialization.Encoding.PEM))
        print(f"created {KEY} (private, gitignored) and {CSR} (public, commit it)")
    if not CA.exists():
        with urllib.request.urlopen(ROOT_CA_URL, timeout=10) as resp:  # noqa: S310
            CA.write_bytes(resp.read())
        print(f"downloaded {CA.name}")


def fetch_cert() -> None:
    cfn = boto3.client("cloudformation")
    outputs = cfn.describe_stacks(StackName="CivicShield-Pipeline")["Stacks"][0]["Outputs"]
    by_key = {o["OutputKey"]: o["OutputValue"] for o in outputs}
    cert_id = by_key.get("SimCertificateId")
    if not cert_id:
        sys.exit("no SimCertificateId output: was simulator/device.csr present at deploy time?")
    pem = boto3.client("iot").describe_certificate(certificateId=cert_id)
    CRT.write_text(pem["certificateDescription"]["certificatePem"], encoding="utf-8")
    print(f"wrote {CRT} (certificate {cert_id[:12]}...)")


if __name__ == "__main__":
    {"keys": make_keys, "fetch": fetch_cert}[sys.argv[1]]()
