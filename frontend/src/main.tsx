import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import Authentication from "./Authentication";
import "@fontsource-variable/geist";
import "@fontsource-variable/inter";
import "@fontsource-variable/geist-mono";
import "./styles.css";
import "./visuals.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode><Authentication /></StrictMode>,
);

