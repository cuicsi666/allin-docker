package android.content;

import android.content.pm.ApplicationInfo;
import android.content.pm.PackageManager;
import android.content.res.AssetManager;

import java.io.File;

/**
 * Headless stand-in for Android's Context: only the members the All In gateway core uses.
 * The data directory plays the role of Context.getFilesDir(); assets come from a plain folder.
 */
public class Context {

    public static final int MODE_PRIVATE = 0;

    private final File filesDir;
    private final AssetManager assets;
    private final ApplicationInfo applicationInfo = new ApplicationInfo();

    public Context(File filesDir, AssetManager assets) {
        this.filesDir = filesDir;
        this.assets = assets;
    }

    public File getFilesDir() { return filesDir; }

    public File getCacheDir() {
        File dir = new File(filesDir, "cache");
        if (!dir.isDirectory()) dir.mkdirs();
        return dir;
    }

    public AssetManager getAssets() { return assets; }

    public Context getApplicationContext() { return this; }

    public String getPackageName() { return "com.gaeul.allin"; }

    public ApplicationInfo getApplicationInfo() { return applicationInfo; }

    public SharedPreferences getSharedPreferences(String name, int mode) {
        return SharedPreferences.open(new File(filesDir, "prefs-" + name + ".json"));
    }

    public int checkCallingOrSelfPermission(String permission) {
        return PackageManager.PERMISSION_DENIED;
    }

    public int checkPermission(String permission, int pid, int uid) {
        return PackageManager.PERMISSION_DENIED;
    }
}
