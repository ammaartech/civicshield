# Graph Report - CloudComputing  (2026-12-04)

## Corpus Check
- cluster-only mode — file stats not available

## Summary
- 896 nodes · 1850 edges · 45 communities (31 shown, 14 thin omitted)
- Extraction: 98% EXTRACTED · 2% INFERRED · 0% AMBIGUOUS · INFERRED: 41 edges (avg confidence: 0.91)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `84f0720e`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- Lambda Handlers & AWS Helpers
- React Dashboard UI
- Routing, Features & Alerts
- Ops & Cost Scripts
- Handler & API Tests
- Ward Geometry & Static Data
- CI Workflow
- API/Web Stack Tests
- Model Training & Evaluation
- README & Demo Script
- Task Runner Tests
- Deploy & Build Tasks
- Master Build Prompt
- XGBoost Inference & Tests
- Monitoring & cdk-nag
- Project Report Notes
- Lambda Packaging & Layers
- Train, Test & Sim Tasks
- Dataset & Sensor Simulator
- Data Stack (S3, DynamoDB, SSM)
- Pipeline Stack (Step Functions)
- Endpoint & Vercel Scripts
- AWS Command Runner
- ML Stack Tests
- Pipeline Stack Tests
- Web Stack & Tagging
- Setup & Git Hooks
- CDK Synth & Deploy Tasks
- Web Build & Hosting Tasks
- Demo Mode Tasks
- CloudWatch Dashboard Metrics
- Model Fallback Loader
- Pure-Python XGB Evaluator
- Vercel Config
- ML Stack (Serverless Endpoint)
- Pipeline Deploy & Sim Setup

## God Nodes (most connected - your core abstractions)
1. `run()` - 32 edges
2. `need_venv()` - 30 edges
3. `env()` - 25 edges
4. `static_doc()` - 19 edges
5. `XGBModel` - 18 edges
6. `client()` - 18 edges
7. `_extra_args()` - 18 edges
8. `load_handler()` - 15 edges
9. `handler()` - 15 edges
10. `template()` - 13 edges

## Surprising Connections (you probably didn't know these)
- `5.1 Static data (`data/static/`)` --references--> `base_minutes()`  [INFERRED]
  CLAUDE.md → scripts/build_graph.py
- `main()` --uses--> `XGBModel`  [INFERRED]
  ml/evaluate.py → src/shared/xgb_eval.py
- `main()` --uses--> `XGBModel`  [INFERRED]
  scripts/invoke_endpoint.py → src/shared/xgb_eval.py
- `model()` --uses--> `XGBModel`  [INFERRED]
  tests/test_ml.py → src/shared/xgb_eval.py
- `test_real_city_cloudburst()` --uses--> `XGBModel`  [INFERRED]
  tests/test_routing_features_alerts.py → src/shared/xgb_eval.py

## Import Cycles
- None detected.

## Communities (45 total, 14 thin omitted)

### Community 0 - "Lambda Handlers & AWS Helpers"
Cohesion: 0.05
Nodes (42): handler(), _demo_key(), get_ward(), handler(), _json_body(), latest_cycle(), _latest_cycles(), list_hospitals() (+34 more)

### Community 1 - "React Dashboard UI"
Cohesion: 0.05
Nodes (58): @fontsource/geist-mono, @fontsource/geist-sans, leaflet, react, react-dom, vite, @vitejs/plugin-react, dependencies (+50 more)

### Community 2 - "Routing, Features & Alerts"
Cohesion: 0.05
Nodes (36): handler(), latest_sensors(), load(), _direction(), format_email(), state_changes(), access_for(), fresh() (+28 more)

### Community 3 - "Ops & Cost Scripts"
Cohesion: 0.07
Nodes (24): main(), _source_tarball(), training_quotas(), build_tarball(), main(), main(), _by_service(), main() (+16 more)

### Community 4 - "Handler & API Tests"
Cohesion: 0.06
Nodes (28): aws(), ctx(), FakeContext, load_handler(), static(), api(), call(), _event() (+20 more)

### Community 5 - "Ward Geometry & Static Data"
Cohesion: 0.06
Nodes (23): build(), _clip(), main(), base_minutes(), build(), _components(), haversine_km(), main() (+15 more)

### Community 6 - "CI Workflow"
Cohesion: 0.06
Nodes (31): concurrency, cancel-in-progress, group, installer, os, jobs, test, include (+23 more)

### Community 7 - "API/Web Stack Tests"
Cohesion: 0.13
Nodes (3): data_bucket_name(), test_api_function_config_matches_handler(), test_every_handler_route_is_wired()

### Community 8 - "Model Training & Evaluation"
Cohesion: 0.15
Nodes (10): best_recall_threshold(), main(), metrics_at(), plot_confusion(), generate(), load_csv(), main(), split() (+2 more)

### Community 9 - "README & Demo Script"
Cohesion: 0.08
Nodes (23): 0:00 – 0:45 · The problem, 0:45 – 1:45 · Architecture (show `docs/architecture.png`), 15 minutes before, 1:45 – 3:15 · The cloudburst (the money shot), 3:15 – 4:15 · The ML and the safety net, 4:15 – 5:00 · Reset + engineering close, CivicShield: 5-minute live demo, If something goes wrong (+15 more)

### Community 10 - "Task Runner Tests"
Cohesion: 0.11
Nodes (15): build_env(), find_secrets(), venv_python(), _run_tasks(), test_env_drops_exported_credentials(), test_env_pins_profile_and_region(), test_help_lists_every_task(), test_missing_optional_tool_returns_none() (+7 more)

### Community 11 - "Deploy & Build Tasks"
Cohesion: 0.11
Nodes (12): need_venv(), task_api_key(), task_build_cells(), task_cost(), task_deploy(), task_deploy_api(), task_deploy_data(), task_diagram() (+4 more)

### Community 12 - "Master Build Prompt"
Cohesion: 0.10
Nodes (20): 0. Your role and mission, 10. Definition of done, 1. Hard guardrails (never violate), 2. Pre-flight checks (Phase 0), 3. Target architecture (build exactly this), 4. Repository structure, 5.1 Static data (`data/static/`), 5.2 DynamoDB `WardRisk` (+12 more)

### Community 13 - "XGBoost Inference & Tests"
Cohesion: 0.18
Nodes (10): model_s3_key(), XGBModel, _predict(), test_clear_weather_is_all_low(), test_cloudburst_cell_is_severe_and_knocks_out_a_hospital(), test_evaluator_handles_missing_and_rejects_bad_rows(), test_evaluator_rejects_other_objectives(), test_heavy_rain_hits_hotspots_not_high_ground() (+2 more)

### Community 14 - "Monitoring & cdk-nag"
Cohesion: 0.16
Nodes (7): ApiStack, MonitoringStack, suppress(), _app(), test_alarms_email_the_alert_topic(), test_alert_topic_lets_cloudwatch_publish(), test_cdk_nag_has_no_unsuppressed_findings()

### Community 15 - "Project Report Notes"
Cohesion: 0.11
Nodes (18): API + dashboard (Phase 4), Architecture (summary), CivicShield: notes for the project report, Cost optimisation, Data: synthetic, and why, Fallback model, Future work, Hardening (Phase 5) (+10 more)

### Community 16 - "Lambda Packaging & Layers"
Cohesion: 0.14
Nodes (3): _CopySharedPackage, layers(), python_function()

### Community 17 - "Train, Test & Sim Tasks"
Cohesion: 0.11
Nodes (9): _extra_args(), task_check_commit_msg(), task_destroy(), task_evaluate(), task_invoke(), task_sim(), task_test(), task_train() (+1 more)

### Community 18 - "Dataset & Sensor Simulator"
Cohesion: 0.20
Nodes (3): main(), write_csv(), main()

### Community 19 - "Data Stack (S3, DynamoDB, SSM)"
Cohesion: 0.18
Nodes (7): DataStack, template(), test_bucket_is_private_encrypted_and_expires_raw(), test_bucket_policy_denies_plain_http(), test_no_hidden_compute_or_cost(), test_ssm_parameters(), test_tables_on_demand_with_ttl()

### Community 21 - "Endpoint & Vercel Scripts"
Cohesion: 0.24
Nodes (6): main(), parse_predictions(), to_csv(), api_domain(), config(), main()

### Community 22 - "AWS Command Runner"
Cohesion: 0.19
Nodes (8): _aws_account(), run(), task_bootstrap(), task_build_graph(), task_cycle(), task_fmt(), task_preflight(), _venv_version()

### Community 23 - "ML Stack Tests"
Cohesion: 0.24
Nodes (8): template(), _template(), test_endpoint_is_serverless_never_instance_backed(), test_endpoint_log_group_has_7_day_retention(), test_memory_is_configurable(), test_model_uses_aws_xgboost_image_and_hashed_artifact(), test_only_documented_wildcards(), test_ssm_parameters()

### Community 24 - "Pipeline Stack Tests"
Cohesion: 0.26
Nodes (9): template(), test_each_function_gets_the_config_its_handler_reads(), test_every_log_group_keeps_7_days(), test_iot_rule_and_scoped_policy(), test_lambdas_are_arm64_py312_without_vpc(), test_no_forbidden_services(), test_only_documented_wildcards(), test_schedule_is_disabled_by_default() (+1 more)

### Community 25 - "Web Stack & Tagging"
Cohesion: 0.18
Nodes (3): apply_tags(), WebStack, templates()

### Community 26 - "Setup & Git Hooks"
Cohesion: 0.24
Nodes (5): _install_commit_msg_hook(), _install_pre_commit_hook(), _python312(), task_scan_secrets(), task_setup()

### Community 27 - "CDK Synth & Deploy Tasks"
Cohesion: 0.18
Nodes (6): _cdk(), task_deploy_ml(), task_deploy_monitoring(), task_diff(), task_synth(), task_upload_model()

### Community 28 - "Web Build & Hosting Tasks"
Cohesion: 0.22
Nodes (6): _npm(), task_deploy_web(), task_url(), task_web_build(), task_web_dev(), tool()

### Community 29 - "Demo Mode Tasks"
Cohesion: 0.20
Nodes (6): Cross-platform rule (team members use Windows and macOS), _ops(), task_demo_off(), task_demo_on(), task_simulate(), task_subscribe()

### Community 31 - "Model Fallback Loader"
Cohesion: 0.22
Nodes (3): handler(), local_model(), model()

### Community 33 - "Vercel Config"
Cohesion: 0.25
Nodes (7): buildCommand, framework, headers, installCommand, outputDirectory, rewrites, $schema

## Knowledge Gaps
- **14 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `Cross-platform rule (team members use Windows and macOS)` connect `Demo Mode Tasks` to `Master Build Prompt`, `AWS Command Runner`?**
  _High betweenness centrality (0.019) - this node is a cross-community bridge._
- **Should `Lambda Handlers & AWS Helpers` be split into smaller, more focused modules?**
  _Cohesion score 0.051058046981168705 - nodes in this community are weakly interconnected._
- **Why does `base_minutes()` connect `Ward Geometry & Static Data` to `Master Build Prompt`?**
  _High betweenness centrality (0.018) - this node is a cross-community bridge._
- **Should `React Dashboard UI` be split into smaller, more focused modules?**
  _Cohesion score 0.05368421052631579 - nodes in this community are weakly interconnected._
- **Should `Routing, Features & Alerts` be split into smaller, more focused modules?**
  _Cohesion score 0.0546583850931677 - nodes in this community are weakly interconnected._
- **Should `Ops & Cost Scripts` be split into smaller, more focused modules?**
  _Cohesion score 0.0655367231638418 - nodes in this community are weakly interconnected._
- **Should `Handler & API Tests` be split into smaller, more focused modules?**
  _Cohesion score 0.06038961038961039 - nodes in this community are weakly interconnected._