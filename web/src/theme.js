// Colour language shared by the map, legend and panels (palette: forest & sage).
// Flood risk reads as water depth: pale blue -> steel blue -> deep navy, which
// stands apart from the green UI accent. Hospital access is the alarm scale.
export const LEVEL_COLORS = {
  LOW: "#d6e2f0",
  MEDIUM: "#7fa3cf",
  HIGH: "#2f5f9e",
  SEVERE: "#12305c",
};

export const ACCESS_COLORS = {
  GOOD: "#dfe7dc",
  STRAINED: "#f1b93a",
  CRITICAL: "#ec7a32",
  CUT_OFF: "#d64545",
};

export const LEVEL_ORDER = ["LOW", "MEDIUM", "HIGH", "SEVERE"];
export const ACCESS_ORDER = ["GOOD", "STRAINED", "CRITICAL", "CUT_OFF"];

// Plain wording for people. The API keeps the codes (LOW, CUT_OFF, ...);
// src/shared/constants.py has the same labels for the alert emails.
export const LEVEL_LABEL = { LOW: "Low", MEDIUM: "Watch", HIGH: "Warning", SEVERE: "Danger" };
export const LEVEL_MEANING = {
  LOW: "Flooding unlikely",
  MEDIUM: "Flooding possible",
  HIGH: "Flooding likely",
  SEVERE: "Flooding very likely, roads impassable",
};
export const ACCESS_LABEL = {
  GOOD: "Good access",
  STRAINED: "Slower access",
  CRITICAL: "Hard to reach",
  CUT_OFF: "No safe route",
};
export const ACCESS_MEANING = {
  GOOD: "Hospital within 15 min",
  STRAINED: "Nearest open hospital 15–30 min away",
  CRITICAL: "Nearest open hospital over 30 min away",
  CUT_OFF: "Ambulances cannot get through",
};

export const LEVEL_HINT = {
  LOW: "under 35%",
  MEDIUM: "35–60%",
  HIGH: "60–80%",
  SEVERE: "80%+ · impassable",
};
export const ACCESS_HINT = {
  GOOD: "≤ 15 min",
  STRAINED: "15–30 min",
  CRITICAL: "> 30 min",
  CUT_OFF: "no route",
};

export const accessForEta = (m) =>
  m === null || m === undefined ? "CUT_OFF" : m <= 15 ? "GOOD" : m <= 30 ? "STRAINED" : "CRITICAL";

// Hospital names carry a "(demo)" suffix; drop it where space is tight.
export const shortName = (name) => (name ?? "").replace(/\s*\(demo\)$/, "");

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
