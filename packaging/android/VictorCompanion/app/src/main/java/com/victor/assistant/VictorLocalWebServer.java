package com.victor.assistant;

import android.content.Context;
import android.content.res.AssetManager;

import java.io.BufferedReader;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.InetAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.nio.charset.StandardCharsets;

/**
 * Localhost HTTP asset server for VICTOR's Three.js WebGL 3D Orb & Cockpit HUD inside Android WebView.
 */
public class VictorLocalWebServer {
    public static final int PORT = 18765;
    private final Context ctx;
    private volatile boolean running;
    private ServerSocket serverSocket;

    public VictorLocalWebServer(Context ctx) {
        this.ctx = ctx.getApplicationContext();
    }

    public synchronized void start() {
        if (running) {
            return;
        }
        running = true;
        Thread t = new Thread(this::loop, "victor-web-hud");
        t.setDaemon(true);
        t.start();
    }

    public synchronized void stop() {
        running = false;
        try {
            if (serverSocket != null) {
                serverSocket.close();
            }
        } catch (Exception ignored) {
        }
    }

    private void loop() {
        try {
            serverSocket = new ServerSocket(PORT, 16, InetAddress.getByName("127.0.0.1"));
            while (running) {
                final Socket client = serverSocket.accept();
                new Thread(() -> handle(client)).start();
            }
        } catch (Exception ignored) {
        }
    }

    private void handle(Socket sock) {
        try (Socket s = sock) {
            BufferedReader reader = new BufferedReader(new InputStreamReader(s.getInputStream(), StandardCharsets.UTF_8));
            String reqLine = reader.readLine();
            if (reqLine == null) {
                return;
            }
            String[] parts = reqLine.split(" ");
            String target = parts.length >= 2 ? parts[1] : "/index.html";
            int qIdx = target.indexOf('?');
            if (qIdx >= 0) {
                target = target.substring(0, qIdx);
            }
            if (target.equals("/") || target.isEmpty()) {
                target = "/index.html";
            }
            String cleanRel = target.replaceAll("\\.\\.+", "").replaceFirst("^/+", "");
            byte[] data = readAsset("web/" + cleanRel);
            OutputStream os = s.getOutputStream();
            if (data == null) {
                byte[] nf = "Not Found".getBytes(StandardCharsets.UTF_8);
                os.write(("HTTP/1.1 404 Not Found\r\nContent-Length: " + nf.length + "\r\nConnection: close\r\n\r\n").getBytes(StandardCharsets.US_ASCII));
                os.write(nf);
                return;
            }
            String mime = mimeFor(cleanRel);
            String hdr = "HTTP/1.1 200 OK\r\nContent-Type: " + mime + "\r\nContent-Length: " + data.length + "\r\nCache-Control: no-cache\r\nConnection: close\r\n\r\n";
            os.write(hdr.getBytes(StandardCharsets.US_ASCII));
            os.write(data);
        } catch (Exception ignored) {
        }
    }

    private byte[] readAsset(String assetPath) {
        AssetManager am = ctx.getAssets();
        try (InputStream is = am.open(assetPath); ByteArrayOutputStream bos = new ByteArrayOutputStream()) {
            byte[] buf = new byte[8192];
            int n;
            while ((n = is.read(buf)) != -1) {
                bos.write(buf, 0, n);
            }
            return bos.toByteArray();
        } catch (Exception e) {
            return null;
        }
    }

    private static String mimeFor(String path) {
        if (path.endsWith(".html")) return "text/html; charset=utf-8";
        if (path.endsWith(".js") || path.endsWith(".mjs")) return "application/javascript; charset=utf-8";
        if (path.endsWith(".css")) return "text/css; charset=utf-8";
        if (path.endsWith(".png")) return "image/png";
        if (path.endsWith(".svg")) return "image/svg+xml";
        if (path.endsWith(".json")) return "application/json; charset=utf-8";
        if (path.endsWith(".txt")) return "text/plain; charset=utf-8";
        return "application/octet-stream";
    }
}
