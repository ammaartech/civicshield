# CivicShield

AWS-based, AI-powered urban flood impact and emergency healthcare accessibility prediction for Bengaluru (BNMIT Cloud Computing mini project).

Status: **Phase 4 (API + dashboard) done**. Deployed on AWS: `CivicShield-Data`, `CivicShield-ML` (XGBoost on SageMaker **Serverless**), `CivicShield-Pipeline` (IoT Core, Step Functions Express, Scheduler, SNS) and `CivicShield-Api` (HTTP API). The React dashboard runs locally with `py tasks.py web-dev` and is hosted on **Vercel** (see *Dashboard hosting*). `CLAUDE.md` is the build spec.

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
| deploy the pipeline stack | `py tasks.py deploy-pipeline` | `make deploy-pipeline` |
| run one prediction cycle now | `py tasks.py cycle` | `make cycle` |
| enable / disable the 15-minute schedule | `py tasks.py demo-on` / `py tasks.py demo-off` | `make demo-on` / `make demo-off` |
| publish simulated sensor readings (cloud, no setup) | `py tasks.py simulate cloudburst` | `make simulate ARGS=cloudburst` |
| subscribe an email to alerts | `py tasks.py subscribe you@example.com` | `make subscribe ARGS=you@example.com` |
| optional laptop MQTT simulator: one-time key/cert setup | `py tasks.py sim-setup` | `make sim-setup` |
| optional laptop MQTT simulator | `py tasks.py sim --scenario cloudburst` | `make sim ARGS="--scenario cloudburst"` |
| deploy the HTTP API stack (+ create the demo key) | `py tasks.py deploy-api` | `make deploy-api` |
| show / rotate the dashboard demo key | `py tasks.py api-key` / `py tasks.py api-key --rotate` | `make api-key` / `make api-key ARGS=--rotate` |
| run the dashboard locally against the live API | `py tasks.py web-dev` | `make web-dev` |
| build the dashboard (`web/dist`) | `py tasks.py web-build` | `make web-build` |
| regenerate `web/vercel.json` from the API stack | `py tasks.py vercel-config` | `make vercel-config` |
| CloudFront hosting (only after AWS account verification) | `py tasks.py deploy-web` | `make deploy-web` |
| deploy every AWS stack from a fresh clone | `py tasks.py deploy` | `make deploy` |
| print the API URL | `py tasks.py url` | `make url` |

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

## Dashboard hosting
The dashboard (`web/`, React + Vite + Leaflet) is a static site. It calls the API at the relative path `/api`, so the page and the API always share one origin. There is no CORS configuration at all, and the demo key travels only in a request header (`x-demo-key`), never in the JS bundle.

- **Vercel (current).** `web/vercel.json` tells Vercel to build `web/` and to proxy `/api/*` to the HTTP API in ap-south-1. One-time setup: at vercel.com/new, import the GitHub repo and set **Root Directory = `web`**. After that, every push to `main` redeploys. If the API stack is ever recreated (new API id), run `py tasks.py vercel-config` and commit.
- **CloudFront (all-AWS, written but not deployed).** `infra/stacks/web_stack.py` hosts it from a private S3 bucket behind CloudFront with Origin Access Control, and routes `/api/*` to the API. New AWS accounts must be verified by AWS Support before they can create CloudFront distributions, and this account is not yet. After verification: `py tasks.py deploy-web`.
- **Local.** `py tasks.py web-dev` serves the dashboard at http://localhost:5173, proxying `/api` to the deployed API.

The Operator panel (Simulate sensors / Run cycle now) asks for the demo key once: get it with `py tasks.py api-key`. Anyone can subscribe an email to alerts; SNS sends a confirmation link first.

## Simulated sensors (no hardware)
There are no physical sensors. Two software stand-ins publish the same readings (water level, rain-gauge totals, drain blockage) to the IoT topic `civicshield/sensors/<WARD>`:
- **Cloud publisher** (`simulate` task, and the dashboard's "Simulate scenario" button): a Lambda publishes to IoT Core. Nothing to set up.
- **Laptop device** (`sim` task, optional): a real MQTT client using mutual TLS on port 8883 with the thing's X.509 certificate. `sim-setup` creates the private key locally (gitignored, never uploaded) and a CSR (`simulator/device.csr`, public, committed). The pipeline stack issues the certificate from that CSR, so the certificate stays under IaC. Other teammates can use the cloud publisher, or run `sim-setup` themselves.

Scenarios: `clear`, `moderate`, `heavy`, `cloudburst`. A cloudburst is local: by default it hits the south-east cell (Bellandur, Varthur, HSR, Koramangala, BTM, Marathahalli, Sarjapur Road, Mahadevapura), and the rest of the city gets moderate rain. Readings older than 30 minutes are ignored, so send `clear` to reset the map.

## Continuous integration
`.github/workflows/ci.yml` runs setup, lint and tests on Windows (with and without uv) and Linux on every push to `main` and every pull request. It uses no AWS credentials.

## Cost guardrails
- AWS Budget `civicshield-monthly`: USD 30/month, credits excluded (so it tracks real usage against the credit balance).
- `tasks.py cost` prints month-to-date usage before credits.
- Every resource is tagged `project=civicshield`, `env=demo`, `owner=faisal`.
