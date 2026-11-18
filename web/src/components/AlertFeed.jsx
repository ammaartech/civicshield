import { ACCESS_COLORS, LEVEL_COLORS, fmtTime } from "../theme.js";

export default function AlertFeed({ alerts, onSelect }) {
  return (
    <section className="panel feed">
      <h2>
        Alert feed <small>state changes · emailed via SNS</small>
      </h2>
      {alerts.length === 0 ? (
        <p className="muted">Quiet. Alerts appear when a ward enters or leaves HIGH/SEVERE risk or loses hospital access.</p>
      ) : (
        <ol>
          {alerts.map((a, i) => {
            const colors = a.field === "level" ? LEVEL_COLORS : ACCESS_COLORS;
            return (
              <li key={`${a.cycle_id}-${a.ward_id}-${a.field}-${i}`} className={`feed__item feed__item--${a.direction}`}>
                <button onClick={() => onSelect(a.ward_id)}>
                  <span className="feed__arrow" aria-hidden="true">{a.direction === "worse" ? "▲" : "▼"}</span>
                  <span className="feed__name">{a.name ?? a.ward_id}</span>
                  <span className="feed__what">
                    {a.field === "level" ? "risk" : "access"}{" "}
                    <b style={{ color: colors[a.from] }}>{a.from.replace("_", " ")}</b> →{" "}
                    <b style={{ color: colors[a.to] }}>{a.to.replace("_", " ")}</b>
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
