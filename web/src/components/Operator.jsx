import { useEffect, useRef, useState } from "react";
import { KEY_STORE, api, readKey } from "../api.js";

const SCENARIOS = [
  { id: "clear", label: "Clear", hint: "reset" },
  { id: "moderate", label: "Moderate", hint: "25 mm / 3 h" },
  { id: "heavy", label: "Heavy", hint: "60 mm / 3 h" },
  { id: "cloudburst", label: "Cloudburst", hint: "120 mm, SE cell" },
];

export default function Operator({ onChanged }) {
  const [key, setKey] = useState(readKey);
  const [draft, setDraft] = useState("");
  const [scenario, setScenario] = useState("cloudburst");
  const [busy, setBusy] = useState(null);
  const [msg, setMsg] = useState(null);
  const [email, setEmail] = useState("");
  const [elapsed, setElapsed] = useState(0);
  const started = useRef(0);

  // Wake the model as soon as the presenter unlocks, so the first cycle is warm.
  useEffect(() => {
    if (key) api.warm(key).catch(() => {});
  }, [key]);

  useEffect(() => {
    if (!busy) return;
    const t = setInterval(() => setElapsed((performance.now() - started.current) / 1000), 200);
    return () => clearInterval(t);
  }, [busy]);

  const saveKey = (e) => {
    e.preventDefault();
    const k = draft.trim();
    if (!k) return;
    try {
      localStorage.setItem(KEY_STORE, k);
    } catch {
      /* private mode: keep in memory only */
    }
    setKey(k);
    setDraft("");
  };

  const lock = () => {
    try {
      localStorage.removeItem(KEY_STORE);
    } catch {
      /* ignore */
    }
    setKey("");
  };

  async function act(kind, fn) {
    started.current = performance.now();
    setElapsed(0);
    setBusy(kind);
    setMsg(null);
    try {
      const out = await fn();
      const secs = (performance.now() - started.current) / 1000;
      setMsg({ ok: true, text: describe(kind, out, secs) });
      await onChanged();
    } catch (e) {
      if (e.status === 401) lock();
      setMsg({ ok: false, text: e.status === 401 ? "Wrong demo key: locked again." : e.message });
    } finally {
      setBusy(null);
    }
  }

  const subscribe = (e) => {
    e.preventDefault();
    act("subscribe", () => api.subscribe(email.trim())).then(() => setEmail(""));
  };

  return (
    <section className="panel operator">
      <h2>
        Operator <small>{key ? "demo controls unlocked" : "locked"}</small>
      </h2>

      {key ? (
        <>
          <div className="scenarios" role="radiogroup" aria-label="Simulated sensor scenario">
            {SCENARIOS.map((s) => (
              <button
                key={s.id}
                role="radio"
                aria-checked={scenario === s.id}
                className={`pill scenario scenario--${s.id}`}
                onClick={() => setScenario(s.id)}
              >
                <span>{s.label}</span>
                <small>{s.hint}</small>
              </button>
            ))}
          </div>
          <div className="actions">
            <button
              className="pill pill--primary"
              disabled={!!busy}
              onClick={() => act("simulate", () => api.simulate(key, scenario, true))}
              title="Publish the scenario's sensor readings, wait for them to land, then run a prediction cycle"
            >
              {busy === "simulate" ? `Simulating… ${elapsed.toFixed(0)}s` : "Run simulation"}
            </button>
            <button
              className="pill"
              disabled={!!busy}
              onClick={() => act("cycle", () => api.runCycle(key))}
              title="Run a cycle on live Open-Meteo weather and the latest sensor readings"
            >
              {busy === "cycle" ? `Running… ${elapsed.toFixed(0)}s` : "Cycle on live weather"}
            </button>
          </div>
          <button className="link" onClick={lock}>Lock controls</button>
        </>
      ) : (
        <form className="unlock" onSubmit={saveKey}>
          <input
            type="password"
            placeholder="Demo key"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            aria-label="Demo key"
            autoComplete="off"
          />
          <button className="pill" type="submit">Unlock</button>
        </form>
      )}

      <form className="subscribe" onSubmit={subscribe}>
        <input
          type="email"
          placeholder="Email for flood alerts"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          aria-label="Email for flood alerts"
          required
        />
        <button className="pill" type="submit" disabled={busy === "subscribe"}>Subscribe</button>
      </form>

      {msg && <p className={`msg ${msg.ok ? "msg--ok" : "msg--err"}`} role="status">{msg.text}</p>}
    </section>
  );
}

function cycleText(c) {
  if (!c) return "";
  if (c.status === "RUNNING") return c.message;
  const s = c.summary;
  const danger = s.wards_by_level?.SEVERE ?? 0;
  const parts = [
    danger ? `${danger} ward${danger === 1 ? "" : "s"} in danger` : `${s.high_risk_wards} on warning`,
    `${s.hospitals_offline.length} hospital${s.hospitals_offline.length === 1 ? "" : "s"} closed`,
  ];
  if (s.alerts_sent) parts.push(`alert emailed (${s.alert_channel === "ses" ? "HTML, SES" : "SNS"})`);
  const model = s.model_cold_start ? "model cold start" : `model ${s.model_latency_ms} ms`;
  return `${parts.join(", ")} · ${model}`;
}

function describe(kind, out, secs) {
  const t = `${secs.toFixed(1)} s`;
  if (kind === "simulate") {
    const n = out.affected_wards?.length ?? 0;
    const head = `${out.scenario[0].toUpperCase()}${out.scenario.slice(1)}: ${out.published} sensors via IoT Core${n ? `, ${n} wards hit` : ""}.`;
    return `${head} ${cycleText(out.cycle)} (${t} end to end)`;
  }
  if (kind === "cycle") return `${cycleText(out)} (${t})`;
  return out.message;
}
