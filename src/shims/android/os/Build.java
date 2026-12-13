package android.os;

/** Build identity for the headless container. SDK_INT = 0 keeps Android-only branches off. */
public class Build {

    public static final String MANUFACTURER = "AllIn";
    public static final String BRAND = "AllIn";
    public static final String MODEL = "Docker";
    public static final String DEVICE = "docker";
    public static final String PRODUCT = "allin";
    public static final String FINGERPRINT = "AllIn/docker/headless:1/release/keys";
    public static final String[] SUPPORTED_ABIS = new String[]{"x86_64"};

    public static class VERSION {
        public static final int SDK_INT = 0;
        public static final String RELEASE = "0";
        public static final String CODENAME = "REL";
    }

    public static class VERSION_CODES {
        public static final int N = 24;
        public static final int N_MR1 = 25;
        public static final int O = 26;
        public static final int O_MR1 = 27;
        public static final int P = 28;
        public static final int Q = 29;
        public static final int R = 30;
        public static final int S = 31;
        public static final int TIRAMISU = 33;
        public static final int UPSIDE_DOWN_CAKE = 34;
    }
}
