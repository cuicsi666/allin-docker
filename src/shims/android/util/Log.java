package android.util;

/** Logcat stand-in: writes to stderr so `docker logs` shows the gateway's own diagnostics. */
public final class Log {

    private Log() {}

    public static int v(String tag, String msg) { return println("V", tag, msg); }
    public static int v(String tag, String msg, Throwable tr) { return println("V", tag, msg + '\n' + stack(tr)); }
    public static int d(String tag, String msg) { return println("D", tag, msg); }
    public static int d(String tag, String msg, Throwable tr) { return println("D", tag, msg + '\n' + stack(tr)); }
    public static int i(String tag, String msg) { return println("I", tag, msg); }
    public static int i(String tag, String msg, Throwable tr) { return println("I", tag, msg + '\n' + stack(tr)); }
    public static int w(String tag, String msg) { return println("W", tag, msg); }
    public static int w(String tag, String msg, Throwable tr) { return println("W", tag, msg + '\n' + stack(tr)); }
    public static int w(String tag, Throwable tr) { return println("W", tag, stack(tr)); }
    public static int e(String tag, String msg) { return println("E", tag, msg); }
    public static int e(String tag, String msg, Throwable tr) { return println("E", tag, msg + '\n' + stack(tr)); }

    public static String getStackTraceString(Throwable tr) { return stack(tr); }

    private static String stack(Throwable tr) {
        if (tr == null) return "";
        java.io.StringWriter writer = new java.io.StringWriter();
        tr.printStackTrace(new java.io.PrintWriter(writer));
        return writer.toString();
    }

    private static int println(String level, String tag, String msg) {
        System.err.println(level + "/" + tag + ": " + msg);
        System.err.flush();
        return 0;
    }
}
