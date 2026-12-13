package android.system;

/** Stand-in: the headless runtime never calls into android.system.Os. */
public class ErrnoException extends Exception {
    public final int errno;
    public ErrnoException(String functionName, int errno) { super(functionName + " errno=" + errno); this.errno = errno; }
    public ErrnoException(String functionName, int errno, Throwable cause) { super(functionName + " errno=" + errno, cause); this.errno = errno; }
}
