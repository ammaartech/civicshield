function Kpi({ label, value, unit, tone, detail, delay }) {
  return (
    <div className={`kpi kpi--${tone}`} style={{ animationDelay: `${delay}ms` }}>
      <span className="kpi__label">
        <i className="kpi__dot" aria-hidden="true" />
        {label}
      </span>
      <span className="kpi__value">
        {value}
        {unit && <small>{unit}</small>}
      </span>
      <span className="kpi__detail">{detail}</span>
    </div>
  );
}

export default function Kpis({ wards, hospitals, cycle }) {
  const scored = wards.filter((w) => w.level);
  const high = scored.filter((w) => w.level === "HIGH" || w.level === "SEVERE").length;
  const severe = scored.filter((w) => w.level === "SEVERE").length;
  const far = scored.filter((w) => w.access === "CRITICAL" || w.access === "CUT_OFF").length;
  const cutOff = scored.filter((w) => w.access === "CUT_OFF").length;
  const offline = hospitals.filter((h) => h.offline);
  const avg = cycle?.avg_eta_flood_min;

  return (
    <section className="kpis" aria-label="Key indicators">
      <Kpi
        label="High-risk wards"
        value={high}
        unit={`/ ${scored.length || 30}`}
        tone={severe ? "red" : high ? "amber" : "calm"}
        detail={severe ? `${severe} severe` : "HIGH or SEVERE"}
        delay={0}
      />
      <Kpi
        label="Wards > 30 min to care"
        value={far}
        tone={cutOff ? "red" : far ? "amber" : "calm"}
        detail={cutOff ? `${cutOff} cut off` : "critical or cut off"}
        delay={70}
      />
      <Kpi
        label="Hospitals offline"
        value={offline.length}
        unit={`/ ${hospitals.length || 10}`}
        tone={offline.length ? "red" : "calm"}
        detail={offline.length ? offline.map((h) => h.ward_id.replace("_", " ")).join(", ") : "all open"}
        delay={140}
      />
      <Kpi
        label="Avg ETA (reachable)"
        value={avg === null || avg === undefined ? "—" : Math.round(avg)}
        unit={avg === null || avg === undefined ? "" : "min"}
        tone={avg > 15 ? "amber" : "calm"}
        detail={
          cycle
            ? `model ${cycle.model_latency_ms} ms${cycle.model_cold_start ? " · cold start" : ""}`
            : "no cycle yet"
        }
        delay={210}
      />
    </section>
  );
}
