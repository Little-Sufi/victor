import { existsSync } from "node:fs";
import { cp, mkdir, readFile, rm } from "node:fs/promises";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL(".", import.meta.url));
const dist = join(root, "dist");

await rm(dist, { recursive: true, force: true });
await mkdir(dist, { recursive: true });

if (existsSync(join(root, "orb.ts"))) {
  try {
    const { build } = await import("esbuild");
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
  } catch (err) {
    console.warn(`Skipping orb.ts bundle (esbuild unavailable): ${err.message}`);
  }
}

const files = [
  "index.html",
  "victor_shell.css",
  "aurora_orb.js",
  "app.js",
  "cockpit.css",
  "gestures.js",
  "orb.js",
  "LICENSE.ultron-orb.txt",
];

for (const file of files) {
  const src = join(root, file);
  if (existsSync(src)) {
    await cp(src, join(dist, file));
  }
}

const html = await readFile(join(dist, "index.html"), "utf8");
for (const required of ["./app.js", "./victor_shell.css", "qrc:///qtwebchannel/qwebchannel.js"]) {
  if (!html.includes(required)) {
    throw new Error(`Web entry point is missing required reference: ${required}`);
  }
}

console.log(`VICTOR web interface packaged in ${dist}`);
