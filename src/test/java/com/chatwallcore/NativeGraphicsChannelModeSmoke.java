package com.chatwallcore;

/** Host smoke test for Java/native texture channel-mode range parity. */
public final class NativeGraphicsChannelModeSmoke {
    private static void check(boolean condition, String message) {
        if (!condition) throw new AssertionError(message);
    }

    public static void main(String[] args) {
        for (int mode = 0; mode <= 4; mode++) {
            check(NativeGraphics.isValidTextureChannelMode(mode),
                    "Expected texture channel mode " + mode + " to be accepted");
        }
        check(!NativeGraphics.isValidTextureChannelMode(-1), "Negative channel mode must be rejected");
        check(!NativeGraphics.isValidTextureChannelMode(5), "Channel mode 5 must be rejected");
        check(!NativeGraphics.isValidTextureChannelMode(Integer.MAX_VALUE),
                "Out-of-range channel mode must be rejected");
        System.out.println("NativeGraphics channel mode smoke passed (0..4 accepted; others rejected).");
    }
}
