package android.content.res;

import java.io.ByteArrayInputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileNotFoundException;
import java.io.IOException;
import java.io.InputStream;

/** Serves the app's assets/ folder from a normal directory on disk. */
public class AssetManager {

    private final File root;

    public AssetManager(File root) { this.root = root; }

    public InputStream open(String name) throws IOException {
        File file = new File(root, name);
        if (!file.isFile()) throw new FileNotFoundException(name);
        return new FileInputStream(file);
    }

    public String[] list(String path) throws IOException {
        File dir = new File(root, path == null ? "" : path);
        String[] names = dir.list();
        return names == null ? new String[0] : names;
    }

    public InputStream openNonAsset(String name) throws IOException { return open(name); }

    public static InputStream empty() { return new ByteArrayInputStream(new byte[0]); }
}
