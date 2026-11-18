import { ACCESS_COLORS, ACCESS_HINT, ACCESS_ORDER, LEVEL_COLORS, LEVEL_HINT, LEVEL_ORDER } from "../theme.js";

export default function Legend({ mode }) {
  const order = mode === "risk" ? LEVEL_ORDER : ACCESS_ORDER;
  const colors = mode === "risk" ? LEVEL_COLORS : ACCESS_COLORS;
  const hints = mode === "risk" ? LEVEL_HINT : ACCESS_HINT;
  return (
    <div className="legend" aria-label="Legend">
      <span className="eyebrow">{mode === "risk" ? "Flood risk" : "Time to open hospital"}</span>
      {order.map((k) => (
        <div className="legend__row" key={k}>
          <i style={{ background: colors[k] }} />
          <span>{k.replace("_", " ")}</span>
          <small>{hints[k]}</small>
        </div>
      ))}
      <div className="legend__row">
        <i className="legend__hosp" />
        <span>Hospital</span>
        <small>grey = offline</small>
      </div>
    </div>
  );
}
