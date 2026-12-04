# CivicShield

**AWS-based, AI-powered urban flood impact and emergency healthcare accessibility prediction for Bengaluru.** BNMIT Cloud Computing mini project.

Every 15 minutes (or on demand) CivicShield gathers rainfall and simulated ward sensor readings, then:
1. predicts each of 30 wards' **flood probability** with an XGBoost model on **SageMaker Serverless Inference**;
2. reroutes emergency travel around flooded wards (Dijkstra over the ward road graph) to find each ward's **nearest *open* hospital and ETA**;
3. stores the results, emails **state-change alerts**, and shows everything on a live map dashboard.

It runs entirely on serverless AWS in `ap-south-1`, costs **$0 when idle**, and is fully reproducible (`make deploy`) and destroyable (`make destroy`).

**Live dashboard: https://civicshield-1.vercel.app**

![Architecture](docs/architecture.png)

> Synthetic, academic demo: the model is trained on physics-inspired synthetic data and the hospitals are fictional. It is not an official warning system. See `docs/report_notes.md`.

## AWS services, and why the cheaper option

| Need | Used | Rejected (cost trap) | Why |
|---|---|---|---|
| Sensor ingest | **AWS IoT Core** rule → Lambda | Kinesis Data Streams / Firehose | Kinesis bills per shard-hour (~USD 12/month per shard in ap-south-1, even idle). IoT Core bills per message, a fraction of a cent here. |
| Orchestration | **Step Functions Express** | Step Functions Standard | Express bills per request and duration (~USD 0.000001 per cycle). Standard bills per state transition, ~25× more for this 7-state flow. |
| Inference | **SageMaker Serverless Inference** (1024 MB, max concurrency 2) | Real-time endpoint (instance-backed), provisioned concurrency | The smallest real-time instance runs 24/7 (~USD 45+/month). Serverless bills only for inference time: idle costs nothing, one batched call per cycle. During a demo, a 5-minute keep-warm ping (~USD 0.001/day, off by default) avoids the ~11 s cold start instead of paying for provisioned concurrency. |
| Training | Local XGBoost (same script runs as a SageMaker script-mode job) | SageMaker Studio / notebook instances | Notebooks bill while left open. The account's SageMaker training quota is 0, so the launcher checks the quota and falls back to local training. |
| Storage | **DynamoDB** on-demand + TTL, **S3** (lifecycle: raw/ expires after 14 days) | RDS / Aurora / Redshift / OpenSearch | Databases bill per hour even idle. 30 wards × 96 cycles/day fits DynamoDB on-demand at about $0. |
| ETL | **Lambda** | Glue / EMR | Glue bills per DPU-hour with a 1-minute minimum. Feature-building 30 rows takes ~100 ms in Lambda. |
| API | **API Gateway HTTP API** + 1 Lambda | REST API | HTTP API is ~70% cheaper (USD 1.00 vs 3.50 per million) and has everything used here: throttling and Lambda proxy. |
| Networking | No VPC (public serverless endpoints with IAM) | NAT Gateway, VPC Lambdas, Elastic IPs | A NAT Gateway alone is ~USD 40/month in ap-south-1, idle or not. |
| Alerts | **Amazon SES** HTML email to verified subscribers, **SNS email** as the plain-text fallback (and for alarms) | SNS SMS, a third-party email API | SES is USD 0.10 per 1,000 emails, and the plain-text SNS path keeps alerts flowing if SES is not set up. SMS in India needs DLT registration and is paid per message. |
| Route to care | Dijkstra on the 30-ward graph picks the hospital; **AWS Location Service** (`geo-routes` CalculateRoutes) draws the road route around flooded wards | Google Maps / Mapbox APIs, a self-hosted routing server (OSRM on EC2) | Location Service bills per request (USD 0.50 per 1,000 routes), with no resource to create and nothing idle. A routing server would run 24/7. Without the demo key the API returns a free ward-to-ward route, so public visitors cannot run up cost. |
| Compute | **Lambda arm64**, 256 MB (measured peak 91–107 MB) | EC2, ECS/EKS, load balancers | Graviton is ~20% cheaper per GB-second. Everything here is event-driven. |
| Config & secrets | **SSM Parameter Store** (Standard tier) | Secrets Manager | Standard parameters are free. Secrets Manager is USD 0.40 per secret per month. |
| Observability | **CloudWatch** logs (7-day retention everywhere), 1 dashboard, 2 alarms | X-Ray, long log retention | Retention bounds log storage. 3 dashboards and 10 alarms are free. Powertools EMF metrics need no PutMetricData calls. |
| Dashboard hosting | **Vercel** free tier (static build, proxies `/api/*` to the HTTP API). CloudFront + private S3 is written and opt-in | n/a | CloudFront needs AWS account verification on this new account (see *Dashboard hosting*). |

Measured cost so far: Cost Explorer shows **under USD 0.01** for everything except an unrelated, since-deleted Aurora cluster (~USD 0.73). Billing data lags up to 24 h, so re-check with `make cost`.

## Quick start (fresh clone)
```sh
make setup                       # Windows: py tasks.py setup   (venv + deps + secret-scan hook)
make preflight                   # identity, budget, CDK bootstrap, tools
make deploy                      # every AWS stack + static data + model upload + demo key
make subscribe ARGS=you@example.com   # then click the confirmation email
make demo-on                     # optional: 15-minute schedule (turn off with demo-off)
```
The dashboard is live at https://civicshield-1.vercel.app and redeploys on every push to `main`. To run it locally against the live API: `make web-dev` (http://localhost:5173).
Run a scenario from the terminal: `make simulate ARGS=cloudburst && make cycle`. The live demo walkthrough is in [docs/demo_script.md](docs/demo_script.md).

## Teardown
```sh
make destroy            # type "destroy": empties buckets, cdk destroy on every stack, deletes the demo key
make teardown-check     # lists anything still tagged project=civicshield or named civicshield*
make destroy ARGS="--bootstrap"   # also removes the CDKToolkit bootstrap stack
```
The Vercel project is outside AWS: delete it in the Vercel dashboard (Project → Settings → Delete).

## Getting started

Works on **Windows, macOS and Linux**. Every task lives in `tasks.py` (standard library only); on macOS/Linux `make <task>` is a shortcut for the same thing.

| Task | Windows (PowerShell) | macOS / Linux |
|---|---|---|
| list tasks | `py tasks.py` | `make` |
| create `.venv` + install deps | `py tasks.py setup` | `make setup` |
| read-only AWS checks | `py tasks.py preflight` | `make preflight` |
| one-time CDK bootstrap (already done for this account) | `py tasks.py bootstrap` | `make bootstrap` |
| tests | `py tasks.py test` | `make test` |
| lint / auto-format | `py tasks.py lint` / `py tasks.py fmt` | `make lint` / `make fmt` |
| month-to-date cost | `py tasks.py cost` | `make cost` |
| scan for secrets | `py tasks.py scan-secrets` | `make scan-secrets` |
| block AI co-author lines (run by the `commit-msg` hook) | `py tasks.py check-commit-msg <file>` | `make check-commit-msg ARGS=<file>` |
| regenerate `graph.json` from `wards.json` | `py tasks.py build-graph` | `make build-graph` |
| CDK synth / diff (no AWS changes) | `py tasks.py synth` / `py tasks.py diff` | `make synth` / `make diff` |
| deploy data stack + seed static data | `py tasks.py deploy-data` | `make deploy-data` |
| re-upload static data only | `py tasks.py seed` | `make seed` |
| generate data + train the model locally | `py tasks.py train` | `make train` |
| score the committed model on a fresh hold-out set (and print the Bayes ceiling) | `py tasks.py evaluate` | `make evaluate` |
| SageMaker training job (quota-checked, dry run unless `--yes`) | `py tasks.py train-sagemaker` | `make train-sagemaker` |
| upload `model.tar.gz` to S3 (idempotent) | `py tasks.py upload-model` | `make upload-model` |
| upload model + deploy the serverless endpoint | `py tasks.py deploy-ml` | `make deploy-ml` |
| invoke the endpoint with all 30 wards, check + time it | `py tasks.py invoke --scenario cloudburst --repeat 5` | `make invoke ARGS="--scenario cloudburst --repeat 5"` |
| deploy the pipeline stack | `py tasks.py deploy-pipeline` | `make deploy-pipeline` |
| run one prediction cycle now | `py tasks.py cycle` | `make cycle` |
| enable / disable the 15-minute schedule | `py tasks.py demo-on` / `py tasks.py demo-off` | `make demo-on` / `make demo-off` |
| publish simulated sensor readings (cloud, no setup) | `py tasks.py simulate cloudburst` | `make simulate ARGS=cloudburst` |
| subscribe an email to alerts | `py tasks.py subscribe you@example.com` | `make subscribe ARGS=you@example.com` |
| send HTML alerts via SES (sender + map link) | `py tasks.py alert-sender you@example.com https://your-dashboard` | `make alert-sender ARGS="you@example.com https://your-dashboard"` |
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
| deploy the CloudWatch dashboard + alarms | `py tasks.py deploy-monitoring` | `make deploy-monitoring` |
| redraw `docs/architecture.png` | `py tasks.py diagram` | `make diagram` |
| regenerate the dashboard's ward shapes | `py tasks.py build-cells` | `make build-cells` |
| **delete everything** (asks for confirmation) | `py tasks.py destroy` | `make destroy` |
| list leftovers after teardown | `py tasks.py teardown-check` | `make teardown-check` |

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

## Dashboard
The dashboard (`web/`, React + Vite + Leaflet) is a static site, live at **https://civicshield-1.vercel.app**.

On a laptop or desktop it fits one screen: the headline, four KPI cards and the map stay in view, and only the side column scrolls. The side column has three tabs:
- **Ward & route**: click a ward (or drop a pin) for its flood chance, normal vs flood-time ETA, the recommended hospital and a 24 h history. The route to care is drawn on the map around flooded wards.
- **Operator**: demo controls (Run simulation, Cycle on live weather) behind the demo key (`py tasks.py api-key`), and email sign-up for alerts. Amazon SES sends a verification link first; the account is in the SES sandbox, so only verified addresses receive mail.
- **Alerts**: the feed of state changes. Clicking one opens that ward.

The map toggles between **Flood risk** and **Hospital access**, and hospitals grey out when their ward floods. Data refreshes every 30 s. On phones the layout stacks vertically.

### Hosting
The dashboard calls the API at the relative path `/api`, so the page and the API always share one origin. There is no CORS configuration at all, and the demo key travels only in a request header (`x-demo-key`), never in the JS bundle.

- **Vercel (live).** `web/vercel.json` tells Vercel how to build `web/` and proxies `/api/*` to the HTTP API in ap-south-1. Every push to `main` redeploys. To set it up again (e.g. in another Vercel account): at vercel.com/new, import the GitHub repo and choose **Import single project** on the `web` (Vite) app, so **Root Directory = `web`**. Ignore Vercel's "Services" suggestion: the Python at the repo root is AWS code, not a Vercel app. No environment variables are needed. If the API stack is ever recreated (new API id), run `py tasks.py vercel-config` and commit.
- **CloudFront (all-AWS, opt-in).** `infra/stacks/web_stack.py` hosts it from a private S3 bucket behind CloudFront with Origin Access Control, and routes `/api/*` to the API. New AWS accounts must be verified by AWS Support before they can create CloudFront distributions, and this account is not yet. After verification: `py tasks.py deploy-web`.
- **Local.** `py tasks.py web-dev` serves the dashboard at http://localhost:5173, proxying `/api` to the deployed API.

## Simulated sensors (no hardware)
There are no physical sensors. Two software stand-ins publish the same readings (water level, rain-gauge totals, drain blockage) to the IoT topic `civicshield/sensors/<WARD>`:
- **Cloud publisher** (`simulate` task, and the dashboard's **Run simulation** button): a Lambda publishes to IoT Core. Nothing to set up.
- **Laptop device** (`sim` task, optional): a real MQTT client using mutual TLS on port 8883 with the thing's X.509 certificate. `sim-setup` creates the private key locally (gitignored, never uploaded) and a CSR (`simulator/device.csr`, public, committed). The pipeline stack issues the certificate from that CSR, so the certificate stays under IaC. Other teammates can use the cloud publisher, or run `sim-setup` themselves.

Scenarios: `clear`, `moderate`, `heavy`, `cloudburst`. A cloudburst is local: by default it hits the south-east cell (Bellandur, Varthur, HSR, Koramangala, BTM, Marathahalli, Sarjapur Road, Mahadevapura), and the rest of the city gets moderate rain. Readings older than 30 minutes are ignored, so send `clear` to reset the map.

## Quality
- `make test`: pytest + moto (no AWS calls), **142 tests, 95% coverage** of `src/`, with an 80% floor enforced.
- `make lint`: ruff + black.
- `make synth`: CDK synth with **cdk-nag (AwsSolutions)** on every stack. Every remaining finding has a written reason in `infra/stacks/nag.py`, and a test fails on any new one.
- Least-privilege IAM: one role per function, scoped to exact ARNs. The only `*` resources are actions AWS requires on `*` (documented in `nag.py`).

## Continuous integration
`.github/workflows/ci.yml` runs setup, lint and tests on Windows (with and without uv) and Linux on every push to `main` and every pull request. It uses no AWS credentials.

## Cost guardrails
- AWS Budget `civicshield-monthly`: USD 30/month, credits excluded (so it tracks real usage against the credit balance).
- `tasks.py cost` prints month-to-date usage before credits.
- Every resource is tagged `project=civicshield`, `env=demo`, `owner=faisal`.
