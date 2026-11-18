# CivicShield

AWS-based, AI-powered urban flood impact and emergency healthcare accessibility prediction for Bengaluru (BNMIT Cloud Computing mini project).

Status: **Phase 2 (ML) done**: `CivicShield-Data` (S3, DynamoDB, SSM) and `CivicShield-ML` (XGBoost flood model on a SageMaker **Serverless** endpoint, `civicshield-flood-xgb`, 1024 MB) are deployed. The model is trained locally because this account's SageMaker training quota is 0; see `docs/report_notes.md`. Full deploy, demo, teardown and cost docs land in Phase 6. `CLAUDE.md` is the build spec.

## Getting started

Works on **Windows, macOS and Linux**. Every task lives in `tasks.py` (standard library only); on macOS/Linux `make <task>` is a shortcut for the same thing.

| Task | Windows (PowerShell) | macOS / Linux |
|---|---|---|
| list tasks | `py tasks.py` | `make` |
| create `.venv` + install deps | `py tasks.py setup` | `make setup` |
| read-only AWS checks | `py tasks.py preflight` | `make preflight` |
| tests | `py tasks.py test` | `make test` |
| lint / auto-format | `py tasks.py lint` / `py tasks.py fmt` | `make lint` / `make fmt` |
| month-to-date cost | `py tasks.py cost` | `make cost` |
| scan for secrets | `py tasks.py scan-secrets` | `make scan-secrets` |
| regenerate `graph.json` from `wards.json` | `py tasks.py build-graph` | `make build-graph` |
| CDK synth / diff (no AWS changes) | `py tasks.py synth` / `py tasks.py diff` | `make synth` / `make diff` |
| deploy data stack + seed static data | `py tasks.py deploy-data` | `make deploy-data` |
| re-upload static data only | `py tasks.py seed` | `make seed` |
| generate data + train the model locally | `py tasks.py train` | `make train` |
| score the committed model on a fresh hold-out set | `py tasks.py evaluate` | `make evaluate` |
| SageMaker training job (quota-checked, dry run unless `--yes`) | `py tasks.py train-sagemaker` | `make train-sagemaker` |
| upload `model.tar.gz` to S3 (idempotent) | `py tasks.py upload-model` | `make upload-model` |
| upload model + deploy the serverless endpoint | `py tasks.py deploy-ml` | `make deploy-ml` |
| invoke the endpoint with all 30 wards, check + time it | `py tasks.py invoke --scenario cloudburst --repeat 5` | `make invoke ARGS="--scenario cloudburst --repeat 5"` |

You never need to activate the venv: `tasks.py` always uses `.venv` directly. Extra arguments after the task name are passed to the underlying script (`make` users pass them as `ARGS="..."`).

### 1. Install the tools

**Windows** (PowerShell; `winget` ships with Windows 10/11):
```powershell
winget install Git.Git Amazon.AWSCLI OpenJS.NodeJS.LTS astral-sh.uv Python.Python.3.12
# close and reopen the terminal so PATH updates, then:
npm install -g aws-cdk
git config --global core.longpaths true   # CDK/node_modules paths can exceed 260 chars
```

**macOS**: install [AWS CLI v2](https://aws.amazon.com/cli/), [Node LTS](https://nodejs.org), [uv](https://docs.astral.sh/uv/), then `npm install -g aws-cdk`.

Versions: Python 3.12 (uv downloads it automatically if missing), Node 20+, AWS CDK v2, AWS CLI v2. Docker is not needed.

### 2. AWS credentials

Each teammate needs their **own IAM user** in the project account (ask the account owner; never share access keys). Then:
```sh
aws configure --profile civicshield
# Default region name: ap-south-1    Default output format: json
```
`tasks.py` always uses profile `civicshield` in `ap-south-1` and ignores `AWS_ACCESS_KEY_ID`/`AWS_PROFILE` from your shell, so it cannot hit a different AWS account by accident. If your local profile has another name, set `CIVICSHIELD_AWS_PROFILE`.

Never commit credentials. `.gitignore` already blocks `.env`, `*.pem`, `*.key`, certs and `*credentials*.csv`, and `setup` installs a git pre-commit hook that refuses any commit containing AWS keys, private keys, GitHub tokens or those file types. CI runs the same scan.

### 3. Set up and check
```sh
py tasks.py setup        # macOS/Linux: make setup
py tasks.py preflight    # macOS/Linux: make preflight
```
`preflight` should print the project account ID (the same one in your IAM sign-in URL), the `civicshield-monthly` budget and `CREATE_COMPLETE` for CDKToolkit.

### Windows notes
- If you want to activate the venv in PowerShell (optional): `.venv\Scripts\Activate.ps1`. If that is blocked, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once.
- Line endings are normalised by `.gitattributes`, so it does not matter what `core.autocrlf` is set to.
- In VS Code, pick `.venv\Scripts\python.exe` as the interpreter.

## Continuous integration
`.github/workflows/ci.yml` runs setup, lint and tests on Windows (with and without uv) and Linux on every push to `main` and every pull request. It uses no AWS credentials.

## Cost guardrails
- AWS Budget `civicshield-monthly`: USD 30/month, credits excluded (so it tracks real usage against the credit balance).
- `tasks.py cost` prints month-to-date usage before credits.
- Every resource is tagged `project=civicshield`, `env=demo`, `owner=faisal`.
