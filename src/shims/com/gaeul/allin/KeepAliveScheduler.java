package com.gaeul.allin;

import android.content.Context;

import com.gaeul.allin.json.JSONObject;

/**
 * Container stand-in for the Android keepalive scheduler. Docker's restart policy and the
 * process supervisor replace AlarmManager, so scheduling is a no-op and coverage is reported
 * as container-managed to keep the panel honest.
 */
final class KeepAliveScheduler {

    private KeepAliveScheduler() {}

    public static synchronized boolean schedule(Context context) { return true; }

    public static synchronized void cancel(Context context) {}

    public static void tickNow(Context context) {}

    static void recordCheck(Context context, boolean alive, int code) {}

    static void recordOutcome(Context context, String outcome, String error) {}

    static void recordRevive(Context context) {}

    public static JSONObject status(Context context) {
        JSONObject out = new JSONObject();
        try {
            out.put("enabled", true);
            out.put("mode", "container");
            out.put("nextAt", 0);
            out.put("lastCheckAt", System.currentTimeMillis());
            out.put("lastOutcome", "container-restart-policy");
            out.put("lastError", "");
            out.put("reviveCount", 0);
            out.put("scheduled", false);
            out.put("note", "由容器 restart 策略托管");
        } catch (Throwable ignored) {}
        return out;
    }
}
