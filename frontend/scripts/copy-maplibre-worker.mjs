// maplibre-gl v6 (ESM) runs its tiles in a separate module worker file, which it looks for next to the
// bundled chunk. Next.js does not serve it there, so we copy it to /public and point setWorkerUrl at it
// (see lib/maplibre.ts). Runs on postinstall/predev/prebuild so it always matches the installed version.
import { copyFileSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const require = createRequire(import.meta.url);
const pkgDir = dirname(require.resolve("maplibre-gl/package.json"));
const src = join(pkgDir, "dist", "maplibre-gl-worker.mjs");
const dest = join(dirname(fileURLToPath(import.meta.url)), "..", "public", "maplibre-gl-worker.mjs");
copyFileSync(src, dest);
console.log(`maplibre worker copied → public/maplibre-gl-worker.mjs (v${require("maplibre-gl/package.json").version})`);
