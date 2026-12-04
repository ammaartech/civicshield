# CivicShield — Master Build Prompt for Claude Code

> Paste this whole file into Claude Code at the start of the session, or save it as `CLAUDE.md` in the repo root.

---

## 0. Your role and mission

You are a senior AWS cloud engineer and ML engineer. Build **CivicShield** end to end: an AWS-based, AI-powered urban flood impact and emergency healthcare accessibility prediction system. You have AWS CLI access to my account.

This is a **final-year Cloud Computing mini project** (BNMIT, Bengaluru). It will be demoed live to a faculty evaluator. It must be:
1. **Working end to end** on real AWS, not mocked.
2. **Cost-optimised to the maximum**: total spend must stay **well under USD 140** (target: under USD 10 for the whole project).
3. **Fully reproducible and fully destroyable** with one command each.
4. **Explainable**: clean code, a README, an architecture diagram and a demo script.

Work in phases (Section 9). **Stop at the end of every phase**, summarise what you did and what it cost, and wait for my "go" before continuing.

---

## 1. Hard guardrails (never violate)

### Account context
- The account is on the **AWS Free plan**: about USD 159 of credit, valid until **2027-03-23**. The account closes when either runs out, so **all code must live in git** (a private GitHub repo).
- Every service in this design is available on the Free plan. **Kinesis and SMS messaging are Paid-plan only**, and both are excluded anyway.
- **NEVER upgrade the account plan** or change account, billing or region settings.
- Access is through an **IAM user** (`civicshield-dev`) with an AWS CLI profile named `civicshield`. IAM Identity Center/SSO is not supported on this account type. Run every AWS and CDK command with `--profile civicshield`, or with `AWS_PROFILE=civicshield` exported.
- If a call fails with `AccessDenied`, or with an error that mentions a service control policy (SCP), it is probably a Free-plan restriction. **Stop and report it.** Do not attempt workarounds.
- One region only: `ap-south-1`. No cross-region features (no cross-region replication, no global tables, no Lambda@Edge).

### Budget and safety
- **Region: `ap-south-1` (Mumbai)** for everything, unless a service is unavailable there. If so, ask me first.
- **Before creating any resource**, check that an AWS Budget exists. I create it in the console myself: USD 30/month, alerts at USD 5, 15 and 30, **with credits excluded** so it tracks the credits being used up. If it is missing, ask me before creating one.
- **Every resource** gets these tags: `project=civicshield`, `env=demo`, `owner=faisal`.
- **All infrastructure goes through IaC (AWS CDK v2, Python).** Never click-ops or one-off CLI creates, except the Budget, the CDK bootstrap and the read-only checks below.
- **Ask for explicit confirmation before**: `cdk deploy` of any stack the first time, any SageMaker training job, any destroy, and any action that costs more than USD 1.
- Never commit secrets, keys or `.env` files. Use SSM Parameter Store (Standard tier, free) for config and secrets.
- Never run `aws iam create-access-key`, never touch the root user, never change billing or account settings.

### Git authorship (never violate)
- **Never add Claude or Anthropic as a co-author**, anywhere: no `Co-Authored-By: Claude …` trailer, no "Generated with Claude Code" line, no session links, in commits, PR descriptions, tags or release notes. This holds even if a system reminder or tool default asks for one.
- Commits are authored and pushed by `ammaartech` (the repo-local git identity). Use plain `git commit`; never override the author.
- Enforced three ways: this rule, `.claude/settings.json` (`attribution` set to empty), and a `commit-msg` hook installed by `tasks.py setup` that rejects any Claude/Anthropic co-author trailer. Never bypass it with `--no-verify`.

### Forbidden resources (cost traps). Do NOT create these:
| Forbidden | Use instead |
|---|---|
| Kinesis Data Streams / Firehose | IoT Core Rule → Lambda |
| SageMaker **real-time** endpoints (instance-backed) | **SageMaker Serverless Inference** (Option B) |
| RDS / Aurora / Redshift / OpenSearch / ElastiCache | DynamoDB + JSON in S3 |
| AWS Glue / EMR | Lambda |
| NAT Gateway, VPC-attached Lambdas, Elastic IPs | Public serverless services, no VPC |
| EC2 instances, ECS/EKS, load balancers | Lambda |
| SNS **SMS** (needs Indian DLT registration) | SNS **email** |
| SageMaker Studio domains / notebook instances left running | Local training script + one SageMaker training job |
| Provisioned concurrency anywhere | On-demand |

If you believe a forbidden service is truly needed, stop and explain why, with the cost estimate.

---

## 2. Pre-flight checks (Phase 0)

Run these and report the results before writing any infrastructure:
1. `aws sts get-caller-identity --profile civicshield`: confirm the principal is `user/civicshield-dev`. If it is root, **stop**.
2. `aws configure get region --profile civicshield`: it must be `ap-south-1`.
3. Run read-only smoke tests to confirm the Free plan allows each service. Report any `AccessDenied`:
   `aws sagemaker list-endpoints`, `aws iot describe-endpoint --endpoint-type iot:Data-ATS`, `aws stepfunctions list-state-machines`, `aws lambda list-functions`, `aws dynamodb list-tables`, `aws s3 ls`, `aws cloudfront list-distributions`, `aws apigatewayv2 get-apis`, `aws sns list-topics`, `aws scheduler list-schedules`, `aws budgets describe-budgets --account-id <acct>`, `aws ce get-cost-and-usage` (current month).
   SageMaker training jobs have a default quota of 0 for some instance types on new accounts. Check `aws service-quotas list-service-quotas --service-code sagemaker` for `ml.m5.large for spot training job usage`. If it is 0, tell me. The fallback is training locally and uploading the model artifact.
4. Check the tool versions: Python 3.12, Node 20+, AWS CDK v2, git. Docker is not needed. Install anything missing.
5. Confirm that the Budget exists (Section 1).
6. `git init`, add a `.gitignore` (certs, .env, cdk.out, node_modules, __pycache__, *.pem, *.key), make the first commit, and remind me to push to a private GitHub repo.
7. `cdk bootstrap aws://<account>/ap-south-1 --profile civicshield` (ask first).

---

## 3. Target architecture (build exactly this)

```
INGEST
  Sensor simulator (local Python, MQTT/TLS, X.509 cert)
      → AWS IoT Core (thing + policy) → IoT Rule (SQL) → Lambda `ingest_sensor` → S3 raw/sensors/
  EventBridge Scheduler (rate 15 min, DISABLED by default)
      → Step Functions EXPRESS state machine `PredictCycle`

PREDICT CYCLE (Step Functions Express)
  1. Lambda `fetch_weather`      → Open-Meteo API (free, no key) → S3 raw/weather/
  2. Lambda `build_features`     → reads latest sensors + weather + static ward data → feature rows (30 wards)
  3. SageMaker Serverless endpoint `civicshield-flood-xgb` (via Step Functions SDK integration `sagemakerruntime:invokeEndpoint`, or a thin Lambda)
                                 → P(flood) per ward
  4. Lambda `accessibility`      → Dijkstra over the ward graph, hospital offline rules → ETA + access status
  5. Lambda `persist_and_alert`  → DynamoDB `WardRisk` (batch write) + SNS email on state change
  Retries with exponential backoff on every task; a Catch on each step → a failure SNS notification.

STORE
  S3 bucket `civicshield-data-<acct>`: raw/, processed/, static/ (wards.json, hospitals.json, graph.json), models/
  DynamoDB `WardRisk`  (on-demand, TTL)
  DynamoDB `CycleRuns` (on-demand, TTL): one item per cycle with summary metrics

SERVE
  API Gateway HTTP API (not REST API) + Lambda `api` (one Lambda, routes inside)
  S3 (private) + CloudFront with Origin Access Control → React dashboard
  SNS topic `civicshield-alerts` (email subscriptions)

OBSERVE
  CloudWatch Logs (retention 7 days on every log group), one CloudWatch Dashboard, an alarm on state machine failures
```

---

## 4. Repository structure

```
civicshield/
├── CLAUDE.md                      # this file
├── README.md                      # setup, deploy, demo, teardown, cost
├── tasks.py                       # cross-platform task runner (stdlib only): setup | test | train | deploy | demo-on | demo-off | sim | destroy | cost
├── Makefile                       # thin macOS/Linux wrapper: `make X` == `python tasks.py X`
├── infra/                         # CDK app (Python)
│   ├── app.py
│   └── stacks/
│       ├── data_stack.py          # S3, DynamoDB, SSM params
│       ├── ml_stack.py            # SageMaker model + serverless endpoint config + endpoint
│       ├── pipeline_stack.py      # Lambdas, Step Functions, EventBridge Scheduler, IoT rule, SNS
│       ├── api_stack.py           # HTTP API + api Lambda
│       ├── web_stack.py           # S3 + CloudFront (OAC) + BucketDeployment
│       └── monitoring_stack.py    # dashboard, alarms
├── src/
│   ├── shared/                    # models, constants, ddb helpers (packaged as a Lambda layer)
│   └── lambdas/{ingest_sensor,fetch_weather,build_features,invoke_model,accessibility,persist_and_alert,api}/handler.py
├── ml/
│   ├── generate_dataset.py        # synthetic, physics-inspired training data
│   ├── train.py                   # XGBoost training (runs locally AND as a SageMaker script)
│   ├── launch_training_job.py     # SageMaker training job (spot, capped runtime)
│   └── evaluate.py                # metrics + confusion matrix PNG
├── data/static/{wards.json,hospitals.json,graph.json}
├── simulator/sensor_sim.py        # MQTT publisher, scenario flags
├── web/                           # React + Vite + Leaflet dashboard
├── tests/                         # pytest + moto, unit + integration
├── scripts/{cost_report.py, seed_static.py, run_cycle_once.py, teardown_check.py}
└── docs/{architecture.png, demo_script.md, report_notes.md}
```

### Cross-platform rule (team members use Windows and macOS)
- Every task is a function in `tasks.py`; the Makefile only forwards to it. Wherever this file says `make X`, `py tasks.py X` must do the same thing on Windows.
- No bash-only scripts: write helpers in Python, use `pathlib` for paths, and `shutil.which` to find tools (`cdk` is `cdk.cmd` on Windows).
- The venv interpreter is `.venv/Scripts/python.exe` on Windows and `.venv/bin/python` elsewhere; use `tasks.VENV_PY`.
- Run every AWS/CDK command through `tasks.run()`: its environment pins `AWS_PROFILE=civicshield` and `ap-south-1`, drops exported AWS credentials, and puts the venv first on PATH. That is why `cdk.json` can use a plain `"app": "python infra/app.py"` on every OS.
- New tasks are `task_<name>` functions (`task_demo_on` becomes `demo-on`). Add each one to the `TASKS` list in the Makefile and to the README table.
- `npm` scripts in `web/` must not use POSIX-only syntax (`rm -rf`, `VAR=x cmd`); use cross-platform tools if needed.
- Line endings are normalised by `.gitattributes` (LF; `.bat/.cmd/.ps1` CRLF).
- CI (`.github/workflows/ci.yml`) runs setup, lint and test on Windows and Linux. Keep it green and keep it free of AWS credentials.

---

## 5. Data specifications

### 5.1 Static data (`data/static/`)
- **`wards.json`**: 30 Bengaluru wards (Yelahanka, Hebbal, Malleshwaram, Majestic, MG Road, Indiranagar, Koramangala, Bellandur, Varthur, Marathahalli, Mahadevapura, Whitefield, HSR Layout, BTM Layout, Jayanagar, Banashankari, Electronic City, KR Puram, Hennur, Rajajinagar, Peenya, Yeshwanthpur, Vijayanagar, Kengeri, Chamrajpet, Shanthinagar, Sarjapur Road, RT Nagar, Banaswadi, Jakkur).
  Fields: `ward_id`, `name`, `lat`, `lon` (approximate centroid), `elevation_norm` (0–1), `drain_capacity` (0–1), `lake_adjacent` (bool), `historical_flood_count`.
  Values may be approximate. Mark the file `"source": "approximate, for academic demo"`. Known low-lying flood hotspots (Bellandur, Varthur, Silk Board / HSR / BTM, Koramangala, Mahadevapura, Marathahalli, Hebbal) should get low elevation and high flood history.
- **`hospitals.json`**: ~10 generic hospitals (`H-<WARD>`, `type`, `beds`, `ward_id`, `lat`, `lon`). Use generic names, not real hospital names.
- **`graph.json`**: adjacency between neighbouring wards with `base_minutes` (computed from haversine distance at an assumed 20 km/h city speed, min 4).

### 5.2 DynamoDB `WardRisk`
- PK `ward_id` (S), SK `ts` (S, ISO-8601). Attributes: `flood_prob`, `level` (LOW/MEDIUM/HIGH/SEVERE), `rain_3h_mm`, `nearest_hospital_normal`, `eta_normal_min`, `nearest_open_hospital`, `eta_flood_min`, `access` (GOOD/STRAINED/CRITICAL/CUT_OFF), `alert_sent`, `cycle_id`, `ttl` (now + 7 days).
- Add item `ward_id="LATEST#<ward>"` overwritten each cycle, for O(1) dashboard reads. Or a GSI. Pick the cheapest and justify it.

### 5.3 Thresholds (single source of truth in `src/shared/constants.py`)
- Level: SEVERE ≥ 0.80, HIGH ≥ 0.60, MEDIUM ≥ 0.35, else LOW.
- Ward impassable if `flood_prob > 0.80`. Hospital offline if its ward `> 0.75`.
- Edge cost = `base_minutes × (1 + 4 × flood_prob_of_destination)`.
- Access: GOOD ≤ 15 min, STRAINED ≤ 30, CRITICAL > 30, CUT_OFF = unreachable.
- Alert only on **state change** (e.g. MEDIUM→HIGH, GOOD→CUT_OFF), so there are no duplicate emails every 15 min.

---

## 6. ML specification (Option B: SageMaker Serverless Inference)

1. **`generate_dataset.py`**: synthetic but defensible data, about 50k rows. Rows are wards × historical storm scenarios. Features: `rain_3h_mm`, `rain_24h_mm`, `soil_saturation`, `elevation_norm`, `lake_adjacent`, `drain_capacity`, `drain_blockage`, `sensor_water_level_cm`, `historical_flood_count`. Label from a logistic function of these plus Gaussian noise plus a few label flips. Document the formula in `docs/report_notes.md` and say clearly that it is synthetic, and how real IMD/BBMP data would replace it.
2. **`train.py`**: XGBoost binary classifier (`binary:logistic`). Stratified split, early stopping. Report AUC, recall, precision and F1, and save a confusion matrix PNG. **Optimise for recall** (missing a flood is worse than a false alarm) by tuning the decision threshold. It must run locally (`make train-local`) and as a SageMaker script-mode entry point.
3. **`launch_training_job.py`**: one SageMaker training job using the **AWS-managed XGBoost framework container** (script mode). `ml.m5.large`, **managed spot training**, `max_run=900`, `max_wait=1800`. Ask me before launching. Output `model.tar.gz` → `s3://…/models/`. **If the spot quota is 0** (found in Phase 0): try on-demand `ml.m5.large` with the same caps. If that quota is also 0, train locally with `train.py`, package `model.tar.gz` in the SageMaker XGBoost format, upload it to S3, and deploy it to the serverless endpoint the same way. Note in the report that training ran locally because of the account quota.
4. **Serverless endpoint** (CDK `ml_stack.py`): `CfnModel` + `CfnEndpointConfig` with `ServerlessConfig {MemorySizeInMB: 2048, MaxConcurrency: 2}` + `CfnEndpoint`. Pick the smallest memory that keeps latency acceptable, and benchmark 1024 vs 2048 once. Input is CSV for all 30 wards in **one batched request** per cycle (not 30 calls).
5. Handle **cold starts**: the Step Functions task has a 60 s timeout and retries. Log the cold vs warm latency.
6. A local fallback in `invoke_model` (same `model.json` in a Lambda layer), used only if the endpoint errors. Log loudly when it is used. This keeps the live demo safe.

---

## 7. Component specs

- **All Lambdas**: Python 3.12, **arm64 (Graviton)**, 256 MB default (right-size after measuring), timeouts tight (10–30 s), AWS Lambda Powertools (Logger, Tracer off, Metrics via EMF), one shared layer, **no VPC**, log retention 7 days, least-privilege IAM (one role per function, scoped to the exact ARNs).
- **`fetch_weather`**: Open-Meteo forecast API for the ward centroids (batch the coordinates in one request where possible). Timeout + retry. On failure, fall back to the last known good file in S3.
- **Simulator**: publishes water-level readings per ward every N seconds over MQTT/TLS using the IoT thing certificate (cert stored locally in `simulator/certs/`, gitignored). Flags: `--scenario clear|moderate|heavy|cloudburst`, `--wards`. A cloudburst must visibly change the dashboard within one cycle.
- **Demo mode**: `make demo-on` enables the 15-min schedule, and `make demo-off` disables it. `make cycle` runs one cycle immediately (start-execution) for the live demo.
- **API (HTTP API)**: `GET /wards` (latest for all), `GET /wards/{id}` (latest + last 24 h history), `GET /hospitals`, `GET /cycles/latest`, `POST /subscribe` (email → SNS subscription, validated), `POST /cycle/run` (protected by an API key in SSM, used by the dashboard's demo button). CORS locked to the CloudFront domain. Throttling: 10 rps burst, 5 rps rate.
- **Dashboard (React + Vite + Leaflet, OSM tiles with attribution)**:
  - Map of the wards, coloured by flood risk or by healthcare access (a toggle).
  - Hospital markers that grey out when offline.
  - Click a ward → side panel: probability, level, normal vs flood ETA, recommended hospital.
  - Alert feed, a "last cycle" timestamp, and the KPI cards: high-risk wards, wards > 30 min, hospitals offline, average ETA.
  - A "Run cycle now" demo button.
  - Dark ops-console style: navy background, cyan for water, amber/red for alerts. Mobile-friendly.
  - Polls every 30 s.
  - Build output is deployed by CDK `BucketDeployment` with a CloudFront invalidation.

---

## 8. Optimisation checklist (apply all, and report which you applied)

**Cost**
- [ ] Serverless everywhere; nothing bills per hour while idle.
- [ ] Step Functions **Express** (not Standard) for the 15-min cycle.
- [ ] HTTP API (not REST API).
- [ ] arm64 Lambdas, right-sized memory (measure with CloudWatch, then adjust).
- [ ] DynamoDB on-demand + TTL; S3 lifecycle: raw/ → expire after 14 days.
- [ ] Log retention 7 days on **every** log group, including the ones auto-created by Lambda/Step Functions (set them explicitly in CDK).
- [ ] One batched inference call per cycle; scheduler disabled outside demo week.
- [ ] CloudFront `PriceClass_200` (includes India), with caching for static assets.
- [ ] `scripts/cost_report.py`: Cost Explorer `get_cost_and_usage`, filtered by the tag `project=civicshield`, month to date, by service. **Exclude the `Credit` record type**, so it shows real usage before credits (credits otherwise make every number 0). Also print the remaining credit if the API exposes it. Run it at the end of each phase. (Cost allocation tags must be activated; do it in Phase 0 and note the 24 h delay.)

**Performance and reliability**
- [ ] Batch writes to DynamoDB; reuse boto3 clients outside the handler.
- [ ] Dijkstra on 30 nodes in pure Python (no heavy deps). Lambda package < 10 MB except the ML layer.
- [ ] Retries, Catch and failure alerts in the state machine; idempotent writes keyed by `cycle_id`.
- [ ] Model fallback (Section 6.6).

**Security**
- [ ] Private S3 buckets, Block Public Access on, OAC for CloudFront, SSE-S3 encryption, enforce TLS bucket policy.
- [ ] IoT policy scoped to the one thing / topic `civicshield/sensors/+`.
- [ ] Least-privilege IAM; no `*` resources except where AWS requires it (document each one).
- [ ] Input validation on every API route.

**Quality**
- [ ] `pytest` with `moto` for the Lambdas, unit tests for the features, thresholds, Dijkstra and alert state change. Target ≥ 80% coverage on `src/`.
- [ ] `ruff` + `black`; type hints throughout.
- [ ] `cdk synth` clean, plus `cdk-nag` (AwsSolutions pack). Fix the findings or suppress them with a written reason.

---

## 9. Execution plan (stop after each phase)

| Phase | Do | Exit check |
|---|---|---|
| **0. Pre-flight** | Section 2 checks, Budget, tags activation, bootstrap, repo scaffold, Makefile | Report the account, plan, region and blocked services |
| **1. Data + storage** | Static JSON, `data_stack` (S3, DynamoDB, SSM), seed static data | `make deploy-data`; objects visible in S3 |
| **2. ML** | Dataset, local training + metrics, **ask** → SageMaker spot training job, `ml_stack` serverless endpoint | One test invoke returns 30 probabilities; report AUC/recall and cold/warm latency |
| **3. Pipeline** | IoT thing/cert/rule, all Lambdas, Step Functions Express, Scheduler (disabled), SNS | `make cycle` succeeds; DynamoDB has 30 LATEST items; a test alert email arrives |
| **4. API + dashboard** | `api_stack`, `web_stack`, React app | The CloudFront URL shows a live map; "Run cycle now" works; simulator cloudburst changes the map |
| **5. Hardening** | Tests, cdk-nag, monitoring stack, right-sizing, cost report | Tests green, nag clean, cost report attached |
| **6. Docs + demo** | README, `docs/architecture.png` (generate with the `diagrams` Python package), `docs/demo_script.md` (a 5-minute live demo, step by step), `docs/report_notes.md` (for the project report: problem, architecture, ML method, cost optimisation, results, limitations, future work) | I can follow the README from a fresh clone |
| **7. Teardown (only when I say)** | `make destroy` → `cdk destroy --all`, empty the buckets, delete the IoT cert/thing, delete the SageMaker model/endpoint config, then run `scripts/teardown_check.py` to list anything still tagged `project=civicshield` | Zero tagged resources left |

At the end of every phase, reply with:
1. What you built (files and stacks).
2. Commands to verify it yourself.
3. Month-to-date cost from `cost_report.py` (or an estimate if the tags haven't propagated yet).
4. Anything blocked or any decision you need from me.

---

## 10. Definition of done
- `make setup && make deploy && make demo-on` brings the whole system up from a fresh clone.
- The simulator's cloudburst scenario → within one cycle the dashboard shows SEVERE wards, an offline hospital, rerouted ETAs, and an alert email is received.
- `make destroy` leaves zero tagged resources.
- Total AWS spend for the project is **< USD 10** as shown by the cost report.
- The README explains every AWS service used and **why the cheaper alternative was chosen** over Kinesis, RDS, Glue, a real-time endpoint and NAT (that's the "cloud cost optimisation" story for the evaluation).

Start with **Phase 0** now.

## graphify

This project has a knowledge graph at graphify-out/ with god nodes, community structure, and cross-file relationships.

Rules:
- When graphify-out/graph.json exists, run `graphify query "<question>"` before your first grep, search or source-file read for a codebase question, and put this rule in every subagent prompt that explores code. Read raw files only for lines the graph or an earlier read already located. Use `graphify path "<A>" "<B>"` for relationships and `graphify explain "<concept>"` for focused concepts. When the answer is under a Markdown heading, `graphify section "<heading>"` prints that section's text, so the .md need not be opened. These return a scoped subgraph, usually much smaller than GRAPH_REPORT.md or raw grep output.
- If graphify-out/wiki/index.md exists, use it for broad navigation instead of raw source browsing.
- Read graphify-out/GRAPH_REPORT.md only for broad architecture review or when query/path/explain do not surface enough context.
- After modifying code, run `graphify update .` to keep the graph current (AST-only, no API cost).
- A committed graphify-out/graph.json is rewritten whole on every build, so a large diff to it in a pull request is expected. Do not flag it as churn or suggest skipping the graph rebuild or its hooks.
