// Colour language shared by the map, legend and panels.
// Flood risk reads as water depth: pale lavender -> cobalt -> deep navy.
// Hospital access is the alarm scale: calm -> amber -> orange -> red.
export const LEVEL_COLORS = {
  LOW: "#c4cbf2",
  MEDIUM: "#8798ff",
  HIGH: "#3a52ff",
  SEVERE: "#0d1a8f",
};

export const ACCESS_COLORS = {
  GOOD: "#c4cbf2",
  STRAINED: "#f1b93a",
  CRITICAL: "#ec7a32",
  CUT_OFF: "#e5484d",
};

export const LEVEL_ORDER = ["LOW", "MEDIUM", "HIGH", "SEVERE"];
export const ACCESS_ORDER = ["GOOD", "STRAINED", "CRITICAL", "CUT_OFF"];

export const LEVEL_HINT = {
  LOW: "P < 0.35",
  MEDIUM: "0.35 – 0.60",
  HIGH: "0.60 – 0.80",
  SEVERE: "P ≥ 0.80 · impassable",
};
export const ACCESS_HINT = {
  GOOD: "≤ 15 min",
  STRAINED: "≤ 30 min",
  CRITICAL: "> 30 min",
  CUT_OFF: "no route",
};

export const fmtMin = (m) => (m === null || m === undefined ? "—" : `${Math.round(m)} min`);
export const fmtPct = (p) => (p === null || p === undefined ? "—" : `${Math.round(p * 100)}%`);

export function fmtTime(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  return d.toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

export function ago(iso, now = Date.now()) {
  if (!iso) return "never";
  const s = Math.max(0, Math.round((now - new Date(iso).getTime()) / 1000));
  if (s < 60) return `${s}s ago`;
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  return `${Math.round(s / 3600)} h ago`;
}
