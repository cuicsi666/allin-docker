package com.gaeul.allin;

import android.content.Context;

import com.gaeul.allin.json.JSONObject;

/**
 * Headless replacement for the Android foreground {@code GatewayService}.
 *
 * The container runs one gateway process, so "the service" is simply the process:
 * {@link #isRunning()} follows the listener, and {@link #healthStatus(Context)} reports
 * the same JSON keys the panel already reads, without any Android-only fields.
 */
public final class GatewayService {

    /** The gateway's fixed port (upstream refuses to bind anything else). */
    static final int GATEWAY_PORT = 3425;

    private static volatile GatewayServer activeServer;
    private static final long STARTED_AT = System.currentTimeMillis();

    private GatewayService() {}

    static void attach(GatewayServer server) { activeServer = server; }

    public static boolean isRunning() {
        GatewayServer server = activeServer;
        return server != null && server.isAlive();
    }

    public static boolean isGatewayEnabled(Context context) { return true; }

    public static boolean isForegroundStarted() { return true; }

    public static boolean isTypedForeground() { return false; }

    public static String foregroundTypeName() { return "headless"; }

    public static JSONObject healthStatus(Context context) {
        JSONObject out = new JSONObject();
        GatewayServer server = activeServer;
        try {
            out.put("enabled", true);
            out.put("serviceCreatedAt", STARTED_AT);
            out.put("pid", ProcessHandleCompat.pid());
            out.put("listenerAlive", server != null && server.isAlive());
            GatewayServer.ListenPlan plan = server == null ? null : server.listenPlan();
            out.put("listenAddress", plan == null ? "" : plan.host);
            out.put("listenAction", plan == null ? "" : plan.action);
            out.put("listenNote", plan == null ? "" : plan.note);
            out.put("foreground", true);
            out.put("typedForeground", false);
            out.put("foregroundTypeMask", 0);
            out.put("foregroundTypeName", "headless");
            out.put("expectedForegroundTypeMask", 0);
            out.put("expectedForegroundTypeName", "headless");
            out.put("foregroundStartError", "");
            out.put("wakeLockHeld", false);
            out.put("wifiLockHeld", false);
            out.put("backgroundKeepAlive", "container");
            out.put("phase", isRunning() ? "running" : "stopped");
            out.put("healthState", isRunning() ? "running" : "stopped");
            out.put("activeRequests", server == null ? 0 : server.activeForwardRequests());
            out.put("lastProbeAgeSeconds", -1);
            out.put("lastProbeAt", 0);
            out.put("lastProbeCode", 0);
            out.put("lastProbeMs", 0);
            out.put("consecutiveFailures", 0);
            out.put("restartCount", 0);
            out.put("lastReason", "container");
            out.put("errorType", "");
        } catch (Throwable ignored) {}
        return out;
    }

    static final class ProcessHandleCompat {
        static long pid() {
            try { return ProcessHandle.current().pid(); } catch (Throwable t) { return 1L; }
        }
    }
}
