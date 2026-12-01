// Browser-only entry point for MapLibre. Import maplibre from here, not from "maplibre-gl" directly,
// so the worker URL is always set (see scripts/copy-maplibre-worker.mjs).
import { setWorkerUrl } from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";

setWorkerUrl("/maplibre-gl-worker.mjs");

export { Map, Marker, NavigationControl } from "maplibre-gl";

/** OpenStreetMap raster style. Attribution must stay visible (RULES.md §4). */
export const OSM_STYLE = {
  version: 8 as const,
  sources: {
    osm: {
      type: "raster" as const,
      tiles: ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"],
      tileSize: 256,
      maxzoom: 19,
      attribution: "© OpenStreetMap contributors",
    },
  },
  layers: [{ id: "osm", type: "raster" as const, source: "osm" }],
};
