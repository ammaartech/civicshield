import { useEffect, useRef } from "react";
import L from "leaflet";
import cells from "../data/wardCells.json";
import { ACCESS_COLORS, LEVEL_COLORS, fmtPct } from "../theme.js";

const OSM = "https://tile.openstreetmap.org/{z}/{x}/{y}.png";
const OSM_ATTR =
  '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors';

function styleFor(ward, mode, isSelected) {
  if (!ward?.level) {
    return { color: "#2a3f63", weight: 1, fillColor: "#0b1628", fillOpacity: 0.35 };
  }
  const color = mode === "risk" ? LEVEL_COLORS[ward.level] : ACCESS_COLORS[ward.access];
  const calm = mode === "risk" ? ward.level === "LOW" : ward.access === "GOOD";
  return {
    color: isSelected ? "#ffffff" : color,
    weight: isSelected ? 3 : calm ? 1 : 2,
    fillColor: color,
    fillOpacity: calm ? 0.28 : 0.55,
    dashArray: mode === "access" && ward.access === "CUT_OFF" ? "6 4" : null,
    className: isAlarm(ward, mode) ? "cell cell--alarm" : "cell",
  };
}

// SEVERE wards (risk view) and CUT_OFF wards (access view) pulse.
function isAlarm(ward, mode) {
  if (!ward?.level) return false;
  return mode === "risk" ? ward.level === "SEVERE" : ward.access === "CUT_OFF";
}

function hospitalIcon(h) {
  return L.divIcon({
    className: "",
    html: `<div class="hosp ${h.offline ? "hosp--off" : ""}" title="${h.name}">
             <span class="hosp__cross"></span>
           </div>`,
    iconSize: [22, 22],
    iconAnchor: [11, 11],
  });
}

export default function MapView({ wards, hospitals, mode, selected, onSelect }) {
  const el = useRef(null);
  const map = useRef(null);
  const cellLayer = useRef(null);
  const hospLayer = useRef(null);
  const state = useRef({ wards: {}, mode, selected });

  // Create the map once.
  useEffect(() => {
    const m = L.map(el.current, { zoomControl: false, attributionControl: true, minZoom: 10 });
    L.control.zoom({ position: "bottomleft" }).addTo(m);
    L.tileLayer(OSM, { maxZoom: 17, attribution: OSM_ATTR, className: "tiles-dark" }).addTo(m);

    cellLayer.current = L.geoJSON(cells, {
      style: (f) => {
        const s = state.current;
        return styleFor(s.wards[f.properties.ward_id], s.mode, s.selected === f.properties.ward_id);
      },
      onEachFeature: (f, layer) => {
        layer.on("click", () => onSelect(f.properties.ward_id));
        layer.bindTooltip("", { sticky: true, className: "tip", direction: "top" });
        layer.on("tooltipopen", () => {
          const w = state.current.wards[f.properties.ward_id];
          layer.setTooltipContent(
            w?.level
              ? `<b>${f.properties.name}</b><br>${w.level} · P ${fmtPct(w.flood_prob)} · ${w.access.replace("_", " ")}`
              : `<b>${f.properties.name}</b><br>no cycle yet`
          );
        });
      },
    }).addTo(m);
    hospLayer.current = L.layerGroup().addTo(m);
    m.fitBounds(cellLayer.current.getBounds(), { padding: [12, 12] });
    map.current = m;

    const ro = new ResizeObserver(() => m.invalidateSize());
    ro.observe(el.current);
    return () => {
      ro.disconnect();
      m.remove();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Restyle cells whenever data, layer mode or selection change.
  useEffect(() => {
    state.current = {
      wards: Object.fromEntries(wards.map((w) => [w.ward_id, w])),
      mode,
      selected,
    };
    cellLayer.current?.setStyle((f) => {
      const s = state.current;
      return styleFor(s.wards[f.properties.ward_id], s.mode, s.selected === f.properties.ward_id);
    });
    // Leaflet's setStyle ignores className; toggle the alarm class on the paths directly.
    cellLayer.current?.eachLayer((layer) => {
      const ward = state.current.wards[layer.feature.properties.ward_id];
      layer.getElement()?.classList.toggle("cell--alarm", isAlarm(ward, mode));
    });
  }, [wards, mode, selected]);

  // Hospital markers: grey + struck through when offline.
  useEffect(() => {
    const layer = hospLayer.current;
    if (!layer) return;
    layer.clearLayers();
    hospitals.forEach((h) => {
      L.marker([h.lat, h.lon], { icon: hospitalIcon(h), keyboard: false })
        .bindTooltip(
          `<b>${h.name}</b><br>${h.type} · ${h.beds} beds<br>${h.offline ? "OFFLINE: ward flooded" : "open"}`,
          { className: "tip", direction: "top", offset: [0, -8] }
        )
        .on("click", () => onSelect(h.ward_id))
        .addTo(layer);
    });
  }, [hospitals, onSelect]);

  return <div ref={el} className="map" />;
}
