"""Thresholds from CLAUDE.md Section 5.3."""

from __future__ import annotations

import pytest

from shared.constants import access_for, level_for


@pytest.mark.parametrize(
    "prob, level",
    [(0.0, "LOW"), (0.349, "LOW"), (0.35, "MEDIUM"), (0.599, "MEDIUM"), (0.6, "HIGH"),
     (0.799, "HIGH"), (0.8, "SEVERE"), (1.0, "SEVERE")],
)  # fmt: skip
def test_level_bands(prob: float, level: str) -> None:
    assert level_for(prob) == level


@pytest.mark.parametrize(
    "eta, access",
    [(0.0, "GOOD"), (15.0, "GOOD"), (15.1, "STRAINED"), (30.0, "STRAINED"),
     (30.1, "CRITICAL"), (200.0, "CRITICAL"), (None, "CUT_OFF")],
)  # fmt: skip
def test_access_bands(eta: float | None, access: str) -> None:
    assert access_for(eta) == access
