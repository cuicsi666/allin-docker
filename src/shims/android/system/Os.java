package android.system;

import java.io.FileDescriptor;

/** Android-only directory fsync lives here; on the JVM the desktop path is used instead. */
public final class Os {
    private Os() {}
    public static FileDescriptor open(String path, int flags, int mode) throws ErrnoException {
        throw new ErrnoException("open", OsConstants.EINVAL);
    }
    public static void fsync(FileDescriptor fd) throws ErrnoException {
        throw new ErrnoException("fsync", OsConstants.EINVAL);
    }
    public static void close(FileDescriptor fd) throws ErrnoException { }
}
