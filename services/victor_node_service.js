/**
 * VICTOR Node.js Powerhouse Service
 * Bridges high-performance Node capabilities to VICTOR:
 * - Real-time WebSocket IPC (port 8765) connecting Web UI, Gestures, and Python Core
 * - In-depth hardware, GPU, thermal, and network telemetry via 'systeminformation'
 * - Unrestricted web search (DuckDuckGo, Bing, Wikipedia) and any-URL extraction via 'playwright'
 * - Native desktop toast notifications via 'node-notifier'
 * - Multi-monitor display capture via 'screenshot-desktop'
 */
const { WebSocketServer } = require('ws');
const si = require('systeminformation');
const notifier = require('node-notifier');
const path = require('path');
const fs = require('fs');

const WS_PORT = process.env.VICTOR_WS_PORT || 8765;
const WS_HOST = process.env.VICTOR_WS_HOST || '127.0.0.1';
const WS_TOKEN = (process.env.VICTOR_WS_TOKEN || '').trim();
let wss = null;
const clients = new Set();

function isAllowedOrigin(origin) {
  if (!origin) return true; // local non-browser clients (Python IPC)
  try {
    const parsed = new URL(origin);
    return ['127.0.0.1', 'localhost', '::1'].includes(parsed.hostname);
  } catch {
    return false;
  }
}

function startWebSocketServer() {
  try {
    wss = new WebSocketServer({
      host: WS_HOST,
      port: WS_PORT,
      verifyClient: (info, done) => {
        if (!isAllowedOrigin(info.origin)) {
          done(false, 403, 'Forbidden origin');
          return;
        }
        if (WS_TOKEN) {
          const authHeader = info.req.headers['authorization'] || '';
          const url = new URL(info.req.url || '/', `http://${WS_HOST}:${WS_PORT}`);
          const qToken = url.searchParams.get('token') || '';
          if (authHeader !== `Bearer ${WS_TOKEN}` && qToken !== WS_TOKEN) {
            done(false, 401, 'Unauthorized');
            return;
          }
        }
        done(true);
      }
    });
    console.log(`[VICTOR Node] WebSocket IPC Server listening on ws://${WS_HOST}:${WS_PORT}`);

    wss.on('connection', (ws) => {
      clients.add(ws);
      console.log(`[VICTOR Node] Client connected. Total active connections: ${clients.size}`);

      ws.on('message', async (raw) => {
        try {
          const msg = JSON.parse(raw.toString());
          await handleMessage(ws, msg);
        } catch (err) {
          console.error('[VICTOR Node] Message parse error:', err.message);
        }
      });

      ws.on('close', () => {
        clients.delete(ws);
        console.log(`[VICTOR Node] Client disconnected. Active connections: ${clients.size}`);
      });

      ws.on('error', (err) => {
        console.error('[VICTOR Node] Client socket error:', err.message);
        clients.delete(ws);
      });
    });

    wss.on('error', (err) => {
      if (err.code === 'EADDRINUSE') {
        console.log(`[VICTOR Node] Port ${WS_PORT} already in use. Assuming service instance already running.`);
      } else {
        console.error('[VICTOR Node] Server error:', err);
      }
    });
  } catch (err) {
    console.error('[VICTOR Node] Failed to bind WebSocket server:', err.message);
  }
}

async function handleMessage(senderWs, msg) {
  const type = msg.type;

  switch (type) {
    case 'ping':
      senderWs.send(JSON.stringify({ type: 'pong', timestamp: Date.now() }));
      break;

    case 'gesture':
      // Broadcast gesture events from Web camera to all listeners (including Python core)
      console.log(`[VICTOR Gesture] Detected: ${msg.gesture} (Confidence: ${msg.confidence || 1.0})`);
      broadcast(msg, senderWs);
      break;

    case 'status_update':
    case 'subtitle_update':
      // Relay status and speech subtitles between components
      broadcast(msg, senderWs);
      break;

    case 'get_telemetry':
      const telemetry = await getSystemTelemetry();
      senderWs.send(JSON.stringify({ type: 'telemetry_result', data: telemetry }));
      break;

    case 'notify':
      showNotification(msg.title || 'VICTOR System', msg.message || 'Directive executed.');
      senderWs.send(JSON.stringify({ type: 'notify_sent', success: true }));
      break;

    case 'browser_extract':
      const content = await extractWebContent(msg.url);
      senderWs.send(JSON.stringify({ type: 'browser_extract_result', url: msg.url, data: content }));
      break;

    default:
      // Relay any other broadcast messages
      broadcast(msg, senderWs);
      break;
  }
}

function broadcast(data, excludeWs = null) {
  const payload = typeof data === 'string' ? data : JSON.stringify(data);
  for (const client of clients) {
    if (client !== excludeWs && client.readyState === 1) { // OPEN
      client.send(payload);
    }
  }
}

function showNotification(title, message) {
  try {
    notifier.notify({
      title: title,
      message: message,
      sound: true,
      wait: false
    });
  } catch (e) {
    console.error('[VICTOR Node] Notification error:', e.message);
  }
}

async function getSystemTelemetry() {
  try {
    const [cpu, mem, graphics, currentLoad, temp, battery] = await Promise.all([
      si.cpu(),
      si.mem(),
      si.graphics(),
      si.currentLoad(),
      si.cpuTemperature().catch(() => ({ main: -1 })),
      si.battery().catch(() => ({ hasBattery: false }))
    ]);

    return {
      cpu: {
        manufacturer: cpu.manufacturer,
        brand: cpu.brand,
        cores: cpu.cores,
        speed: cpu.speed,
        currentLoad: Math.round(currentLoad.currentLoad),
        temperature: temp.main > 0 ? `${temp.main}°C` : 'N/A'
      },
      memory: {
        totalGb: (mem.total / 1024 ** 3).toFixed(1),
        usedGb: (mem.used / 1024 ** 3).toFixed(1),
        freeGb: (mem.free / 1024 ** 3).toFixed(1),
        usedPercent: Math.round((mem.used / mem.total) * 100)
      },
      gpu: graphics.controllers.map((g) => ({
        model: g.model,
        vram: g.vram ? `${g.vram} MB` : 'Dynamic'
      })),
      battery: battery.hasBattery
        ? {
            percent: battery.percent,
            isCharging: battery.isCharging
          }
        : null
    };
  } catch (err) {
    return { error: err.message };
  }
}

async function extractWebContent(url) {
  let browser = null;
  try {
    const parsed = new URL(url);
    if (!['http:', 'https:'].includes(parsed.protocol)) {
      return { error: 'Only http/https URLs are allowed.' };
    }
    const { chromium } = require('playwright');
    try {
      browser = await chromium.launch({ headless: true });
    } catch {
      browser = await chromium.launch({ channel: 'msedge', headless: true });
    }
    const page = await browser.newPage();
    await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 15000 });
    const title = await page.title();
    const bodyText = await page.innerText('body');
    await browser.close();

    return {
      title,
      summary: bodyText.slice(0, 2000).replace(/\s+/g, ' ').trim()
    };
  } catch (err) {
    if (browser) { try { await browser.close(); } catch {} }
    return { error: `Playwright extraction failed: ${err.message}` };
  }
}

const BROWSER_UA =
  'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36';
const MAX_HTTP_BYTES = 2 * 1024 * 1024;
const MAX_REDIRECTS = 5;

function httpGet(url, timeout = 10000, redirectsLeft = MAX_REDIRECTS) {
  return new Promise((resolve, reject) => {
    try {
      const parsed = new URL(url);
      if (!['http:', 'https:'].includes(parsed.protocol)) {
        reject(new Error(`Unsupported URL protocol: ${parsed.protocol}`));
        return;
      }
      const https = require('https');
      const http = require('http');
      const client = parsed.protocol === 'https:' ? https : http;
      const req = client.get(
        url,
        { headers: { 'User-Agent': BROWSER_UA, Accept: 'text/html,application/xhtml+xml,*/*' }, timeout },
        (res) => {
          if (res.statusCode >= 300 && res.statusCode < 400 && res.headers.location) {
            res.resume();
            if (redirectsLeft <= 0) {
              reject(new Error('Too many redirects'));
              return;
            }
            resolve(httpGet(new URL(res.headers.location, url).toString(), timeout, redirectsLeft - 1));
            return;
          }
          if (res.statusCode < 200 || res.statusCode >= 400) {
            res.resume();
            reject(new Error(`HTTP ${res.statusCode}`));
            return;
          }
          let raw = '';
          let bytes = 0;
          res.setEncoding('utf8');
          res.on('data', (chunk) => {
            bytes += Buffer.byteLength(chunk, 'utf8');
            if (bytes > MAX_HTTP_BYTES) {
              req.destroy(new Error('Response exceeded 2MB limit'));
              return;
            }
            raw += chunk;
          });
          res.on('end', () => resolve(raw));
        }
      );
      req.on('timeout', () => req.destroy(new Error('request timed out')));
      req.on('error', reject);
    } catch (err) {
      reject(err);
    }
  });
}

function stripTags(value) {
  return decodeEntities(String(value || '').replace(/<[^>]+>/g, ' ')).replace(/\s+/g, ' ').trim();
}

function decodeEntities(value) {
  return String(value || '')
    .replace(/&nbsp;/g, ' ')
    .replace(/&amp;/g, '&')
    .replace(/&quot;/g, '"')
    .replace(/&#0?39;/g, "'")
    .replace(/&#x27;/gi, "'")
    .replace(/&lt;/g, '<')
    .replace(/&gt;/g, '>')
    .replace(/&mdash;/g, '\u2014')
    .replace(/&ndash;/g, '\u2013')
    .replace(/&hellip;/g, '\u2026');
}

function unwrapDuckDuckGo(href) {
  if (!href) return '';
  let link = href.startsWith('//') ? `https:${href}` : href;
  try {
    const parsed = new URL(link, 'https://duckduckgo.com');
    if (parsed.hostname.endsWith('duckduckgo.com') && parsed.pathname.startsWith('/l/')) {
      const target = parsed.searchParams.get('uddg');
      if (target) link = decodeURIComponent(target);
    }
  } catch (_) {
    /* keep the raw link */
  }
  return link;
}

function parseDuckDuckGo(markup, limit) {
  const results = [];
  const pattern = /<a[^>]+class="[^"]*result__a[^"]*"[^>]+href="([^"]+)"[^>]*>([\s\S]*?)<\/a>/gi;
  let match;
  while ((match = pattern.exec(markup)) !== null && results.length < limit) {
    const url = unwrapDuckDuckGo(match[1]);
    if (!url) continue;
    results.push({ title: stripTags(match[2]), url, snippet: '', engine: 'duckduckgo' });
  }
  return results;
}

function parseBing(markup, limit) {
  const results = [];
  const pattern = /<h2[^>]*>\s*<a[^>]+href="(https?:\/\/[^"]+)"[^>]*>([\s\S]*?)<\/a>/gi;
  let match;
  while ((match = pattern.exec(markup)) !== null && results.length < limit) {
    if (/bing\.com/i.test(match[1])) continue;
    results.push({ title: stripTags(match[2]), url: match[1], snippet: '', engine: 'bing' });
  }
  return results;
}

async function parseWikipedia(query, limit) {
  const encoded = encodeURIComponent(query.trim());
  const raw = await httpGet(
    `https://en.wikipedia.org/w/api.php?action=query&list=search&srsearch=${encoded}&srlimit=${limit}&utf8=&format=json`
  );
  const data = JSON.parse(raw);
  return (data?.query?.search || []).slice(0, limit).map((item) => ({
    title: item.title,
    url: `https://en.wikipedia.org/wiki/${encodeURIComponent(String(item.title).replace(/ /g, '_'))}`,
    snippet: stripTags(item.snippet),
    engine: 'wikipedia'
  }));
}

/**
 * Search the open web across independent engines. No domain, topic, or content
 * filter is applied; any query and any site is fair game.
 */
async function searchWeb(query, limit = 8) {
  const cleaned = String(query || '').trim();
  if (!cleaned) return [];
  const bounded = Math.max(1, Math.min(Number(limit) || 8, 25));
  const engines = [
    {
      name: 'duckduckgo',
      run: async () => {
        const markup = await httpGet(`https://html.duckduckgo.com/html/?q=${encodeURIComponent(cleaned)}`);
        return parseDuckDuckGo(markup, bounded);
      }
    },
    {
      name: 'bing',
      run: async () => {
        const markup = await httpGet(`https://www.bing.com/search?q=${encodeURIComponent(cleaned)}`);
        return parseBing(markup, bounded);
      }
    },
    { name: 'wikipedia', run: () => parseWikipedia(cleaned, bounded) }
  ];
  for (const engine of engines) {
    try {
      const results = await engine.run();
      if (results && results.length) return results;
    } catch (err) {
      console.error(`[VICTOR Node] ${engine.name} search failed: ${err.message}`);
    }
  }
  return [];
}

/** Read any URL (page, article, video page) and return its title and text. */
async function fetchUrl(url, maxChars = 12000) {
  const target = String(url || '').trim();
  if (!target) return { ok: false, error: 'A URL is required.' };
  const withScheme = /^[a-z][a-z0-9+.\-]*:/i.test(target) ? target : `https://${target}`;
  try {
    const extracted = await extractWebContent(withScheme);
    if (extracted && !extracted.error) {
      return { url: withScheme, ok: true, ...extracted, text: extracted.summary };
    }
    const markup = await httpGet(withScheme);
    const title = stripTags((markup.match(/<title[^>]*>([\s\S]*?)<\/title>/i) || [])[1] || '');
    return {
      url: withScheme,
      ok: true,
      engine: 'http',
      title,
      truncated: markup.length > maxChars,
      text: stripTags(markup).slice(0, maxChars)
    };
  } catch (err) {
    return { url: withScheme, ok: false, error: err.message };
  }
}

/** Backwards-compatible summary helper used by the Python core. */
async function searchAndSummarize(query, limit = 6) {
  const results = await searchWeb(query, limit);
  if (!results.length) return [`Search query completed: ${query}.`];
  return results.map((item) => `${item.title}: ${item.snippet || item.url}`);
}

// CLI handler for direct execution
if (require.main === module) {
  const args = process.argv.slice(2);
  if (args.includes('--telemetry')) {
    getSystemTelemetry().then((res) => {
      console.log(JSON.stringify(res, null, 2));
      process.exit(0);
    });
  } else if (args.includes('--search')) {
    const q = args.slice(args.indexOf('--search') + 1).join(' ');
    searchWeb(q).then((res) => {
      console.log(JSON.stringify(res, null, 2));
      process.exit(0);
    });
  } else if (args.includes('--fetch')) {
    const target = args[args.indexOf('--fetch') + 1] || '';
    fetchUrl(target).then((res) => {
      console.log(JSON.stringify(res, null, 2));
      process.exit(0);
    });
  } else if (args.includes('--notify')) {
    const title = args[args.indexOf('--notify') + 1] || 'VICTOR';
    const msg = args[args.indexOf('--notify') + 2] || 'Directive acknowledged.';
    showNotification(title, msg);
    console.log('Notification dispatched.');
    process.exit(0);
  } else {
    startWebSocketServer();
  }
}

module.exports = {
  startWebSocketServer,
  getSystemTelemetry,
  extractWebContent,
  fetchUrl,
  searchWeb,
  searchAndSummarize,
  showNotification,
  broadcast
};
