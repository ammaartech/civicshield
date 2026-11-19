import React from "react";
import { createRoot } from "react-dom/client";
import "@fontsource/geist-sans/latin-400.css";
import "@fontsource/geist-sans/latin-500.css";
import "@fontsource/geist-mono/latin-400.css";
import "leaflet/dist/leaflet.css";
import "./styles.css";
import App from "./App.jsx";
import { installPillFill } from "./pills.js";

installPillFill();

createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>
);
