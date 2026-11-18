# CivicShield

AWS-based, AI-powered urban flood impact and emergency healthcare accessibility prediction for Bengaluru (BNMIT Cloud Computing mini project).

Status: **Phase 0 (pre-flight) only.** Full setup, deploy, demo, teardown and cost docs land in Phase 6. See `CLAUDE.md` for the build spec.

## Prerequisites
- AWS CLI v2 with profile `civicshield` (region `ap-south-1`)
- Python 3.12 (via `uv`), Node LTS, AWS CDK v2, git
- `~/.local/bin` and `~/.local/node/bin` on `PATH`

```sh
make setup      # .venv + dev deps
make preflight  # read-only account checks
make cost       # month-to-date cost, credits excluded
```
