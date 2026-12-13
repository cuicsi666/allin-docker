package android.content;

import com.gaeul.allin.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.util.HashMap;
import java.util.HashSet;
import java.util.Iterator;
import java.util.Map;
import java.util.Set;

/** JSON-file-backed SharedPreferences; enough for keepalive/permission bookkeeping. */
final class FileSharedPreferences implements SharedPreferences {

    private final File file;
    private final Map<String, Object> values = new HashMap<>();

    FileSharedPreferences(File file) {
        this.file = file;
        load();
    }

    private synchronized void load() {
        values.clear();
        if (file == null || !file.isFile()) return;
        try (FileInputStream in = new FileInputStream(file)) {
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] buffer = new byte[4096];
            int n;
            while ((n = in.read(buffer)) != -1) out.write(buffer, 0, n);
            JSONObject root = new JSONObject(new String(out.toByteArray(), "UTF-8"));
            Iterator<String> keys = root.keys();
            while (keys.hasNext()) {
                String key = keys.next();
                values.put(key, root.opt(key));
            }
        } catch (Throwable ignored) {
            values.clear();
        }
    }

    @Override public synchronized Map<String, ?> getAll() { return new HashMap<>(values); }

    private Object get(String key) { return values.get(key); }

    @Override public String getString(String key, String defValue) {
        Object v = get(key);
        return v instanceof String ? (String) v : defValue;
    }

    @Override @SuppressWarnings("unchecked")
    public Set<String> getStringSet(String key, Set<String> defValues) {
        Object v = get(key);
        return v instanceof Set ? new HashSet<>((Set<String>) v) : defValues;
    }

    @Override public int getInt(String key, int defValue) {
        Object v = get(key);
        return v instanceof Number ? ((Number) v).intValue() : defValue;
    }

    @Override public long getLong(String key, long defValue) {
        Object v = get(key);
        return v instanceof Number ? ((Number) v).longValue() : defValue;
    }

    @Override public float getFloat(String key, float defValue) {
        Object v = get(key);
        return v instanceof Number ? ((Number) v).floatValue() : defValue;
    }

    @Override public boolean getBoolean(String key, boolean defValue) {
        Object v = get(key);
        return v instanceof Boolean ? (Boolean) v : defValue;
    }

    @Override public synchronized boolean contains(String key) { return values.containsKey(key); }

    @Override public Editor edit() { return new EditorImpl(); }

    private final class EditorImpl implements Editor {
        private final Map<String, Object> staged = new HashMap<>();
        private final Set<String> removed = new HashSet<>();
        private boolean cleared;

        @Override public Editor putString(String k, String v) { return set(k, v); }
        @Override public Editor putStringSet(String k, Set<String> v) { return set(k, v == null ? null : new HashSet<>(v)); }
        @Override public Editor putInt(String k, int v) { return set(k, v); }
        @Override public Editor putLong(String k, long v) { return set(k, v); }
        @Override public Editor putFloat(String k, float v) { return set(k, v); }
        @Override public Editor putBoolean(String k, boolean v) { return set(k, v); }
        @Override public Editor remove(String k) { removed.add(k); staged.remove(k); return this; }
        @Override public Editor clear() { cleared = true; staged.clear(); removed.clear(); return this; }
        private Editor set(String k, Object v) { staged.put(k, v); removed.remove(k); return this; }

        @Override public boolean commit() {
            synchronized (FileSharedPreferences.this) {
                if (cleared) values.clear();
                for (String k : removed) values.remove(k);
                values.putAll(staged);
                return store();
            }
        }

        @Override public void apply() { commit(); }
    }

    private boolean store() {
        try {
            JSONObject root = new JSONObject();
            for (Map.Entry<String, Object> e : values.entrySet()) {
                Object v = e.getValue();
                if (v instanceof Set) {
                    com.gaeul.allin.json.JSONArray arr = new com.gaeul.allin.json.JSONArray();
                    for (Object item : (Set<?>) v) arr.put(item);
                    root.put(e.getKey(), arr);
                } else if (v != null) {
                    root.put(e.getKey(), v);
                }
            }
            if (file.getParentFile() != null) file.getParentFile().mkdirs();
            File temp = new File(file.getPath() + ".tmp");
            try (FileOutputStream out = new FileOutputStream(temp)) {
                out.write(root.toString().getBytes("UTF-8"));
                out.getFD().sync();
            }
            if (!temp.renameTo(file)) {
                file.delete();
                return temp.renameTo(file);
            }
            return true;
        } catch (Throwable failure) {
            return false;
        }
    }
}
