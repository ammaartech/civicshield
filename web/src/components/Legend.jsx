import {
  ACCESS_COLORS, ACCESS_HINT, ACCESS_LABEL, ACCESS_ORDER, LEVEL_COLORS, LEVEL_HINT, LEVEL_LABEL, LEVEL_ORDER,
} from "../theme.js";

export default function Legend({ mode }) {
  const order = mode === "risk" ? LEVEL_ORDER : ACCESS_ORDER;
  const colors = mode === "risk" ? LEVEL_COLORS : ACCESS_COLORS;
  const hints = mode === "risk" ? LEVEL_HINT : ACCESS_HINT;
  const labels = mode === "risk" ? LEVEL_LABEL : ACCESS_LABEL;
  return (
    <div className="legend" aria-label="Legend">
      <span className="eyebrow">{mode === "risk" ? "Chance of flooding" : "Time to an open hospital"}</span>
      {order.map((k) => (
        <div className="legend__row" key={k}>
          <i style={{ background: colors[k] }} />
          <span>{labels[k]}</span>
          <small>{hints[k]}</small>
        </div>
      ))}
      <div className="legend__row">
        <i className="legend__hosp" />
        <span>Hospital</span>
        <small>grey = closed</small>
      </div>
    </div>
  );
}
