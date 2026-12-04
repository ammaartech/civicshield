import { ACCESS_COLORS, ACCESS_LABEL, LEVEL_COLORS, LEVEL_LABEL, fmtTime } from "../theme.js";

export default function AlertFeed({ alerts, onSelect }) {
  return (
    <section className="panel feed">
      <h2>
        Alert feed <small>changes · emailed to subscribers</small>
      </h2>
      {alerts.length === 0 ? (
        <p className="muted">Quiet. Alerts appear when a ward reaches Warning or Danger, recovers, or loses its route to a hospital.</p>
      ) : (
        <ol>
          {alerts.map((a, i) => {
            const colors = a.field === "level" ? LEVEL_COLORS : ACCESS_COLORS;
            const labels = a.field === "level" ? LEVEL_LABEL : ACCESS_LABEL;
            return (
              <li key={`${a.cycle_id}-${a.ward_id}-${a.field}-${i}`} className={`feed__item feed__item--${a.direction}`}>
                <button onClick={() => onSelect(a.ward_id)}>
                  <span className="feed__arrow" aria-hidden="true">{a.direction === "worse" ? "▲" : "▼"}</span>
                  <span className="feed__name">{a.name ?? a.ward_id}</span>
                  <span className="feed__what">
                    {a.field === "level" ? "flood risk" : "hospital"}{" "}
                    <b><i className="swatch" style={{ background: colors[a.from] }} />{labels[a.from]}</b> →{" "}
                    <b><i className="swatch" style={{ background: colors[a.to] }} />{labels[a.to]}</b>
                  </span>
                  <time className="mono">{fmtTime(a.cycle_id)}</time>
                </button>
              </li>
            );
          })}
        </ol>
      )}
    </section>
  );
}
