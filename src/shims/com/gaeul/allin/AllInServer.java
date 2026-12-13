package com.gaeul.allin;

import android.content.Context;
import android.content.res.AssetManager;

import com.gaeul.allin.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.security.SecureRandom;

/**
 * Headless entry point: runs the All In gateway (same NanoHTTPD engine, same panel, same
 * provider adapters) inside a plain JVM so it can live in a Docker container.
 *
 * Environment:
 *   ALLIN_DATA_DIR      persistent state (config.json, accounts, usage ledger)  default /data
 *   ALLIN_ASSETS_DIR    dashboard.html / default_config.json / quirks          default /app/assets
 *   ALLIN_AUTH_KEY      gateway password used when config.json is first created (random otherwise)
 */
public final class AllInServer {

    private AllInServer() {}

    public static void main(String[] args) throws Exception {
        File dataDir = new File(env("ALLIN_DATA_DIR", "/data"));
        File assetDir = new File(env("ALLIN_ASSETS_DIR", "/app/assets"));
        if (!dataDir.isDirectory() && !dataDir.mkdirs()) throw new IllegalStateException("cannot create " + dataDir);
        if (!assetDir.isDirectory()) throw new IllegalStateException("assets dir missing: " + assetDir);

        seedConfigIfMissing(dataDir, assetDir);
        markSetupDone(new File(dataDir, "config.json"));

        Context context = new Context(dataDir, new AssetManager(assetDir));
        GatewayServer.ListenPlan plan = GatewayServer.planListen(
                new File(dataDir, "config.json"), GatewayService.GATEWAY_PORT);
        GatewayServer server = new GatewayServer(context, plan);
        GatewayService.attach(server);
        server.start();
        if (!server.isAlive()) throw new IllegalStateException("listener did not start");

        String authKey = readAuthKey(new File(dataDir, "config.json"));
        String management = readTrimmed(new File(dataDir, "gateway-management-credential"));

        System.out.println("=================================================");
        System.out.println(" All In 网关已启动（headless / Docker）");
        System.out.println(" 监听: " + plan.host + ":" + plan.port);
        System.out.println(" 数据: " + dataDir.getAbsolutePath());
        System.out.println(" 面板: http://<host>:" + plan.port + "/");
        System.out.println(" 网关口令 (Bearer): " + authKey);
        System.out.println(" 管理凭据 (X-All-In-Management): " + management);
        System.out.println("=================================================");

        Runtime.getRuntime().addShutdownHook(new Thread(() -> {
            try { server.stop(); } catch (Throwable ignored) {}
        }, "allin-shutdown"));

        // Keep the JVM alive; if the listener dies, exit non-zero so the container runtime restarts us.
        while (true) {
            Thread.sleep(5000L);
            if (!server.isAlive()) {
                System.err.println("listener stopped unexpectedly");
                System.exit(2);
            }
        }
    }

    private static void seedConfigIfMissing(File dataDir, File assetDir) throws Exception {
        File config = new File(dataDir, "config.json");
        if (config.isFile()) return;
        File template = new File(assetDir, "default_config.json");
        if (!template.isFile()) return;
        JSONObject root = new JSONObject(new String(readAll(template), "UTF-8"));
        JSONObject server = root.optJSONObject("server");
        if (server == null) { server = new JSONObject(); root.put("server", server); }
        String key = System.getenv("ALLIN_AUTH_KEY");
        if (key == null || key.trim().isEmpty()) key = randomHex(16);
        server.put("authKey", key.trim());
        server.put("host", "0.0.0.0");
        server.put("port", GatewayService.GATEWAY_PORT);
        File temp = new File(config.getPath() + ".seed");
        try (FileOutputStream out = new FileOutputStream(temp)) {
            out.write(root.toString(2).getBytes("UTF-8"));
            out.getFD().sync();
        }
        if (!temp.renameTo(config)) throw new IllegalStateException("cannot write config.json");
    }

    /**
     * 上游用「手机本机向导」把 setup.done 写成 true；容器没有手机，必须在启动时补上，
     * 否则除 127.0.0.1 直连外的所有请求都会被 403「请先在手机本机完成首次设置」挡掉。
     */
    private static void markSetupDone(File config) throws Exception {
        if (!config.isFile()) return;
        JSONObject root = new JSONObject(new String(readAll(config), "UTF-8"));
        JSONObject setup = root.optJSONObject("setup");
        if (setup == null) { setup = new JSONObject(); root.put("setup", setup); }
        if (setup.optBoolean("done", false)) return;
        setup.put("done", true);
        setup.put("doneAt", System.currentTimeMillis());
        File temp = new File(config.getPath() + ".setup");
        try (FileOutputStream out = new FileOutputStream(temp)) {
            out.write(root.toString(2).getBytes("UTF-8"));
            out.getFD().sync();
        }
        if (!temp.renameTo(config)) throw new IllegalStateException("cannot mark setup done");
        System.out.println("已标记首次设置完成（headless 模式）");
    }

    private static String readAuthKey(File config) {
        try {
            JSONObject root = new JSONObject(new String(readAll(config), "UTF-8"));
            JSONObject server = root.optJSONObject("server");
            return server == null ? "" : server.optString("authKey", "");
        } catch (Throwable failure) {
            return "";
        }
    }

    private static String readTrimmed(File file) {
        try { return new String(readAll(file), "UTF-8").trim(); } catch (Throwable failure) { return ""; }
    }

    private static byte[] readAll(File file) throws Exception {
        try (FileInputStream in = new FileInputStream(file)) {
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] buffer = new byte[8192];
            int n;
            while ((n = in.read(buffer)) != -1) out.write(buffer, 0, n);
            return out.toByteArray();
        }
    }

    private static String randomHex(int bytes) {
        byte[] raw = new byte[bytes];
        new SecureRandom().nextBytes(raw);
        char[] hex = new char[bytes * 2];
        final char[] alphabet = "0123456789abcdef".toCharArray();
        for (int i = 0; i < bytes; i++) {
            hex[i * 2] = alphabet[(raw[i] & 255) >>> 4];
            hex[i * 2 + 1] = alphabet[raw[i] & 15];
        }
        return new String(hex);
    }

    private static String env(String key, String fallback) {
        String value = System.getenv(key);
        return value == null || value.trim().isEmpty() ? fallback : value.trim();
    }
}
