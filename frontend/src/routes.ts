import { useEffect, useState } from "react";

export type Route =
  | { view: "list" }
  | { view: "run"; id: string; step: number | null }
  | { view: "compare"; a: string; b: string };

export function parseHash(hash: string): Route {
  const h = hash.replace(/^#/, "");
  const [path, query = ""] = h.split("?");
  const parts = path.split("/").filter(Boolean);
  if (parts[0] === "runs" && parts[1]) {
    const step = new URLSearchParams(query).get("step");
    return {
      view: "run",
      id: decodeURIComponent(parts[1]),
      step: step !== null && step !== "" && !Number.isNaN(Number(step)) ? Number(step) : null,
    };
  }
  if (parts[0] === "compare" && parts[1] && parts[2]) {
    return { view: "compare", a: decodeURIComponent(parts[1]), b: decodeURIComponent(parts[2]) };
  }
  return { view: "list" };
}

export function hrefFor(route: Route): string {
  switch (route.view) {
    case "list":
      return "#/";
    case "run":
      return `#/runs/${encodeURIComponent(route.id)}${route.step !== null ? `?step=${route.step}` : ""}`;
    case "compare":
      return `#/compare/${encodeURIComponent(route.a)}/${encodeURIComponent(route.b)}`;
  }
}

export function navigate(route: Route): void {
  window.location.hash = hrefFor(route);
}

export function useRoute(): Route {
  const [route, setRoute] = useState<Route>(() => parseHash(window.location.hash));
  useEffect(() => {
    const onChange = () => setRoute(parseHash(window.location.hash));
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);
  return route;
}
