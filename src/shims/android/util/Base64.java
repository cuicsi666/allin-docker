package android.util;

import java.nio.charset.StandardCharsets;

/** android.util.Base64 compatible surface used by the provider adapters. */
public final class Base64 {

    public static final int DEFAULT = 0;
    public static final int NO_PADDING = 1;
    public static final int NO_WRAP = 2;
    public static final int CRLF = 4;
    public static final int URL_SAFE = 8;
    public static final int NO_CLOSE = 16;

    private Base64() {}

    public static String encodeToString(byte[] input, int flags) {
        return new String(encode(input, flags), StandardCharsets.US_ASCII);
    }

    public static String encodeToString(byte[] input, int offset, int len, int flags) {
        byte[] slice = new byte[len];
        System.arraycopy(input, offset, slice, 0, len);
        return encodeToString(slice, flags);
    }

    public static byte[] encode(byte[] input, int flags) {
        byte[] out = (flags & URL_SAFE) != 0 ? java.util.Base64.getUrlEncoder().encode(input) : java.util.Base64.getEncoder().encode(input);
        if ((flags & NO_PADDING) != 0) {
            int end = out.length;
            while (end > 0 && out[end - 1] == '=') end--;
            byte[] trimmed = new byte[end];
            System.arraycopy(out, 0, trimmed, 0, end);
            out = trimmed;
        }
        if ((flags & NO_WRAP) == 0) out = wrap(out, (flags & CRLF) != 0 ? "\r\n" : "\n");
        return out;
    }

    public static byte[] decode(String str, int flags) {
        return decode(str.getBytes(StandardCharsets.US_ASCII), flags);
    }

    public static byte[] decode(byte[] input, int flags) {
        return decode(input, 0, input.length, flags);
    }

    public static byte[] decode(byte[] input, int offset, int len, int flags) {
        String text = new String(input, offset, len, StandardCharsets.US_ASCII)
                .replace("\r", "").replace("\n", "").trim();
        StringBuilder normalized = new StringBuilder(text.length());
        for (int i = 0; i < text.length(); i++) {
            char c = text.charAt(i);
            if (c == '-') normalized.append('+');
            else if (c == '_') normalized.append('/');
            else normalized.append(c);
        }
        String value = normalized.toString();
        int pad = value.length() % 4;
        if (pad != 0) {
            if ((flags & NO_PADDING) == 0 && pad == 1) throw new IllegalArgumentException("bad base-64");
            for (int i = pad; i < 4; i++) value += "=";
        }
        return java.util.Base64.getDecoder().decode(value);
    }

    private static byte[] wrap(byte[] data, String newline) {
        if (data.length <= 76) return data;
        StringBuilder sb = new StringBuilder(data.length + data.length / 76 * 2);
        for (int i = 0; i < data.length; i++) {
            if (i > 0 && i % 76 == 0) sb.append(newline);
            sb.append((char) data[i]);
        }
        return sb.toString().getBytes(StandardCharsets.US_ASCII);
    }
}
