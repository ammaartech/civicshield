import { Component, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "./api.js";
import { ago, fmtTime } from "./theme.js";
import MapView from "./components/MapView.jsx";
import Kpis from "./components/Kpis.jsx";
import WardPanel from "./components/WardPanel.jsx";
import AlertFeed from "./components/AlertFeed.jsx";
import Operator from "./components/Operator.jsx";
import Legend from "./components/Legend.jsx";
import RouteCard from "./components/RouteCard.jsx";

const POLL_MS = 30_000;
const SIDE_TABS = [
  { id: "ward", label: "Ward & route" },
  { id: "ops", label: "Operator" },
  { id: "alerts", label: "Alerts" },
];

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
  // Route to care: from a dropped "You" pin or a clicked ward's centre.
  const [origin, setOrigin] = useState(null); // {kind: "pin"|"ward", lat, lon, label?}
  const [route, setRoute] = useState(null);
  const [routeLoading, setRouteLoading] = useState(false);
  const [routeError, setRouteError] = useState(null);
  const [pinMode, setPinMode] = useState(false);
  const [sideTab, setSideTab] = useState("ward"); // "ward" | "ops" | "alerts"
  const routeSeq = useRef(0);
  const sideBody = useRef(null);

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

  // Deep links: /?ward=BELLANDUR (from an alert email) opens that ward.
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const ward = params.get("ward");
    if (ward) setSelected(ward.toUpperCase());
    // /?pin=12.93,77.62 opens with a route from that point (shareable demo link).
    const [lat, lon] = (params.get("pin") || "").split(",").map(Number);
    if (Number.isFinite(lat) && Number.isFinite(lon)) setOrigin({ kind: "pin", lat, lon });
  }, []);

  // Re-plan whenever the start point moves or a new cycle lands (not on every poll).
  const cycleId = cycle?.cycle_id;
  useEffect(() => {
    if (!origin) {
      setRoute(null);
      setRouteError(null);
      return;
    }
    const seq = ++routeSeq.current;
    setRouteLoading(true);
    setRouteError(null);
    api
      .route(origin.lat, origin.lon)
      .then((r) => seq === routeSeq.current && setRoute(r))
      .catch((e) => {
        if (seq !== routeSeq.current) return;
        setRoute(null);
        setRouteError(e.status === 401 ? "The saved demo key is wrong: lock and unlock again." : e.message);
      })
      .finally(() => seq === routeSeq.current && setRouteLoading(false));
  }, [origin, cycleId]);

  const byId = useMemo(() => Object.fromEntries(wards.map((w) => [w.ward_id, w])), [wards]);

  const selectWard = useCallback(
    (id) => {
      setSelected(id);
      setSideTab("ward");
      sideBody.current?.scrollTo({ top: 0, behavior: "smooth" });
      const w = byId[id];
      if (w) setOrigin({ kind: "ward", lat: w.lat, lon: w.lon, label: w.name });
    },
    [byId]
  );
  const dropPin = useCallback((lat, lon) => {
    setOrigin({ kind: "pin", lat, lon });
    setPinMode(false);
    setSideTab("ward");
  }, []);
  const locate = useCallback(() => {
    if (!navigator.geolocation) {
      setRouteError("This browser cannot share its location.");
      return;
    }
    navigator.geolocation.getCurrentPosition(
      (p) => dropPin(p.coords.latitude, p.coords.longitude),
      () => setRouteError("Location permission was refused. Drop a pin instead."),
      { enableHighAccuracy: true, timeout: 10000 }
    );
  }, [dropPin]);
  const clearRoute = useCallback(() => {
    setOrigin(null);
    setPinMode(false);
  }, []);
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
  const reachText = offline
    ? `${plural(offline, "hospital")} closed, patients rerouted.`
    : "Every hospital is open.";
  const statement = !cycle
    ? "Waiting for the first prediction cycle."
    : severe
      ? `${plural(severe, "ward")} in danger of flooding. ${reachText}`
      : high
        ? `Flood warning in ${plural(high, "ward")}. ${reachText}`
        : watch
          ? `${plural(watch, "ward")} on flood watch. ${reachText}`
          : `All 30 wards are clear. ${reachText}`;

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
        route={route}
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
              onSelect={selectWard}
              pinMode={pinMode}
              onPin={dropPin}
              origin={origin}
              route={route}
            />
          </Guard>
          <div className="map-tools">
            <button
              className={`pill map-tools__pin ${pinMode ? "pill--primary" : ""}`}
              onClick={() => setPinMode((v) => !v)}
              aria-pressed={pinMode}
            >
              <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 2a7 7 0 0 0-7 7c0 5.2 7 13 7 13s7-7.8 7-13a7 7 0 0 0-7-7zm0 9.5A2.5 2.5 0 1 1 12 6.5a2.5 2.5 0 0 1 0 5z" /></svg>
              {pinMode ? "Click where you are" : "Drop a pin"}
            </button>
            {routeLoading && <span className="map-tools__busy">Routing…</span>}
          </div>
          <Legend mode={mode} />
          <p className="map-note">Ward shapes are approximate cells around ward centres.</p>
        </section>

        <aside className="side">
          <div className="seg side__tabs" role="tablist" aria-label="Side panel">
            {SIDE_TABS.map((t) => (
              <button
                key={t.id}
                id={`tab-${t.id}`}
                className="pill"
                role="tab"
                aria-selected={sideTab === t.id}
                aria-controls={`pane-${t.id}`}
                onClick={() => setSideTab(t.id)}
              >
                {t.label}
                {t.id === "alerts" && alerts.length > 0 && <span className="tabcount mono">{alerts.length}</span>}
              </button>
            ))}
          </div>
          {/* Every pane stays mounted (Operator keeps in-flight state); only the active one shows. */}
          <div className="side__body" ref={sideBody}>
            <div id="pane-ward" role="tabpanel" aria-labelledby="tab-ward" className={`side__pane ${selected ? "side__pane--ward-first" : ""}`} hidden={sideTab !== "ward"}>
              <RouteCard
                origin={origin}
                route={route}
                loading={routeLoading}
                error={routeError}
                pinMode={pinMode}
                onPinMode={() => setPinMode((v) => !v)}
                onLocate={locate}
                onClear={clearRoute}
                hospitalsById={hospitalsById}
              />
              <WardPanel
                ward={selected ? byId[selected] : null}
                hospitalsById={hospitalsById}
                onClose={() => setSelected(null)}
              />
            </div>
            <div id="pane-ops" role="tabpanel" aria-labelledby="tab-ops" className="side__pane" hidden={sideTab !== "ops"}>
              <Operator onChanged={refresh} />
            </div>
            <div id="pane-alerts" role="tabpanel" aria-labelledby="tab-alerts" className="side__pane" hidden={sideTab !== "alerts"}>
              <AlertFeed alerts={alerts} onSelect={selectWard} />
            </div>
          </div>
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
