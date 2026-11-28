import { build } from "esbuild";
import { cp, mkdir, readFile, rm } from "node:fs/promises";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL(".", import.meta.url));
const dist = join(root, "dist");

await rm(dist, { recursive: true, force: true });
await mkdir(dist, { recursive: true });

await build({
  entryPoints: [join(root, "orb.ts")],
  bundle: true,
  format: "esm",
  platform: "browser",
  target: ["es2020"],
  outfile: join(root, "orb.js"),
  sourcemap: false,
  logLevel: "warning",
});

await cp(join(root, "orb.js"), join(dist, "orb.js"));

for (const file of ["index.html", "cockpit.css", "app.js", "gestures.js", "LICENSE.ultron-orb.txt"]) {
  await cp(join(root, file), join(dist, file));
}

const html = await readFile(join(dist, "index.html"), "utf8");
if (!html.includes("./app.js") || !html.includes("qrc:///qtwebchannel/qwebchannel.js")) {
  throw new Error("Web entry point is missing required interface modules.");
}

console.log(`VICTOR web interface packaged in ${dist}`);
