import { Component, useCallback, useEffect, useMemo, useState } from "react";
import { api } from "./api.js";
import { ago, fmtTime } from "./theme.js";
import MapView from "./components/MapView.jsx";
import Kpis from "./components/Kpis.jsx";
import WardPanel from "./components/WardPanel.jsx";
import AlertFeed from "./components/AlertFeed.jsx";
import Operator from "./components/Operator.jsx";
import Legend from "./components/Legend.jsx";

const POLL_MS = 30_000;

// Keeps the rest of the dashboard usable if one panel (e.g. the map) throws.
class Guard extends Component {
  state = { error: null };
  static getDerivedStateFromError(error) {
    return { error };
  }
  render() {
    if (this.state.error) {
      return <div className="map-loading">{this.props.label} failed: {String(this.state.error.message)}</div>;
    }
    return this.props.children;
  }
}

export default function App() {
  const [wards, setWards] = useState([]);
  const [hospitals, setHospitals] = useState([]);
  const [cycle, setCycle] = useState(null);
  const [alerts, setAlerts] = useState([]);
  const [mode, setMode] = useState("risk"); // "risk" | "access"
  const [selected, setSelected] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(true);
  const [now, setNow] = useState(Date.now());

  const refresh = useCallback(async () => {
    try {
      const [w, h, c, a] = await Promise.all([
        api.wards(),
        api.hospitals(),
        api.latestCycle(),
        api.alerts(),
      ]);
      setWards(w.wards);
      setHospitals(h.hospitals);
      setCycle(c?.cycle ?? null);
      setAlerts(a.alerts);
      setError(null);
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refresh();
    const poll = setInterval(refresh, POLL_MS);
    const tick = setInterval(() => setNow(Date.now()), 1000);
    return () => {
      clearInterval(poll);
      clearInterval(tick);
    };
  }, [refresh]);

  const byId = useMemo(() => Object.fromEntries(wards.map((w) => [w.ward_id, w])), [wards]);
  const hospitalsById = useMemo(
    () => Object.fromEntries(hospitals.map((h) => [h.hospital_id, h])),
    [hospitals]
  );
  const severe = wards.filter((w) => w.level === "SEVERE").length;

  const offline = hospitals.filter((h) => h.offline).length;
  const count = (lv) => wards.filter((w) => w.level === lv).length;
  const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
  const high = count("HIGH");
  const watch = count("MEDIUM");
  const reach = offline
    ? `${plural(offline, "hospital")} offline, patients rerouted.`
    : "Every hospital is reachable.";
  const statement = !cycle
    ? "Waiting for the first prediction cycle."
    : severe
      ? `${plural(severe, "ward")} at severe flood risk. ${reach}`
      : high
        ? `${plural(high, "ward")} at high flood risk. ${reach}`
        : watch
          ? `${plural(watch, "ward")} on flood watch. ${reach}`
          : `All 30 wards are clear. ${reach}`;

  return (
    <div className={`shell ${severe ? "shell--alarm" : ""}`}>
      <header className="topbar">
        <a className="brand" href="/" aria-label="CivicShield home">
          <svg viewBox="0 0 32 32" className="brand__mark" aria-hidden="true">
            <path d="M16 3 27 7.5v7.8C27 22.4 22.3 27 16 29 9.7 27 5 22.4 5 15.3V7.5z" />
            <path className="brand__wave" d="M9.5 17.5c2.2-2.2 4.3 2.2 6.5 0s4.3 2.2 6.5 0" />
          </svg>
          <span className="brand__name">CivicShield</span>
        </a>

        <div className="topbar__actions">
          <div className="pill pill--status" role="status">
            <span className={`pulse ${error ? "pulse--down" : ""}`} aria-hidden="true" />
            {error ? (
              <span>API unreachable</span>
            ) : (
              <span>
                Last cycle <b className="mono">{cycle ? fmtTime(cycle.cycle_id) : "—"}</b>
                <span className="muted-inline"> · {cycle ? ago(cycle.cycle_id, now) : "never"}</span>
              </span>
            )}
          </div>
          <div className="seg" role="tablist" aria-label="Map layer">
            <button className="pill" role="tab" aria-selected={mode === "risk"} onClick={() => setMode("risk")}>
              Flood risk
            </button>
            <button className="pill" role="tab" aria-selected={mode === "access"} onClick={() => setMode("access")}>
              Hospital access
            </button>
          </div>
        </div>
      </header>

      <section className="intro">
        <p className="intro__eyebrow">Bengaluru · 30 wards · updated every 15 minutes</p>
        <h1 className="intro__statement">{statement}</h1>
        {cycle && (
          <p className="intro__meta">
            Model <span className="mono">{cycle.model_source}</span> · weather{" "}
            <span className="mono">{cycle.weather_source}</span>
          </p>
        )}
      </section>

      <Kpis
        wards={wards}
        hospitals={hospitals}
        cycle={cycle}
        selectedWard={selected ? byId[selected] : null}
        hospitalsById={hospitalsById}
      />

      <main className="grid">
        <section className="map-wrap" aria-label="Ward map">
          {loading && <div className="map-loading">Loading live ward state…</div>}
          <Guard label="Map">
            <MapView
              wards={wards}
              hospitals={hospitals}
              mode={mode}
              selected={selected}
              onSelect={setSelected}
            />
          </Guard>
          <Legend mode={mode} />
          <p className="map-note">Ward shapes are approximate cells around ward centres.</p>
        </section>

        <aside className="side">
          <WardPanel
            ward={selected ? byId[selected] : null}
            hospitalsById={hospitalsById}
            onClose={() => setSelected(null)}
          />
          <Operator onChanged={refresh} />
          <AlertFeed alerts={alerts} onSelect={setSelected} />
        </aside>
      </main>

      <footer className="foot">
        <span>CivicShield · BNMIT Cloud Computing</span>
        <span>
          Academic demo: synthetic model and fictional hospitals, not an official warning system.
        </span>
      </footer>
    </div>
  );
}
