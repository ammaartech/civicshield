import { useEffect, useState } from "react";
import { api } from "../api.js";
import {
  ACCESS_COLORS, ACCESS_LABEL, ACCESS_MEANING, LEVEL_COLORS, LEVEL_LABEL, LEVEL_MEANING, fmtMin, fmtPct, fmtTime,
} from "../theme.js";

function Spark({ history }) {
  if (!history || history.length < 2) return <p className="muted">History builds up each cycle.</p>;
  const w = 260;
  const h = 46;
  const pts = history.map((p, i) => [
    (i / (history.length - 1)) * w,
    h - Math.max(0, Math.min(1, p.flood_prob)) * h,
  ]);
  const line = pts.map(([x, y], i) => `${i ? "L" : "M"}${x.toFixed(1)},${y.toFixed(1)}`).join("");
  return (
    <svg className="spark" viewBox={`0 0 ${w} ${h}`} preserveAspectRatio="none" aria-label="Flood probability, last 24 h">
      <line x1="0" x2={w} y1={h * 0.2} y2={h * 0.2} className="spark__severe" />
      <path d={`${line}L${w},${h}L0,${h}Z`} className="spark__area" />
      <path d={line} className="spark__line" />
    </svg>
  );
}

export default function WardPanel({ ward, hospitalsById, onClose }) {
  const [history, setHistory] = useState(null);

  useEffect(() => {
    setHistory(null);
    if (!ward) return;
    let live = true;
    api
      .ward(ward.ward_id)
      .then((d) => live && setHistory(d.history))
      .catch(() => live && setHistory([]));
    return () => {
      live = false;
    };
  }, [ward?.ward_id, ward?.cycle_id]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!ward) {
    return (
      <section className="panel panel--empty">
        <h2>Ward detail</h2>
        <p className="muted">Select a ward on the map to see its chance of flooding, travel times and the hospital to send patients to.</p>
      </section>
    );
  }

  const normalH = hospitalsById[ward.nearest_hospital_normal];
  const floodH = hospitalsById[ward.nearest_open_hospital];
  const rerouted = ward.nearest_open_hospital && ward.nearest_open_hospital !== ward.nearest_hospital_normal;
  const delta =
    ward.eta_flood_min !== undefined && ward.eta_flood_min !== null
      ? ward.eta_flood_min - ward.eta_normal_min
      : null;

  return (
    <section className="panel ward" style={{ "--tone": LEVEL_COLORS[ward.level] || "#2a3f63" }}>
      <header className="ward__head">
        <div>
          <span className="eyebrow">Ward · {ward.ward_id}</span>
          <h2>{ward.name}</h2>
        </div>
        <button className="pill pill--icon" onClick={onClose} aria-label="Close ward detail">×</button>
      </header>

      {ward.level ? (
        <>
          <div className="gauge">
            <div className="gauge__fill" style={{ width: fmtPct(ward.flood_prob) }} />
            <span className="gauge__mark" style={{ left: "35%" }} />
            <span className="gauge__mark" style={{ left: "60%" }} />
            <span className="gauge__mark" style={{ left: "80%" }} />
          </div>
          <div className="ward__stats">
            <div>
              <span className="eyebrow">Chance of flood</span>
              <strong className="mono">{fmtPct(ward.flood_prob)}</strong>
            </div>
            <div>
              <span className="eyebrow">Flood risk</span>
              <strong><i className="swatch" style={{ background: LEVEL_COLORS[ward.level] }} />{LEVEL_LABEL[ward.level]}</strong>
            </div>
            <div>
              <span className="eyebrow">Hospital access</span>
              <strong><i className="swatch" style={{ background: ACCESS_COLORS[ward.access] }} />{ACCESS_LABEL[ward.access]}</strong>
            </div>
          </div>

          <p className="ward__meaning">
            {LEVEL_MEANING[ward.level]}. {ACCESS_MEANING[ward.access]}.
          </p>

          <div className="route">
            <div className="route__row">
              <span className="eyebrow">Normal</span>
              <span>{normalH?.name ?? ward.nearest_hospital_normal}</span>
              <span className="mono">{fmtMin(ward.eta_normal_min)}</span>
            </div>
            <div className={`route__row ${ward.access === "CUT_OFF" ? "route__row--cut" : ""}`}>
              <span className="eyebrow">Now</span>
              <span>
                {ward.access === "CUT_OFF"
                  ? "No safe route: the ward is flooded or every hospital is closed"
                  : floodH?.name ?? ward.nearest_open_hospital}
                {rerouted && <em className="tag">rerouted</em>}
              </span>
              <span className="mono">
                {fmtMin(ward.eta_flood_min)}
                {delta > 0.5 && <small> +{Math.round(delta)}</small>}
              </span>
            </div>
          </div>

          <dl className="facts">
            <div><dt>Rain, last 3 h</dt><dd className="mono">{ward.rain_3h_mm?.toFixed?.(1) ?? "—"} mm</dd></div>
            <div><dt>Water level</dt><dd className="mono">{ward.water_level_cm?.toFixed?.(0) ?? "—"} cm <small>({ward.water_source})</small></dd></div>
            <div><dt>Updated</dt><dd className="mono">{fmtTime(ward.updated_at)}</dd></div>
          </dl>

          <span className="eyebrow">Last 24 h</span>
          <Spark history={history} />
        </>
      ) : (
        <p className="muted">No prediction yet: run a cycle.</p>
      )}
    </section>
  );
}
