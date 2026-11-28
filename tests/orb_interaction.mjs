// Deterministic browser interaction checks. Run after the normal web package:
//   npm run build-web && node tests/orb_interaction.mjs
import { chromium } from "playwright";
import { createServer } from "node:http";
import { readFile } from "node:fs/promises";
import { resolve, extname } from "node:path";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("../interface/web/dist/", import.meta.url));
const server = createServer(async (request, response) => {
  try {
    const name = request.url === "/" ? "index.html" : request.url.slice(1);
    const path = resolve(root, name);
    if (!path.startsWith(root)) throw new Error("outside assets");
    let data = await readFile(path);
    if (name === "index.html") data = Buffer.from(data.toString().replace("<script src=\"qrc:///qtwebchannel/qwebchannel.js\"></script>", ""));
    response.setHeader("Content-Type", { ".html": "text/html", ".js": "text/javascript" }[extname(path)] || "application/octet-stream");
    response.end(data);
  } catch {
    response.writeHead(404).end();
  }
});

await new Promise((resolveServer) => server.listen(0, "127.0.0.1", resolveServer));
let browser;
try {
  browser = await chromium.launch({
    executablePath: process.env.VICTOR_TEST_BROWSER || "C:/Program Files/Google/Chrome/Application/chrome.exe",
    headless: true,
    args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"],
  });
  const page = await browser.newPage({ viewport: { width: 900, height: 650 } });
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.addInitScript(() => {
    let seed = 42;
    Math.random = () => ((seed = Math.imul(seed, 1664525) + 1013904223 >>> 0) / 4294967296);
  });
  await page.goto(`http://127.0.0.1:${server.address().port}/`);
  await page.waitForFunction(() => !!window.victorOrb);

  const compactHome = await page.evaluate(() => window.victorOrb.getCameraDistance());
  await page.evaluate(() => window.setVictorState({ window_mode: "maximized", provider: "preview", link: "LOCAL", status: "idle" }));
  const expandedHome = await page.evaluate(() => window.victorOrb.getCameraDistance());
  if (!(expandedHome > compactHome && expandedHome > 5.8)) throw new Error("presentation camera homes are not separated");
  if (await page.locator(".hud-hint").count() !== 1 || await page.locator(".screen-overlay").count() !== 3) throw new Error("reference HUD layers are missing");
  if (await page.locator("#expanded-controls").evaluate((element) => getComputedStyle(element).display) === "none") throw new Error("expanded control rail is hidden");
  for (const status of ["listening", "thinking", "speaking", "offline", "live", "listening", "speaking"]) {
    await page.evaluate((nextStatus) => window.setVictorState({ status: nextStatus, subtitle: `visible ${nextStatus}` }), status);
  }
  if (await page.locator("#cockpit-shell").count() !== 1 || await page.locator("#telemetry-panel").count() !== 1 || await page.locator("#expanded-controls").count() !== 1) throw new Error("cockpit panels are missing");
  if (await page.locator("#command-dock").count() !== 1 || await page.locator("#command-input").getAttribute("aria-label") !== "Type a command") throw new Error("command dock is missing");
  if (await page.locator("#status-badge").textContent() !== "SPEAKING") throw new Error("status badge did not follow visible state");
  if (await page.locator("#activity-timeline li").count() > 6) throw new Error("activity timeline exceeded bound");
  await page.evaluate(() => window.setVictorState({ recognition_state: "listening", input_level: 0.5, status: "listening" }));
  if (!(await page.locator("#voice-state").textContent()).includes("LISTENING")) throw new Error("voice recognition HUD did not update");
  if (await page.locator("#voice-meter > span").evaluate((element) => element.style.width) !== "50%") throw new Error("voice meter did not update");

  await page.locator("#zoom-out").click();
  const zoomedOut = await page.evaluate(() => window.victorOrb.getCameraDistance());
  await page.locator("#zoom-in").click();
  const zoomedIn = await page.evaluate(() => window.victorOrb.getCameraDistance());
  if (!(zoomedOut > expandedHome && zoomedIn < zoomedOut)) throw new Error("button zoom did not move camera");
  await page.locator("#zoom-reset").click();
  const resetDistance = await page.evaluate(() => window.victorOrb.getCameraDistance());
  if (Math.abs(resetDistance - expandedHome) > 0.02) throw new Error("reset did not restore expanded home");
  await page.locator("#orb-container").dispatchEvent("wheel", { deltaY: 200 });
  const maxDistance = await page.evaluate(() => window.victorOrb.getCameraDistance());
  await page.locator("#zoom-reset").click();
  await page.locator("#orb-container").dispatchEvent("wheel", { deltaY: -200 });
  const minDistance = await page.evaluate(() => window.victorOrb.getCameraDistance());
  if (!(maxDistance > resetDistance && minDistance < resetDistance && maxDistance <= 18.01 && minDistance >= 7.09)) throw new Error("wheel zoom did not move within clamps");

  await page.locator("#command-input").focus();
  await page.keyboard.press("m");
  await page.keyboard.press("g");
  if (await page.locator("body").getAttribute("class") !== "expanded") throw new Error("typing shortcut changed presentation");
  await page.locator("#expand-toggle").click();
  if (await page.locator("body").getAttribute("class") !== "compact") throw new Error("local collapse failed");
  if (await page.locator("#cockpit-shell").evaluate((element) => getComputedStyle(element).display) !== "none") throw new Error("compact mode exposes cockpit panels");
  if (await page.locator("#command-dock").evaluate((element) => getComputedStyle(element).display) !== "none") throw new Error("compact mode exposes command dock");
  await page.locator("#orb-container").dispatchEvent("wheel", { deltaY: 200 });
  const compactZoomedOut = await page.evaluate(() => window.victorOrb.getCameraDistance());
  if (compactZoomedOut <= 4.9 || compactZoomedOut > 18.01) throw new Error("compact wheel zoom did not move within clamps");
  await page.locator("#local-toggle").click();
  if (await page.locator("body").getAttribute("class") !== "expanded") throw new Error("local expand failed");

  const gestureResult = await page.evaluate(async () => {
    const { VictorGestureController } = await import("./gestures.js");
    const rotations = [];
    const zooms = [];
    const controller = new VictorGestureController({ onRotate: (...delta) => rotations.push(delta), onZoom: (factor) => zooms.push(factor) });
    controller.isActive = true;
    const hand = (x4, x8) => Array.from({ length: 21 }, (_, i) => ({ x: i === 4 ? x4 : i === 8 ? x8 : i === 0 ? .2 : i === 9 ? .8 : .5, y: i === 4 || i === 8 ? .5 : .5 }));
    controller.processHands([hand(.49, .51)], [{ label: "Right" }]);
    controller.processHands([hand(.40, .48)], [{ label: "Right" }]);
    controller.processHands([hand(.20, .22), hand(.78, .80)], [{ label: "Left" }, { label: "Right" }]);
    controller.processHands([hand(.10, .12), hand(.88, .90)], [{ label: "Left" }, { label: "Right" }]);
    const labels = controller.stableLabels([[{ label: "Left" }], { label: "Right" }], 2);
    controller.cleanup();
    return { rotations, zooms, labels, active: controller.isActive, starting: controller.isStarting };
  });
  if (!gestureResult.rotations.length || gestureResult.rotations.some(([x, y]) => Math.abs(x) > .6 || Math.abs(y) > .6)) throw new Error("gesture spin was not bounded");
  if (!gestureResult.zooms.length || gestureResult.zooms.some((factor) => factor < .9 || factor > 1.1)) throw new Error("gesture zoom was not bounded");
  if (gestureResult.labels.join(",") !== "left,right" || gestureResult.active || gestureResult.starting) throw new Error("hand labels or cleanup failed");
  if (errors.length) throw new Error(errors.join("\n"));
  console.log(JSON.stringify({ compactHome, expandedHome, resetDistance, minDistance, maxDistance, gestureResult }));
} finally {
  if (browser) await browser.close();
  await new Promise((resolveServer) => server.close(resolveServer));
}
