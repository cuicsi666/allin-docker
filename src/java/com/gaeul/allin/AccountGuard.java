package com.gaeul.allin;

import com.gaeul.allin.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.util.Arrays;
import java.util.HashMap;
import java.util.HashSet;
import java.util.Map;
import java.util.Set;
import java.util.TimeZone;

/**
 * 账号主动保护（Account Guard）
 *
 * 背景：小浣熊上游实测约 48~50 次成功调用后触发风控封禁（200108，固定 180 分钟）。
 * 与其被动挨封，不如在临近阈值时主动掐断。
 *
 * 规则（2026-12-01 修订）：
 * - 计数按「时间窗口」滚动，不再永久累计
 * - 窗口锚点：每天 12:00，之后每 4 小时切一个新窗口（12/16/20/00/04/08 点）
 * - 窗口内累计成功调用达到 limit（默认 45）→ 进入保护期 restMs（默认 3.5 小时）
 * - 保护期内该账号不被路由选中；到期自动恢复并清零，重新计
 *
 * 这样「12 点重置 + 每 4 小时重置」两者都满足，且不会让计数一直累积到误触发。
 *
 * 状态持久化到 {dataDir}/account-guard.json，容器重启不丢。
 */
final class AccountGuard {

    /** 触发保护的窗口内累计成功调用数（可用 -Dallin.guardLimit= 覆盖） */
    private static final int LIMIT = Integer.getInteger("allin.guardLimit", 45);
    /** 保护时长（毫秒），默认 3.5 小时 */
    private static final long REST_MS = Long.getLong("allin.guardRestMs", 12600000L);
    /** 计数窗口时长（毫秒），默认 4 小时 */
    private static final long WINDOW_MS = Long.getLong("allin.guardWindowMs", 4L * 3600L * 1000L);
    /** 每天重置锚点（小时），默认 12 点 */
    private static final int ANCHOR_HOUR = Integer.getInteger("allin.guardAnchorHour", 12);
    /** 生效的供应商（逗号分隔），默认只对小浣熊生效 */
    private static final Set<String> PROVIDERS = new HashSet<String>(Arrays.asList(
            System.getProperty("allin.guardProviders", "raccoon").split(",")));
    /** 计数落盘节流间隔 */
    private static final long SAVE_THROTTLE_MS = 5000L;

    private static final class Entry {
        int count;          // 当前窗口内的成功次数
        long until;         // 保护截止时间戳，0 = 未保护
        long lastAt;        // 最近一次成功时间
        long windowStart;   // 当前计数窗口起点（毫秒），窗口切换即清零
        String name = "";
    }

    private static final Map<String, Entry> entries = new HashMap<String, Entry>();
    private static File store;
    private static long lastSave;
    private static volatile boolean dirty;

    private AccountGuard() { }

    /**
     * 计算「当前时间」所属计数窗口的起点。
     * 锚点 = 每天 ANCHOR_HOUR 点，之后每 WINDOW_MS 切一个窗口。
     * 例如锚点 12 点、窗口 4 小时：窗口为 08-12、12-16、16-20、20-00、00-04、04-08。
     */
    static long windowStartMs(long now) {
        java.util.Calendar cal = java.util.Calendar.getInstance(TimeZone.getTimeZone("Asia/Shanghai"));
        cal.setTimeInMillis(now);
        int y = cal.get(java.util.Calendar.YEAR);
        int mo = cal.get(java.util.Calendar.MONTH);
        int d = cal.get(java.util.Calendar.DAY_OF_MONTH);

        java.util.Calendar anchor = java.util.Calendar.getInstance(TimeZone.getTimeZone("Asia/Shanghai"));
        anchor.clear();
        anchor.set(y, mo, d, ANCHOR_HOUR, 0, 0);
        long anchorMs = anchor.getTimeInMillis();
        long diff = now - anchorMs;                    // 可能为负（现在在锚点之前）
        long idx = Math.floorDiv(diff, WINDOW_MS);
        return anchorMs + idx * WINDOW_MS;
    }

    static synchronized void init(File dir) {
        if (dir == null) return;
        store = new File(dir, "account-guard.json");
        entries.clear();
        if (!store.isFile()) return;
        InputStream in = null;
        try {
            in = new FileInputStream(store);
            ByteArrayOutputStream buf = new ByteArrayOutputStream();
            byte[] chunk = new byte[4096];
            int n;
            while ((n = in.read(chunk)) > 0) buf.write(chunk, 0, n);
            JSONObject root = new JSONObject(new String(buf.toByteArray(), "UTF-8"));
            JSONObject accts = root.optJSONObject("accounts");
            if (accts != null) {
                long now = System.currentTimeMillis();
                for (String id : accts.keySet()) {
                    JSONObject o = accts.optJSONObject(id);
                    if (o == null) continue;
                    Entry e = new Entry();
                    e.count = o.optInt("count", 0);
                    e.until = o.optLong("until", 0L);
                    e.lastAt = o.optLong("lastAt", 0L);
                    e.windowStart = o.optLong("windowStart", windowStartMs(now));
                    e.name = o.optString("name", "");
                    entries.put(id, e);
                }
            }
            try { android.util.Log.w("Magpie", "账号保护状态已加载："
                    + entries.size() + " 条（阈值 " + LIMIT + " 次 / 保护 " + (REST_MS / 60000L)
                    + " 分钟 / 窗口 " + (WINDOW_MS / 60000L) + " 分钟，锚点 " + ANCHOR_HOUR + " 点）"); }
            catch (Throwable ignored) { }
        } catch (Throwable t) {
            try { android.util.Log.w("Magpie", "读取账号保护状态失败（按空继续）: " + t.getMessage()); }
            catch (Throwable ignored) { }
        } finally {
            if (in != null) try { in.close(); } catch (Throwable ignored) { }
        }
    }

    /** 账号标识：优先 id，其次 accountId，再次 uid */
    private static String keyOf(JSONObject a) {
        if (a == null) return null;
        String[] fields = {"id", "accountId", "uid"};
        for (String f : fields) {
            String v = a.optString(f, "").trim();
            if (!v.isEmpty()) return v;
        }
        return null;
    }

    /** 把计数对齐到当前窗口（窗口变了就清零）。返回对齐后的 Entry。 */
    private static void alignWindow(Entry e, long now) {
        long ws = windowStartMs(now);
        if (e.windowStart != ws) {
            e.windowStart = ws;
            e.count = 0;
            dirty = true;
        }
    }

    /**
     * 是否处于保护期。到期会自动清零恢复。
     * 供选号链路调用，必须廉价且无副作用（除到期清理）。
     */
    static synchronized boolean isProtected(JSONObject account) {
        if (account == null) return false;
        String id = keyOf(account);
        if (id == null) return false;
        Entry e = entries.get(id);
        if (e == null || e.until <= 0L) return false;
        long now = System.currentTimeMillis();
        if (now >= e.until) {
            e.until = 0L;
            e.count = 0;
            dirty = true;
            saveNow();
            try {
                android.util.Log.w("Magpie", "账号保护期满已恢复: "
                        + (e.name == null || e.name.isEmpty() ? id : e.name));
            } catch (Throwable ignored) { }
            return false;
        }
        return true;
    }

    /** 直接按 key 判断（面板/诊断用） */
    static synchronized boolean isProtectedKey(String id) {
        if (id == null) return false;
        Entry e = entries.get(id);
        if (e == null || e.until <= 0L) return false;
        return System.currentTimeMillis() < e.until;
    }

    /** 记录一次成功调用；窗口内达到阈值则进入保护期 */
    static synchronized void recordSuccess(String provider, String accountId, String name) {
        if (accountId == null || accountId.isEmpty()) return;
        if (provider != null && !PROVIDERS.contains(provider)) return;
        long now = System.currentTimeMillis();
        Entry e = entries.get(accountId);
        if (e == null) {
            e = new Entry();
            e.windowStart = windowStartMs(now);
            entries.put(accountId, e);
        }
        if (name != null && !name.isEmpty()) e.name = name;
        // 保护期内不计数（此时本来也不会被选中）
        if (e.until > now) return;
        // 窗口对齐：进入新窗口（12点/每4小时）自动清零，避免永久累计
        alignWindow(e, now);
        e.count++;
        e.lastAt = now;
        dirty = true;
        if (e.count >= LIMIT) {
            e.until = now + REST_MS;
            saveNow();
            try {
                android.util.Log.w("Magpie", "账号达 " + e.count + " 次成功调用（本窗口），进入保护期 "
                        + (REST_MS / 60000L) + " 分钟: "
                        + (e.name == null || e.name.isEmpty() ? accountId : e.name));
            } catch (Throwable ignored) { }
        } else {
            saveThrottled();
        }
    }

    /** 供诊断/面板读取的快照 */
    static synchronized JSONObject snapshot(long now) {
        JSONObject out = new JSONObject();
        JSONObject accts = new JSONObject();
        try {
            for (Map.Entry<String, Entry> mo : entries.entrySet()) {
                Entry e = mo.getValue();
                alignWindow(e, now);
                long left = e.until > now ? (e.until - now) : 0L;
                JSONObject o = new JSONObject();
                o.put("name", e.name == null ? "" : e.name);
                o.put("count", e.count);
                o.put("limit", LIMIT);
                o.put("protected", left > 0L);
                o.put("until", e.until);
                o.put("leftMs", left);
                o.put("lastAt", e.lastAt);
                o.put("windowStart", e.windowStart);
                o.put("windowLeftMs", Math.max(0L, e.windowStart + WINDOW_MS - now));
                accts.put(mo.getKey(), o);
            }
            out.put("accounts", accts);
            out.put("limit", LIMIT);
            out.put("restMs", REST_MS);
            out.put("windowMs", WINDOW_MS);
            out.put("anchorHour", ANCHOR_HOUR);
            out.put("providers", new com.gaeul.allin.json.JSONArray(PROVIDERS));
            out.put("ok", true);
        } catch (Throwable t) {
            try { out.put("ok", false).put("error", t.getMessage()); } catch (Throwable ignored) { }
        }
        return out;
    }

    /** 手动清零某个账号（面板恢复按钮） */
    static synchronized boolean reset(String accountId) {
        if (accountId == null || accountId.isEmpty()) return false;
        Entry e = entries.get(accountId);
        if (e == null) return false;
        e.until = 0L;
        e.count = 0;
        e.windowStart = windowStartMs(System.currentTimeMillis());
        dirty = true;
        saveNow();
        return true;
    }

    /** 清零全部 */
    static synchronized void resetAll() {
        entries.clear();
        dirty = true;
        saveNow();
    }

    private static void saveThrottled() {
        long now = System.currentTimeMillis();
        if (now - lastSave >= SAVE_THROTTLE_MS) saveNow();
    }

    private static void saveNow() {
        if (store == null) return;
        FileOutputStream out = null;
        try {
            JSONObject root = new JSONObject();
            JSONObject accts = new JSONObject();
            for (Map.Entry<String, Entry> mo : entries.entrySet()) {
                Entry e = mo.getValue();
                JSONObject o = new JSONObject();
                o.put("count", e.count);
                o.put("until", e.until);
                o.put("lastAt", e.lastAt);
                o.put("windowStart", e.windowStart);
                o.put("name", e.name == null ? "" : e.name);
                accts.put(mo.getKey(), o);
            }
            root.put("accounts", accts);
            root.put("savedAt", System.currentTimeMillis());
            File tmp = new File(store.getAbsolutePath() + ".tmp");
            out = new FileOutputStream(tmp);
            out.write(root.toString().getBytes("UTF-8"));
            out.flush();
            out.close();
            out = null;
            if (!tmp.renameTo(store)) {
                if (store.exists()) store.delete();
                tmp.renameTo(store);
            }
            lastSave = System.currentTimeMillis();
            dirty = false;
        } catch (Throwable t) {
            try { android.util.Log.w("Magpie", "保存账号保护状态失败: " + t.getMessage()); }
            catch (Throwable ignored) { }
        } finally {
            if (out != null) try { out.close(); } catch (Throwable ignored) { }
        }
    }
}
