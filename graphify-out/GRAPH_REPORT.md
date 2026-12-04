# Graph Report - CloudComputing  (2026-12-04)

## Corpus Check
- 102 files · ~50,588 words
- Verdict: corpus is large enough that graph structure adds value.
- Unclassified: 6 file(s) not represented in the graph (top: (none) 5, .csr 1)

## Summary
- 1026 nodes · 2147 edges · 58 communities (44 shown, 14 thin omitted)
- Extraction: 97% EXTRACTED · 3% INFERRED · 0% AMBIGUOUS · INFERRED: 60 edges (avg confidence: 0.9)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `56bd3e50`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- api/handler.py
- theme.js
- Routing, Features & Alerts
- Ops & Cost Scripts
- Handler & API Tests
- test_static_data.py
- CI Workflow
- pathlib
- Model Training & Evaluation
- README & Demo Script
- Task Runner Tests
- task_deploy
- navigate.py
- XGBoost Inference & Tests
- Monitoring & cdk-nag
- Project Report Notes
- Lambda Packaging & Layers
- _extra_args
- numpy
- Data Stack (S3, DynamoDB, SSM)
- Pipeline Stack (Step Functions)
- Endpoint & Vercel Scripts
- _script
- ML Stack Tests
- Pipeline Stack Tests
- apply_tags
- run
- _deploy
- Web Build & Hosting Tasks
- tasks.py
- CloudWatch Dashboard Metrics
- aws.py
- Pure-Python XGB Evaluator
- Vercel Config
- handler
- package.json
- build_features/handler.py
- persist_and_alert/handler.py
- aws.py
- fetch_weather/handler.py
- test_api_web_stacks.py
- build_cells.py
- App.jsx
- handler
- Operator.jsx
- MapView.jsx
- Kpis.jsx
- scripts

## God Nodes (most connected - your core abstractions)
1. `env()` - 29 edges
2. `_script()` - 26 edges
3. `client()` - 23 edges
4. `static_doc()` - 20 edges
5. `plan()` - 20 edges
6. `load_handler()` - 18 edges
7. `handler()` - 16 edges
8. `_extra_args()` - 16 edges
9. `XGBModel` - 16 edges
10. `run()` - 15 edges

## Surprising Connections (you probably didn't know these)
- `test_dry_weather_without_sensor_uses_virtual_sensor()` --calls--> `ward_features()`  [INFERRED]
  tests/test_routing_features_alerts.py → src/shared/features.py
- `5.1 Static data (`data/static/`)` --references--> `base_minutes()`  [INFERRED]
  CLAUDE.md → scripts/build_graph.py
- `template()` --calls--> `apply_tags()`  [INFERRED]
  tests/test_pipeline_stack.py → infra/stacks/__init__.py
- `_app()` --uses--> `ApiStack`  [INFERRED]
  tests/test_monitoring_and_nag.py → infra/stacks/api_stack.py
- `_template()` --uses--> `MlStack`  [INFERRED]
  tests/test_ml_stack.py → infra/stacks/ml_stack.py

## Import Cycles
- None detected.

## Communities (58 total, 14 thin omitted)

### Community 0 - "api/handler.py"
Cohesion: 0.15
Nodes (22): _demo_key(), get_ward(), _json_body(), latest_cycle(), _latest_cycles(), _latest_states(), list_hospitals(), list_wards() (+14 more)

### Community 1 - "theme.js"
Cohesion: 0.30
Nodes (11): Spark(), ACCESS_COLORS, ACCESS_HINT, ACCESS_LABEL, ACCESS_MEANING, ACCESS_ORDER, LEVEL_COLORS, LEVEL_HINT (+3 more)

### Community 2 - "Routing, Features & Alerts"
Cohesion: 0.06
Nodes (39): handler(), _care_text(), _chip(), group(), headline(), render_html(), render_text(), _risk_text() (+31 more)

### Community 3 - "Ops & Cost Scripts"
Cohesion: 0.05
Nodes (32): main(), _source_tarball(), training_quotas(), build_tarball(), main(), main(), _by_service(), main() (+24 more)

### Community 4 - "Handler & API Tests"
Cohesion: 0.05
Nodes (35): aws(), ctx(), FakeContext, load_handler(), static(), api(), call(), _event() (+27 more)

### Community 5 - "test_static_data.py"
Cohesion: 0.06
Nodes (33): 0. Your role and mission, 10. Definition of done, 1. Hard guardrails (never violate), 2. Pre-flight checks (Phase 0), 3. Target architecture (build exactly this), 4. Repository structure, 5.1 Static data (`data/static/`), 5.2 DynamoDB `WardRisk` (+25 more)

### Community 6 - "CI Workflow"
Cohesion: 0.06
Nodes (31): concurrency, cancel-in-progress, group, installer, os, jobs, test, include (+23 more)

### Community 7 - "pathlib"
Cohesion: 0.13
Nodes (5): data_bucket_name(), _add_image_pull(), MlStack, MonitoringStack, WebStack

### Community 8 - "Model Training & Evaluation"
Cohesion: 0.19
Nodes (6): best_recall_threshold(), metrics_at(), load_csv(), main(), split(), train()

### Community 9 - "README & Demo Script"
Cohesion: 0.08
Nodes (24): 0:00 – 0:45 · The problem, 0:45 – 1:45 · Architecture (show `docs/architecture.png`), 15 minutes before, 1:45 – 3:15 · The cloudburst (the money shot), 3:15 – 4:15 · The ML and the safety net, 4:15 – 5:00 · Reset + engineering close, CivicShield: 5-minute live demo, If something goes wrong (+16 more)

### Community 10 - "Task Runner Tests"
Cohesion: 0.11
Nodes (15): build_env(), find_secrets(), venv_python(), _run_tasks(), test_env_drops_exported_credentials(), test_env_pins_profile_and_region(), test_help_lists_every_task(), test_missing_optional_tool_returns_none() (+7 more)

### Community 11 - "task_deploy"
Cohesion: 0.17
Nodes (6): task_api_key(), task_deploy(), task_deploy_api(), task_deploy_ml(), task_upload_model(), task_vercel_config()

### Community 12 - "navigate.py"
Cohesion: 0.07
Nodes (23): flood_weighted_minutes(), haversine_km(), in_ring(), WardLocator, _graph_options(), _leg_min(), OutsideCity, plan() (+15 more)

### Community 13 - "XGBoost Inference & Tests"
Cohesion: 0.19
Nodes (9): XGBModel, model(), _predict(), test_clear_weather_is_all_low(), test_cloudburst_cell_is_severe_and_knocks_out_a_hospital(), test_evaluator_handles_missing_and_rejects_bad_rows(), test_evaluator_rejects_other_objectives(), test_heavy_rain_hits_hotspots_not_high_ground() (+1 more)

### Community 14 - "Monitoring & cdk-nag"
Cohesion: 0.24
Nodes (5): suppress(), _app(), test_alarms_email_the_alert_topic(), test_alert_topic_lets_cloudwatch_publish(), test_cdk_nag_has_no_unsuppressed_findings()

### Community 15 - "Project Report Notes"
Cohesion: 0.10
Nodes (19): API + dashboard (Phase 4), Architecture (summary), CivicShield: notes for the project report, Cost optimisation, Data: synthetic, and why, Fallback model, Future work, Hardening (Phase 5) (+11 more)

### Community 16 - "Lambda Packaging & Layers"
Cohesion: 0.14
Nodes (3): _CopySharedPackage, layers(), python_function()

### Community 17 - "_extra_args"
Cohesion: 0.10
Nodes (10): _extra_args(), task_alert_sender(), task_check_commit_msg(), task_destroy(), task_evaluate(), task_invoke(), task_sim(), task_subscribe() (+2 more)

### Community 18 - "numpy"
Cohesion: 0.21
Nodes (6): main(), plot_confusion(), generate(), main(), write_csv(), test_dataset_is_deterministic_and_balanced_enough()

### Community 19 - "Data Stack (S3, DynamoDB, SSM)"
Cohesion: 0.20
Nodes (7): DataStack, template(), test_bucket_is_private_encrypted_and_expires_raw(), test_bucket_policy_denies_plain_http(), test_no_hidden_compute_or_cost(), test_ssm_parameters(), test_tables_on_demand_with_ttl()

### Community 21 - "Endpoint & Vercel Scripts"
Cohesion: 0.21
Nodes (4): main(), parse_predictions(), to_csv(), main()

### Community 22 - "_script"
Cohesion: 0.11
Nodes (9): _script(), task_build_cells(), task_build_graph(), task_cost(), task_cycle(), task_demo_off(), task_diagram(), task_simulate() (+1 more)

### Community 23 - "ML Stack Tests"
Cohesion: 0.24
Nodes (8): template(), _template(), test_endpoint_is_serverless_never_instance_backed(), test_endpoint_log_group_has_7_day_retention(), test_memory_is_configurable(), test_model_uses_aws_xgboost_image_and_hashed_artifact(), test_only_documented_wildcards(), test_ssm_parameters()

### Community 24 - "Pipeline Stack Tests"
Cohesion: 0.26
Nodes (9): template(), test_each_function_gets_the_config_its_handler_reads(), test_every_log_group_keeps_7_days(), test_iot_rule_and_scoped_policy(), test_lambdas_are_arm64_py312_without_vpc(), test_no_forbidden_services(), test_only_documented_wildcards(), test_schedule_is_disabled_by_default() (+1 more)

### Community 25 - "apply_tags"
Cohesion: 0.25
Nodes (3): ApiStack, apply_tags(), templates()

### Community 26 - "run"
Cohesion: 0.16
Nodes (10): Cross-platform rule (team members use Windows and macOS), _aws_account(), _python312(), run(), task_bootstrap(), task_demo_on(), task_preflight(), task_scan_secrets() (+2 more)

### Community 27 - "_deploy"
Cohesion: 0.18
Nodes (6): _deploy(), task_deploy_data(), task_deploy_monitoring(), task_deploy_pipeline(), task_seed(), task_sim_setup()

### Community 28 - "Web Build & Hosting Tasks"
Cohesion: 0.20
Nodes (6): _npm(), task_deploy_web(), task_url(), task_web_build(), task_web_dev(), tool()

### Community 29 - "tasks.py"
Cohesion: 0.17
Nodes (9): _cdk(), _install_commit_msg_hook(), _install_pre_commit_hook(), need_venv(), task_diff(), task_fmt(), task_lint(), task_synth() (+1 more)

### Community 31 - "aws.py"
Cohesion: 0.29
Nodes (5): from_endpoint(), handler(), local_model(), parse_predictions(), warm()

### Community 33 - "Vercel Config"
Cohesion: 0.25
Nodes (7): buildCommand, framework, headers, installCommand, outputDirectory, rewrites, $schema

### Community 34 - "handler"
Cohesion: 0.32
Nodes (3): handler(), iot_data(), readings()

### Community 36 - "package.json"
Cohesion: 0.11
Nodes (23): @fontsource/geist-mono, @fontsource/geist-sans, leaflet, react, react-dom, vite, @vitejs/plugin-react, dependencies (+15 more)

### Community 45 - "build_features/handler.py"
Cohesion: 0.09
Nodes (16): handler(), fresh(), soil_from_moisture(), to_csv(), to_row(), ward_features(), expected_features(), flood_logit() (+8 more)

### Community 46 - "persist_and_alert/handler.py"
Cohesion: 0.13
Nodes (12): alert_settings(), build_current(), handler(), previous_state(), send_alert(), summary(), verified_recipients(), dynamodb() (+4 more)

### Community 47 - "aws.py"
Cohesion: 0.14
Nodes (5): handler(), InvalidReading, validate(), put_json(), static_doc()

### Community 49 - "fetch_weather/handler.py"
Cohesion: 0.25
Nodes (8): latest_sensors(), load(), build_url(), fetch(), handler(), parse(), summarise(), get_json()

### Community 50 - "test_api_web_stacks.py"
Cohesion: 0.16
Nodes (3): test_api_function_config_matches_handler(), test_api_iam_has_no_wildcards(), test_every_handler_route_is_wired()

### Community 51 - "build_cells.py"
Cohesion: 0.24
Nodes (3): build(), _clip(), main()

### Community 52 - "App.jsx"
Cohesion: 0.33
Nodes (8): App(), Guard, SIDE_TABS, AlertFeed(), Legend(), WardPanel(), ago(), fmtTime()

### Community 54 - "Operator.jsx"
Cohesion: 0.29
Nodes (8): api, KEY_STORE, readKey(), cycleText(), describe(), Operator(), act(), SCENARIOS

### Community 55 - "MapView.jsx"
Cohesion: 0.31
Nodes (8): cellStyle(), hospitalIcon(), isAlarm(), MapView(), PIN_ICON, styleFor(), WARD_ORIGIN_ICON, fmtPct()

### Community 56 - "Kpis.jsx"
Cohesion: 0.30
Nodes (10): ACCESS_TONE, Kpi(), Kpis(), routeEta(), selectedEta(), Intro(), RouteCard(), accessForEta() (+2 more)

### Community 59 - "scripts"
Cohesion: 0.50
Nodes (4): scripts, build, dev, preview

## Knowledge Gaps
- **14 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `PipelineStack` connect `Pipeline Stack (Step Functions)` to `Pipeline Stack Tests`, `Monitoring & cdk-nag`, `pathlib`?**
  _High betweenness centrality (0.026) - this node is a cross-community bridge._
- **Should `Routing, Features & Alerts` be split into smaller, more focused modules?**
  _Cohesion score 0.05516431924882629 - nodes in this community are weakly interconnected._
- **Should `Ops & Cost Scripts` be split into smaller, more focused modules?**
  _Cohesion score 0.05289193302891933 - nodes in this community are weakly interconnected._
- **Should `Handler & API Tests` be split into smaller, more focused modules?**
  _Cohesion score 0.052917232021709636 - nodes in this community are weakly interconnected._
- **Should `test_static_data.py` be split into smaller, more focused modules?**
  _Cohesion score 0.05507246376811594 - nodes in this community are weakly interconnected._
- **Should `CI Workflow` be split into smaller, more focused modules?**
  _Cohesion score 0.0625 - nodes in this community are weakly interconnected._
- **Should `pathlib` be split into smaller, more focused modules?**
  _Cohesion score 0.12903225806451613 - nodes in this community are weakly interconnected._