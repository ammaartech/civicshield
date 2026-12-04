import { useEffect, useRef } from "react";
import L from "leaflet";
import cells from "../data/wardCells.json";
import { ACCESS_COLORS, ACCESS_LABEL, LEVEL_COLORS, LEVEL_LABEL, fmtPct } from "../theme.js";

const OSM = "https://tile.openstreetmap.org/{z}/{x}/{y}.png";
const OSM_ATTR =
  '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors';
const ROUTE_COLOR = "#1f5f3f"; // forest accent: the way to go
const NORMAL_COLOR = "#4f5b52";

function styleFor(ward, mode, isSelected, avoided) {
  if (!ward?.level) {
    return { color: "#ffffff", weight: 1, fillColor: "#d6e2f0", fillOpacity: 0.25 };
  }
  const color = mode === "risk" ? LEVEL_COLORS[ward.level] : ACCESS_COLORS[ward.access];
  const calm = mode === "risk" ? ward.level === "LOW" : ward.access === "GOOD";
  return {
    color: isSelected ? "#000000" : avoided ? "#d64545" : "#ffffff",
    weight: isSelected ? 2.5 : avoided ? 2 : 1,
    fillColor: color,
    fillOpacity: calm ? 0.4 : 0.78,
    dashArray: avoided || (mode === "access" && ward.access === "CUT_OFF") ? "6 4" : null,
  };
}

// Danger wards (risk view) and wards with no safe route (access view) pulse.
function isAlarm(ward, mode) {
  if (!ward?.level) return false;
  return mode === "risk" ? ward.level === "SEVERE" : ward.access === "CUT_OFF";
}

function hospitalIcon(h, isTarget) {
  return L.divIcon({
    className: "",
    html: `<div class="hosp ${h.offline ? "hosp--off" : ""} ${isTarget ? "hosp--target" : ""}"><span class="hosp__cross"></span></div>`,
    iconSize: [22, 22],
    iconAnchor: [11, 11],
  });
}

const PIN_ICON = L.divIcon({
  className: "",
  html: '<div class="me-pin"><span>You</span></div>',
  iconSize: [44, 52],
  iconAnchor: [22, 50],
});

const WARD_ORIGIN_ICON = L.divIcon({
  className: "",
  html: '<div class="ward-origin"></div>',
  iconSize: [16, 16],
  iconAnchor: [8, 8],
});

export default function MapView({
  wards, hospitals, mode, selected, onSelect, pinMode, onPin, origin, route,
}) {
  const el = useRef(null);
  const map = useRef(null);
  const cellLayer = useRef(null);
  const hospLayer = useRef(null);
  const routeLayer = useRef(null);
  const originLayer = useRef(null);
  const fitted = useRef("");
  const state = useRef({ wards: {}, mode, selected, pinMode, avoided: new Set() });
  const handlers = useRef({ onSelect, onPin });
  handlers.current = { onSelect, onPin };

  // Create the map once.
  useEffect(() => {
    // Quarter-step zoom so the 30 wards fill the frame instead of snapping a whole level out.
    const m = L.map(el.current, { zoomControl: false, attributionControl: true, minZoom: 10, zoomSnap: 0.25, zoomDelta: 0.5 });
    L.control.zoom({ position: "bottomleft" }).addTo(m);
    L.tileLayer(OSM, { maxZoom: 18, attribution: OSM_ATTR, className: "tiles-light" }).addTo(m);

    cellLayer.current = L.geoJSON(cells, {
      style: (f) => {
        const s = state.current;
        const id = f.properties.ward_id;
        return styleFor(s.wards[id], s.mode, s.selected === id, s.avoided.has(id));
      },
      onEachFeature: (f, layer) => {
        layer.on("click", (e) => {
          if (state.current.pinMode) {
            L.DomEvent.stopPropagation(e);
            handlers.current.onPin(e.latlng.lat, e.latlng.lng);
          } else {
            handlers.current.onSelect(f.properties.ward_id);
          }
        });
        layer.bindTooltip("", { sticky: true, className: "tip", direction: "top" });
        layer.on("tooltipopen", () => {
          const w = state.current.wards[f.properties.ward_id];
          layer.setTooltipContent(
            w?.level
              ? `<b>${f.properties.name}</b><br>${LEVEL_LABEL[w.level]} · ${fmtPct(w.flood_prob)} · ${ACCESS_LABEL[w.access]}`
              : `<b>${f.properties.name}</b><br>no prediction yet`
          );
        });
      },
    }).addTo(m);
    routeLayer.current = L.layerGroup().addTo(m);
    hospLayer.current = L.layerGroup().addTo(m);
    originLayer.current = L.layerGroup().addTo(m);
    m.on("click", (e) => {
      if (state.current.pinMode) handlers.current.onPin(e.latlng.lat, e.latlng.lng);
    });
    m.fitBounds(cellLayer.current.getBounds(), { padding: [12, 12] });
    map.current = m;

    const ro = new ResizeObserver(() => m.invalidateSize());
    ro.observe(el.current);
    return () => {
      ro.disconnect();
      m.remove();
    };
  }, []);

  // Restyle cells whenever data, layer mode, selection or the avoided set change.
  const avoidedKey = (route?.avoided_wards || []).join(",");
  useEffect(() => {
    state.current = {
      wards: Object.fromEntries(wards.map((w) => [w.ward_id, w])),
      mode,
      selected,
      pinMode,
      avoided: new Set(route?.avoided_wards || []),
    };
    cellLayer.current?.setStyle((f) => {
      const s = state.current;
      const id = f.properties.ward_id;
      return styleFor(s.wards[id], s.mode, s.selected === id, s.avoided.has(id));
    });
    // Leaflet's setStyle ignores className; toggle the alarm class on the paths directly.
    cellLayer.current?.eachLayer((layer) => {
      const ward = state.current.wards[layer.feature.properties.ward_id];
      layer.getElement()?.classList.toggle("cell--alarm", isAlarm(ward, mode));
    });
    el.current?.classList.toggle("map--pin", !!pinMode);
  }, [wards, mode, selected, pinMode, avoidedKey]); // eslint-disable-line react-hooks/exhaustive-deps

  // Hospital markers: grey + struck through when offline; the route's target is ringed.
  const target = route?.route?.hospital_id;
  useEffect(() => {
    const layer = hospLayer.current;
    if (!layer) return;
    layer.clearLayers();
    hospitals.forEach((h) => {
      L.marker([h.lat, h.lon], { icon: hospitalIcon(h, h.hospital_id === target), keyboard: false,
                                 zIndexOffset: h.hospital_id === target ? 500 : 0 })
        .bindTooltip(
          `<b>${h.name}</b><br>${h.type} · ${h.beds} beds<br>${h.offline ? "Closed: its ward is flooded" : "Open"}`,
          { className: "tip", direction: "top", offset: [0, -8] }
        )
        .on("click", () => !state.current.pinMode && handlers.current.onSelect(h.ward_id))
        .addTo(layer);
    });
  }, [hospitals, target]);

  // Where the route starts: a draggable "You" pin, or a dot at a ward's centre.
  useEffect(() => {
    const layer = originLayer.current;
    if (!layer) return;
    layer.clearLayers();
    if (!origin) return;
    if (origin.kind === "pin") {
      L.marker([origin.lat, origin.lon], { icon: PIN_ICON, draggable: true, zIndexOffset: 1000 })
        .on("dragend", (e) => {
          const p = e.target.getLatLng();
          handlers.current.onPin(p.lat, p.lng);
        })
        .bindTooltip("Drag to move", { direction: "top", offset: [0, -48], className: "tip" })
        .addTo(layer);
    } else {
      L.marker([origin.lat, origin.lon], { icon: WARD_ORIGIN_ICON, interactive: false }).addTo(layer);
    }
  }, [origin]);

  // The route: the usual (dry-day) way faint and dashed, today's way bold on top.
  useEffect(() => {
    const layer = routeLayer.current;
    if (!layer) return;
    layer.clearLayers();
    const best = route?.route;
    const normal = route?.normal;
    if (normal?.geometry?.length && (route.rerouted || !best || route.status !== "OK")) {
      L.polyline(normal.geometry, {
        color: NORMAL_COLOR, weight: 4, opacity: 0.55, dashArray: "2 8", lineCap: "round",
        interactive: false,
      }).addTo(layer);
    }
    if (best?.geometry?.length) {
      const road = best.source === "aws-location";
      L.polyline(best.geometry, { color: "#ffffff", weight: road ? 10 : 9, opacity: 0.95,
                                  lineCap: "round", lineJoin: "round", interactive: false }).addTo(layer);
      L.polyline(best.geometry, {
        color: ROUTE_COLOR, weight: road ? 6 : 5, opacity: 1, lineCap: "round", lineJoin: "round",
        dashArray: road ? null : "10 8", interactive: false,
      }).addTo(layer);
      L.polyline(best.geometry, { color: "#9fe3bf", weight: 2, opacity: 0.9, dashArray: "1 14",
                                  className: "route-flow", interactive: false }).addTo(layer);
    }
    // Frame a new route once (not on every refresh of the same one).
    const key = route ? `${route.origin.lat},${route.origin.lon},${best?.hospital_id}` : "";
    if (route && key !== fitted.current && map.current) {
      fitted.current = key;
      const pts = [...(best?.geometry || []), ...(normal?.geometry || []), [route.origin.lat, route.origin.lon]];
      if (pts.length > 1) map.current.fitBounds(L.latLngBounds(pts), { padding: [60, 60], maxZoom: 15 });
    }
    if (!route) fitted.current = "";
  }, [route]);

  return <div ref={el} className="map" />;
}
