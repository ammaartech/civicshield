import { useState } from "react";
import { api } from "../api.js";

const KEY_STORE = "civicshield.demoKey";
const SCENARIOS = [
  { id: "clear", label: "Clear", hint: "reset" },
  { id: "moderate", label: "Moderate", hint: "25 mm / 3 h" },
  { id: "heavy", label: "Heavy", hint: "60 mm / 3 h" },
  { id: "cloudburst", label: "Cloudburst", hint: "120 mm, SE cell" },
];

function readKey() {
  try {
    return localStorage.getItem(KEY_STORE) || "";
  } catch {
    return "";
  }
}

export default function Operator({ onChanged }) {
  const [key, setKey] = useState(readKey);
  const [draft, setDraft] = useState("");
  const [scenario, setScenario] = useState("cloudburst");
  const [busy, setBusy] = useState(null);
  const [msg, setMsg] = useState(null);
  const [email, setEmail] = useState("");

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
    setBusy(kind);
    setMsg(null);
    try {
      const out = await fn();
      setMsg({ ok: true, text: describe(kind, out) });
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
              className="pill"
              disabled={!!busy}
              onClick={() => act("simulate", () => api.simulate(key, scenario))}
            >
              {busy === "simulate" ? "Publishing…" : "1 · Simulate sensors"}
            </button>
            <button
              className="pill pill--primary"
              disabled={!!busy}
              onClick={() => act("cycle", () => api.runCycle(key))}
            >
              {busy === "cycle" ? "Running cycle…" : "2 · Run cycle now"}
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

function describe(kind, out) {
  if (kind === "simulate") {
    const n = out.affected_wards?.length ?? 0;
    return `Published ${out.published} sensor readings via IoT Core (${out.scenario}${n ? `: ${n} wards hit` : ""}). Now run a cycle.`;
  }
  if (kind === "cycle") {
    if (out.status === "RUNNING") return out.message;
    const s = out.summary;
    return `Cycle done: ${s.high_risk_wards} high-risk wards, ${s.hospitals_offline.length} hospitals offline, ${s.alerts_sent} alert change(s).`;
  }
  return out.message;
}
