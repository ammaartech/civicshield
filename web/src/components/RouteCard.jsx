import { ACCESS_COLORS, accessForEta, fmtMin } from "../theme.js";

const shortName = (name) => (name ?? "").replace(/\s*\(demo\)$/, "");

function Intro({ onPinMode, pinMode, onLocate }) {
  return (
    <section className="panel routecard routecard--empty">
      <h2>Route to care</h2>
      <p className="muted">
        Drop a pin where you are. CivicShield finds the nearest hospital that is still open and
        reachable, and draws the way there around flooded wards.
      </p>
      <div className="routecard__actions">
        <button className={`pill ${pinMode ? "pill--primary" : ""}`} onClick={onPinMode} aria-pressed={pinMode}>
          {pinMode ? "Click the map…" : "Drop a pin"}
        </button>
        <button className="pill" onClick={onLocate}>Use my location</button>
      </div>
      <p className="muted small">Or click any ward to route from its centre.</p>
    </section>
  );
}

export default function RouteCard({ origin, route, loading, error, pinMode, onPinMode, onLocate, onClear, hospitalsById }) {
  if (!origin) return <Intro onPinMode={onPinMode} pinMode={pinMode} onLocate={onLocate} />;

  const from = origin.kind === "pin"
    ? `Your pin${route?.origin?.ward_name ? ` · ${route.origin.ward_name}` : ""}`
    : `From ${origin.label} (ward centre)`;
  const best = route?.route;
  const normal = route?.normal;
  const tone = route?.status === "OK" ? accessForEta(best?.eta_min) : "CUT_OFF";
  const offline = (route?.hospitals_offline || []).map((id) => shortName(hospitalsById[id]?.name ?? id));
  const avoided = route?.avoided_wards || [];
  const road = best?.source === "aws-location";

  return (
    <section className="panel routecard" style={{ "--tone": ACCESS_COLORS[tone] }}>
      <h2>
        Route to care <small>{from}</small>
      </h2>

      {loading && !route && <p className="muted">Finding the nearest open hospital…</p>}
      {error && <p className="msg msg--err">{error}</p>}

      {route && route.status !== "OK" && (
        <div className="routecard__cut">
          <strong>No safe route</strong>
          <p>{route.message}</p>
          {normal && (
            <p className="muted">
              On a dry day: {shortName(normal.hospital_name)}, {fmtMin(normal.eta_min)}.
            </p>
          )}
        </div>
      )}

      {route?.status === "OK" && best && (
        <>
          <div className="routecard__eta">
            <span className="routecard__min mono">{Math.round(best.eta_min)}</span>
            <span className="routecard__unit">min</span>
            {route.delay_min >= 1 && normal && (
              <span className="routecard__delay">
                +{Math.round(route.delay_min)} min vs dry day ({fmtMin(normal.eta_min)})
              </span>
            )}
          </div>
          <p className="routecard__to">
            to <b>{shortName(best.hospital_name)}</b>
            {route.rerouted && <em className="tag">rerouted</em>}
          </p>
          <dl className="facts">
            {best.distance_km != null && (
              <div><dt>Distance</dt><dd className="mono">{best.distance_km} km</dd></div>
            )}
            {road && best.drive_min != null && (
              <div><dt>Driving time today</dt><dd className="mono">{fmtMin(best.drive_min)} + flood delay</dd></div>
            )}
            {route.rerouted && normal && (
              <div><dt>Usually</dt><dd>{shortName(normal.hospital_name)} · {fmtMin(normal.eta_min)}</dd></div>
            )}
            {avoided.length > 0 && (
              <div><dt>Avoiding</dt><dd>{avoided.length} flooded ward{avoided.length > 1 ? "s" : ""}</dd></div>
            )}
            {offline.length > 0 && (
              <div><dt>Closed</dt><dd>{offline.join(", ")}</dd></div>
            )}
          </dl>
          {route.alternatives?.length > 0 && (
            <p className="muted small">
              Next best: {route.alternatives.map((a) => `${shortName(a.hospital_name)} · ${fmtMin(a.eta_min)}`).join("; ")}
            </p>
          )}
        </>
      )}

      {route && (
        <p className="routecard__src">
          {road
            ? "Road route with live traffic · AWS Location Service, slowed ward by ward for flooding"
            : "Approximate route through ward centres (Dijkstra). Unlock the operator controls for the real road route."}
        </p>
      )}

      <div className="routecard__actions">
        <button className={`pill ${pinMode ? "pill--primary" : ""}`} onClick={onPinMode} aria-pressed={pinMode}>
          {pinMode ? "Click the map…" : "Move pin"}
        </button>
        <button className="pill" onClick={onClear}>Clear</button>
      </div>
    </section>
  );
}
