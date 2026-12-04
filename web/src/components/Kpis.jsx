function Kpi({ label, value, unit, tone, detail, delay, title }) {
  return (
    <div className={`kpi kpi--${tone}`} style={{ animationDelay: `${delay}ms` }} title={title}>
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

const ACCESS_TONE = { GOOD: "calm", STRAINED: "amber", CRITICAL: "red", CUT_OFF: "red" };
const shortName = (h, id) => (h?.name ?? id ?? "").replace(/\s*\(demo\)$/, "");

// ETA card: the planned route (pin or ward) if there is one, else the selected ward.
function routeEta(route) {
  const from = route.origin.ward_name;
  const label = route.origin.ward_name ? `ETA from your route · ${from}` : "ETA to care";
  if (route.status !== "OK" || !route.route) {
    return { label, value: "Cut off", unit: "", tone: "red", detail: "No safe route right now" };
  }
  const r = route.route;
  const eta = r.eta_min;
  const tone = eta > 30 ? "red" : eta > 15 ? "amber" : "calm";
  const detail = `→ ${shortName({ name: r.hospital_name })}${route.rerouted ? " (rerouted)" : ""}`
    + (route.normal ? ` · usually ${Math.round(route.normal.eta_min)} min` : "");
  return { label, value: Math.round(eta), unit: "min", tone, detail, title: detail };
}

// ETA card for the ward selected on the map: flood-time ETA now vs the normal ETA.
function selectedEta(ward, hospitalsById) {
  if (!ward) {
    return { label: "ETA to care", value: "—", unit: "", tone: "calm",
             detail: "Select a ward on the map" };
  }
  const label = `ETA from ${ward.name}`;
  const normalName = shortName(hospitalsById[ward.nearest_hospital_normal], ward.nearest_hospital_normal);
  const normal = ward.eta_normal_min == null ? "" : `normal ${Math.round(ward.eta_normal_min)} min`;
  if (ward.eta_flood_min == null) {
    return { label, value: "Cut off", unit: "", tone: "red",
             detail: `No safe route now · ${normal}`, title: `Normally ${normalName}, ${normal}` };
  }
  const nowName = shortName(hospitalsById[ward.nearest_open_hospital], ward.nearest_open_hospital);
  const rerouted = ward.nearest_open_hospital !== ward.nearest_hospital_normal;
  const detail = rerouted
    ? `→ ${nowName} (rerouted) · ${normal} to ${normalName}`
    : `→ ${nowName} · ${normal}`;
  return { label, value: Math.round(ward.eta_flood_min), unit: "min",
           tone: ACCESS_TONE[ward.access] ?? "calm", detail, title: detail };
}

export default function Kpis({ wards, hospitals, cycle, selectedWard, hospitalsById = {}, route }) {
  const scored = wards.filter((w) => w.level);
  const high = scored.filter((w) => w.level === "HIGH" || w.level === "SEVERE").length;
  const severe = scored.filter((w) => w.level === "SEVERE").length;
  const far = scored.filter((w) => w.access === "CRITICAL" || w.access === "CUT_OFF").length;
  const cutOff = scored.filter((w) => w.access === "CUT_OFF").length;
  const offline = hospitals.filter((h) => h.offline);
  const eta = route ? routeEta(route) : selectedEta(selectedWard, hospitalsById);

  return (
    <section className="kpis" aria-label="Key indicators">
      <Kpi
        label="Wards on warning or danger"
        value={high}
        unit={`/ ${scored.length || 30}`}
        tone={severe ? "red" : high ? "amber" : "calm"}
        detail={severe ? `${severe} in danger` : "flooding likely"}
        delay={0}
      />
      <Kpi
        label="Wards > 30 min to care"
        value={far}
        tone={cutOff ? "red" : far ? "amber" : "calm"}
        detail={cutOff ? `${cutOff} with no safe route` : "hard to reach or cut off"}
        delay={70}
      />
      <Kpi
        label="Hospitals closed"
        value={offline.length}
        unit={`/ ${hospitals.length || 10}`}
        tone={offline.length ? "red" : "calm"}
        detail={offline.length ? offline.map((h) => h.ward_id.replace("_", " ")).join(", ") : "all open"}
        delay={140}
      />
      <Kpi
        label={eta.label}
        value={eta.value}
        unit={eta.unit}
        tone={eta.tone}
        detail={eta.detail}
        title={eta.title}
        delay={210}
      />
    </section>
  );
}
