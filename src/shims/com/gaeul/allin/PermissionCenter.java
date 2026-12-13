package com.gaeul.allin;

import android.content.Context;

import com.gaeul.allin.json.JSONObject;

/**
 * Headless permission report: a container has no notification/battery/overlay permissions,
 * so every Android-only item is reported as not applicable instead of "missing".
 */
final class PermissionCenter {

    private PermissionCenter() {}

    public static JSONObject status(Context ctx) {
        JSONObject out = new JSONObject();
        try {
            out.put("supported", false);
            out.put("platform", "container");
            out.put("note", "容器部署无需 Android 权限");
            JSONObject notifications = new JSONObject();
            notifications.put("known", false);
            notifications.put("granted", false);
            notifications.put("runtime", false);
            notifications.put("importance", -1);
            notifications.put("ok", true);
            out.put("notifications", notifications);
            JSONObject battery = new JSONObject();
            battery.put("ignored", true);
            battery.put("known", false);
            battery.put("ok", true);
            out.put("battery", battery);
        } catch (Throwable ignored) {}
        return out;
    }

    public static boolean isAcked(Context ctx, String target) { return true; }

    public static long ackedAt(Context ctx, String target) { return 0L; }

    public static boolean setAck(Context ctx, String target, boolean on) { return true; }

    public static boolean openSettings(Context ctx, String target) { return false; }
}
