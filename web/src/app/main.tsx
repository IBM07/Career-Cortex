import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { apiSource } from "../data/api";
import { App } from "./App";
import "../shared/base.css";
import "./app.css";

const source = __SAMPLE__ ? (await import("../data/sample")).sampleSource : apiSource;

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App source={source} />
  </StrictMode>,
);
