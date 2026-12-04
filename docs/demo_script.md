# CivicShield: 5-minute live demo

For the presenter. Everything runs on live AWS (ap-south-1); there is no recorded video and no mock data.

## 15 minutes before
1. `make simulate ARGS=clear && make cycle`. This resets the map to calm and **warms the SageMaker endpoint**. A cold start takes ~11–20 s; warm calls take ~0.1 s.
2. Open the dashboard: https://civicshield-1.vercel.app (or `make web-dev` → http://localhost:5173).
3. In the **Operator** tab, unlock the demo controls with the demo key (`make api-key` prints it). Unlocking also wakes the model.
4. Open your inbox (the address subscribed to alerts) on a phone or second tab.
5. Optional second tab: CloudWatch → Dashboards → **CivicShield**.
6. Make sure `make demo-off` is in effect, so a scheduled cycle can't surprise you mid-demo.

## The demo

### 0:00 – 0:45 · The problem
> "Bengaluru floods every monsoon: Bellandur, Silk Board, Hebbal. Knowing *which wards will flood* isn't enough. Emergency services need to know *who can still reach a hospital*, and which hospital, when roads and hospitals themselves go under."

Show the **calm map**: all wards Low, 10 hospitals open. Click a ward: the **Ward & route** tab shows its details and the fourth KPI card its ETA to the nearest hospital, now vs normal. Point at the **Last cycle** timestamp and the line under the headline: `sagemaker-serverless`, `weather open-meteo`. That is today's *real* Bengaluru weather.

### 0:45 – 1:45 · Architecture (show `docs/architecture.png`)
> "Sensors publish over MQTT to **AWS IoT Core**. A rule triggers a Lambda that stores readings in S3. Every 15 minutes **EventBridge Scheduler** starts a **Step Functions Express** workflow: fetch weather, build features, call our **XGBoost model on SageMaker Serverless**, run **Dijkstra** to reroute ambulances, then write **DynamoDB** and email **SNS** alerts only when something changes."

Cost line (evaluators like this):
> "Everything is serverless, so it costs **zero when idle**. We deliberately avoided Kinesis, RDS, Glue, a real-time endpoint and NAT Gateways. Each would cost more per month than this whole project has cost."

### 1:45 – 3:15 · The cloudburst (the money shot)
1. In the **Operator** tab, select **Cloudburst** → **Run simulation** (~5–10 s warm). It publishes the readings, waits for them to land, then runs a cycle.
   > "These are 30 sensor readings published through **IoT Core**, the same path a real device uses. No hardware needed. A cloudburst hits the south-east belt: 120 mm in 3 hours."
2. Narrate what changes:
   - **8 wards turn deep navy (Danger)** and pulse: Bellandur, HSR, Koramangala, Varthur…
   - **KPI cards** go red: high-risk wards 8, **2 hospitals offline**, wards cut off.
   - Two hospital markers **grey out** (Koramangala, Bellandur): their own wards are flooded.
3. Toggle **Hospital access**: the flooded cell is **CUT OFF** (dashed red); neighbours turn amber.
4. Click **Hennur** on the map: the *normal* route is Hebbal (14 min) and the *now* route is **Indiranagar (19 min), tagged "rerouted"**. Roads into flooded wards are slower, impassable wards are avoided, and offline hospitals are skipped.
5. Open the **Alerts** tab, then the **email** that just arrived: one digest, state changes only.
   > "It only emails on *change*. Run the cycle again and you get no duplicate."

### 3:15 – 4:15 · The ML and the safety net
- "The model is XGBoost on 51k synthetic, physics-inspired rows. **AUC 0.936**, within 0.002 of the best possible on this noisy data. The threshold is tuned for **recall 0.89**, because missing a flood is worse than a false alarm."
- "All 30 wards go in **one batched request**. Serverless memory was benchmarked: 1024 MB beat 2048 on cost per call."
- "If the endpoint ever fails, the Lambda scores the **same model file in pure Python**, so the demo can't break. A CloudWatch alarm emails us when that happens."
- Optional: CloudWatch dashboard tab. Cycles, model latency including the cold start, flood impact.

### 4:15 – 5:00 · Reset + engineering close
1. Operator: **Clear** → **Run simulation**. The map recovers and a recovery email arrives ("▼ improved").
2. Close:
   > "Every resource is in **AWS CDK**, checked by **cdk-nag**, with 142 tests at 95% coverage. `make deploy` builds it from a fresh clone and `make destroy` removes it with a leftover check. Total AWS spend for the project: **under one cent** so far."

## If something goes wrong
| Symptom | Fix |
|---|---|
| Run cycle shows "Cycle started; the map refreshes…" | Cold endpoint (>26 s). Wait 30 s: the map polls and updates itself. |
| Map unchanged after cloudburst | Use **Run simulation** (not "Cycle on live weather", which uses only real weather). Readings older than 30 min are ignored. |
| "Wrong demo key" | `make api-key`, then re-enter it. The API caches the key for 5 min after a rotation. |
| No email | Check spam. The subscription must be confirmed. Changes are emailed only into or out of HIGH/SEVERE or CRITICAL/CUT_OFF. |
| Dashboard won't load | Fall back to the terminal: `make simulate ARGS=cloudburst && make cycle` prints the same numbers. |
