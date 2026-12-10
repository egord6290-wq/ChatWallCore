package com.chatwallcore;

public final class EffectsApiSmoke {
    private static void check(boolean condition) {
        if (!condition) throw new AssertionError("Effects API validation smoke failed");
    }

    public static void main(String[] args) {
        check(NativeGraphics.isValidEffectsRequest(
                1L, 2L, new int[] { NativeGraphics.EFFECT_PASS_NORMAL },
                new float[] { 0.0f, 0.0f, 0.0f, 0.0f }));
        check(NativeGraphics.isValidEffectsRequest(
                1L, 2L, new int[] {
                        NativeGraphics.EFFECT_PASS_NORMAL,
                        NativeGraphics.EFFECT_PASS_TINT,
                        NativeGraphics.EFFECT_PASS_GAUSSIAN_BLUR,
                        NativeGraphics.EFFECT_PASS_COLOR_ADJUST
                }, new float[] {
                        0, 0, 0, 0,
                        0.5f, 1.0f, 0.75f, 1.0f,
                        16.0f, 0, 0, 0,
                        0.15f, 1.25f, 1.4f, 0
                }));
        check(!NativeGraphics.isValidEffectsRequest(0L, 2L,
                new int[] {0}, new float[] {0, 0, 0, 0}));
        check(!NativeGraphics.isValidEffectsRequest(1L, 1L,
                new int[] {0}, new float[] {0, 0, 0, 0}));
        check(!NativeGraphics.isValidEffectsRequest(1L, 2L,
                new int[0], new float[0]));
        check(!NativeGraphics.isValidEffectsRequest(1L, 2L,
                new int[] {0, 0}, new float[] {0, 0, 0, 0}));
        check(NativeGraphics.isValidEffectsRequest(1L, 2L,
                new int[] {NativeGraphics.EFFECT_PASS_COLOR_ADJUST},
                new float[] {0.0f, 1.0f, 1.0f, 0.0f}));
        check(NativeGraphics.isValidEffectsRequest(1L, 2L,
                new int[] {NativeGraphics.EFFECT_PASS_COLOR_ADJUST},
                new float[] {-1.0f, 0.0f, 0.0f, 0.0f}));
        check(NativeGraphics.isValidEffectsRequest(1L, 2L,
                new int[] {NativeGraphics.EFFECT_PASS_COLOR_ADJUST},
                new float[] {1.0f, 2.0f, 2.0f, 0.0f}));
        check(!NativeGraphics.isValidEffectsRequest(1L, 2L,
                new int[] {NativeGraphics.EFFECT_PASS_COLOR_ADJUST},
                new float[] {-1.01f, 1.0f, 1.0f, 0.0f}));
        check(!NativeGraphics.isValidEffectsRequest(1L, 2L,
                new int[] {NativeGraphics.EFFECT_PASS_COLOR_ADJUST},
                new float[] {0.0f, 2.01f, 1.0f, 0.0f}));
        check(!NativeGraphics.isValidEffectsRequest(1L, 2L,
                new int[] {NativeGraphics.EFFECT_PASS_COLOR_ADJUST},
                new float[] {0.0f, 1.0f, -0.01f, 0.0f}));
        check(!NativeGraphics.isValidEffectsRequest(1L, 2L,
                new int[] {NativeGraphics.EFFECT_PASS_COLOR_ADJUST},
                new float[] {Float.NaN, 1.0f, 1.0f, 0.0f}));
        check(!NativeGraphics.isValidEffectsRequest(1L, 2L,
                new int[] {NativeGraphics.EFFECT_PASS_COLOR_ADJUST},
                new float[] {0.0f, Float.POSITIVE_INFINITY, 1.0f, 0.0f}));
        check(!NativeGraphics.isValidEffectsRequest(1L, 2L,
                new int[] {4}, new float[] {0, 0, 0, 0}));
        check(!NativeGraphics.isValidEffectsRequest(1L, 2L,
                new int[] {NativeGraphics.EFFECT_PASS_TINT},
                new float[] {0.5f, 1.1f, 0.5f, 1.0f}));
        check(!NativeGraphics.isValidEffectsRequest(1L, 2L,
                new int[] {NativeGraphics.EFFECT_PASS_GAUSSIAN_BLUR},
                new float[] {2.5f, 0, 0, 0}));
        check(!NativeGraphics.isValidEffectsRequest(1L, 2L,
                new int[] {NativeGraphics.EFFECT_PASS_GAUSSIAN_BLUR},
                new float[] {25.0f, 0, 0, 0}));
        check(!NativeGraphics.isValidEffectsRequest(1L, 2L,
                new int[] {NativeGraphics.EFFECT_PASS_NORMAL},
                new float[] {Float.NaN, 0, 0, 0}));
    }
}
