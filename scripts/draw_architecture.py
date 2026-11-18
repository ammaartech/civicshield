"""Draw docs/architecture.png (matplotlib only; the `diagrams` package needs a
Graphviz install, which this project avoids so every OS can regenerate it).

Usage: py tasks.py diagram
"""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "docs" / "architecture.png"

BG, INK, MUTED = "#07101f", "#d6e6ff", "#7088ab"
GROUPS = {  # name: (x, y, w, h, colour)
    "SOURCES": (0.2, 0.6, 2.6, 6.6, "#7088ab"),
    "INGEST": (3.2, 4.4, 2.8, 2.8, "#2ee6ff"),
    "PREDICT CYCLE (Step Functions EXPRESS)": (3.2, 0.6, 8.4, 3.4, "#ffb020"),
    "STORE": (6.4, 4.4, 2.6, 2.8, "#2bd99f"),
    "SERVE": (9.4, 4.4, 2.2, 2.8, "#ff7ad9"),
    "OBSERVE": (12.0, 0.6, 2.0, 6.6, "#9aa7ff"),
}
BOXES = {  # id: (x, y, label, group colour)
    "sim": (1.5, 6.3, "Sensor simulator\n(laptop MQTT/TLS\nor dashboard button)", "#7088ab"),
    "meteo": (1.5, 4.3, "Open-Meteo API\n(free weather,\n1 batched call)", "#7088ab"),
    "user": (
        1.5,
        2.2,
        "Browser dashboard\nReact + Leaflet (Vercel)\ncalls /api -> HTTP API",
        "#7088ab",
    ),
    "iot": (4.6, 6.3, "AWS IoT Core\nthing + X.509\nrule: sensors/+", "#2ee6ff"),
    "ingest": (4.6, 5.0, "λ ingest_sensor", "#2ee6ff"),
    "sched": (4.0, 3.0, "EventBridge\nScheduler 15 min\n(off by default)", "#ffb020"),
    "w": (4.1, 1.5, "λ fetch\nweather", "#ffb020"),
    "f": (5.7, 1.5, "λ build\nfeatures", "#ffb020"),
    "m": (7.3, 1.5, "λ invoke\nmodel", "#ffb020"),
    "a": (8.9, 1.5, "λ access-\nibility\n(Dijkstra)", "#ffb020"),
    "p": (10.5, 1.5, "λ persist\n& alert", "#ffb020"),
    "sm": (7.3, 3.0, "SageMaker\nServerless\nXGBoost 1024 MB", "#ffb020"),
    "s3": (7.7, 6.3, "S3 data bucket\nraw/ static/\nmodels/", "#2bd99f"),
    "ddb": (7.7, 5.0, "DynamoDB\nWardRisk\nCycleRuns", "#2bd99f"),
    "api": (
        10.5,
        6.3,
        "API Gateway HTTP API\n+ λ api (dashboard,\nrun cycle, simulate)",
        "#ff7ad9",
    ),
    "sns": (10.5, 5.0, "SNS email\nalerts", "#ff7ad9"),
    "cw": (13.0, 5.2, "CloudWatch\nLogs (7 d)\ndashboard", "#9aa7ff"),
    "alarm": (13.0, 2.6, "Alarms:\ncycle failed,\nmodel fallback", "#9aa7ff"),
}
ARROWS = [
    ("sim", "iot", ""),
    ("iot", "ingest", "rule"),
    ("ingest", "s3", ""),
    ("meteo", "w", ""),
    ("sched", "w", "start"),
    ("w", "f", ""),
    ("f", "m", ""),
    ("m", "a", ""),
    ("a", "p", ""),
    ("m", "sm", "1 CSV call"),
    ("p", "ddb", "batch write"),
    ("p", "sns", "on change"),
    ("api", "ddb", "read"),
    ("alarm", "sns", ""),
    ("f", "s3", "read"),
    ("cw", "alarm", ""),
]
BW, BH = 1.45, 0.95


def main() -> None:
    fig, ax = plt.subplots(figsize=(15, 8), dpi=150)
    fig.patch.set_facecolor(BG)
    ax.set_facecolor(BG)
    ax.set_xlim(0, 14.2)
    ax.set_ylim(0, 7.9)
    ax.axis("off")

    for name, (x, y, w, h, c) in GROUPS.items():
        ax.add_patch(
            FancyBboxPatch(
                (x, y),
                w,
                h,
                boxstyle="round,pad=0.02,rounding_size=0.15",
                fc=c + "14",
                ec=c,
                lw=1.2,
                ls="--",
            )
        )
        ax.text(x + 0.12, y + h - 0.22, name, color=c, fontsize=9, fontweight="bold")

    for bx, by, label, c in BOXES.values():
        ax.add_patch(
            FancyBboxPatch(
                (bx - BW / 2, by - BH / 2),
                BW,
                BH,
                boxstyle="round,pad=0.02,rounding_size=0.1",
                fc="#0b1628",
                ec=c,
                lw=1.6,
            )
        )
        ax.text(bx, by, label, ha="center", va="center", color=INK, fontsize=7.4, linespacing=1.15)

    for a, b, label in ARROWS:
        (x1, y1, *_), (x2, y2, *_) = BOXES[a], BOXES[b]
        arrow = FancyArrowPatch(
            (x1, y1),
            (x2, y2),
            arrowstyle="-|>",
            mutation_scale=11,
            color=MUTED,
            lw=1.1,
            shrinkA=30,
            shrinkB=30,
            connectionstyle="arc3,rad=0.06",
        )
        ax.add_patch(arrow)
        if label:
            ax.text(
                (x1 + x2) / 2,
                (y1 + y2) / 2 + 0.12,
                label,
                ha="center",
                color=MUTED,
                fontsize=6.5,
                style="italic",
            )

    ax.text(
        0.2,
        7.55,
        "CivicShield: AWS serverless flood-impact & healthcare-access prediction",
        color=INK,
        fontsize=14,
        fontweight="bold",
    )
    ax.text(
        0.2,
        7.28,
        "ap-south-1 · all serverless, $0 when idle · no Kinesis / RDS / Glue / "
        "real-time endpoint / NAT · every resource in CDK",
        color=MUTED,
        fontsize=8.5,
    )
    ax.text(
        0.2,
        0.2,
        "Retries + Catch -> SNS failure email on every step. Lambdas: Python 3.12, "
        "arm64, 256 MB, no VPC.",
        color=MUTED,
        fontsize=7.5,
    )
    OUT.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT, facecolor=BG, bbox_inches="tight")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
