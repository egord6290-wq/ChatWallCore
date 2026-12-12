package com.chatwallcore;

/** Host-side validation for the additive custom-shader Runtime API boundary. */
public final class CustomShaderApiSmoke {
    private static void check(boolean value, String message) {
        if (!value) throw new AssertionError(message);
    }

    public static void main(String[] args) {
        String[] names = {"amount", "mode"};
        int[] types = {
                NativeGraphics.CUSTOM_PARAMETER_FLOAT,
                NativeGraphics.CUSTOM_PARAMETER_INT
        };
        float[] defaults = {0.5f, 0f, 0f, 0f, 0f, 0f, 0f, 0f};
        float[] minimums = {-1f, 0f, 0f, 0f, 0f, 0f, 0f, 0f};
        float[] maximums = {1f, 0f, 0f, 0f, 0f, 0f, 0f, 0f};
        int[] integerDefaults = {0, 2};
        int[] integerMinimums = {0, 0};
        int[] integerMaximums = {0, 3};
        int[] flags = {
                NativeGraphics.CUSTOM_PARAMETER_HAS_MINIMUM
                        | NativeGraphics.CUSTOM_PARAMETER_HAS_MAXIMUM,
                NativeGraphics.CUSTOM_PARAMETER_HAS_INT_MINIMUM
                        | NativeGraphics.CUSTOM_PARAMETER_HAS_INT_MAXIMUM
        };
        String es2 = "precision mediump float; varying vec2 vTexCoord;"
                + "uniform sampler2D uTexture; uniform float uParam_amount;"
                + "uniform int uParam_mode; void main(){gl_FragColor=texture2D(uTexture,vTexCoord);}";
        String es3 = "#version 300 es\nprecision mediump float; in vec2 vTexCoord;"
                + "uniform sampler2D uTexture; uniform float uParam_amount;"
                + "uniform int uParam_mode; out vec4 color;"
                + "void main(){color=texture(uTexture,vTexCoord);}";
        check(NativeGraphics.isValidCustomShaderDescriptorRequest(
                "custom.smoke.tint", 1, es2, es3, names, types, defaults,
                minimums, maximums, integerDefaults, integerMinimums,
                integerMaximums, flags), "valid descriptor rejected");
        check(!NativeGraphics.isValidCustomShaderDescriptorRequest(
                "custom.smoke.tint", 0, es2, es3, names, types, defaults,
                minimums, maximums, integerDefaults, integerMinimums,
                integerMaximums, flags), "zero revision accepted");
        check(!NativeGraphics.isValidCustomShaderDescriptorRequest(
                "custom.smoke.tint", 1, es2, es3, new String[] {"same", "same"},
                types, defaults, minimums, maximums, integerDefaults,
                integerMinimums, integerMaximums, flags), "duplicate names accepted");
        check(!NativeGraphics.isValidCustomShaderDescriptorRequest(
                "custom.smoke.tint", 1, es2, es3, names, new int[] {0},
                defaults, minimums, maximums, integerDefaults, integerMinimums,
                integerMaximums, flags), "mismatched metadata arrays accepted");
        check(!NativeGraphics.isValidCustomShaderDescriptorRequest(
                "custom.smoke.tint", 1, es2, es3, names, types, defaults,
                minimums, maximums, integerDefaults, integerMinimums,
                integerMaximums, new int[] {16, 12}), "unknown parameter flags accepted");
        check(!NativeGraphics.isValidCustomShaderDescriptorRequest(
                "custom.Bad", 1, es2, es3, names, types, defaults,
                minimums, maximums, integerDefaults, integerMinimums,
                integerMaximums, flags), "invalid descriptor ID accepted");
        check(!NativeGraphics.isValidCustomShaderDescriptorRequest(
                "custom.onlyone", 1, es2, es3, names, types, defaults,
                minimums, maximums, integerDefaults, integerMinimums,
                integerMaximums, flags), "descriptor with too few ID segments accepted");

        check(NativeGraphics.isValidCustomShaderSnapshot(null, null, null),
                "default snapshot rejected");
        check(NativeGraphics.isValidCustomShaderSnapshot(
                types, new float[8], new int[2]), "typed snapshot rejected");
        float[] nonFinite = new float[8];
        nonFinite[3] = Float.NaN;
        check(!NativeGraphics.isValidCustomShaderSnapshot(
                types, nonFinite, new int[2]), "NaN snapshot accepted");
        check(!NativeGraphics.isValidCustomShaderSnapshot(
                types, new float[4], new int[2]), "short float snapshot accepted");
        check(!NativeGraphics.isValidCustomShaderSnapshot(
                new int[17], new float[68], new int[17]), "oversized snapshot accepted");
        try {
            NativeGraphics.class.getDeclaredMethod(
                    "attachSurfaceGles2Diagnostic", Object.class);
            ChatWallCore.class.getDeclaredMethod(
                    "nativeAttachSurfaceGles2Diagnostic", int.class, Object.class);
        } catch (NoSuchMethodException missing) {
            throw new AssertionError("forced GLES2 diagnostic bridge is missing", missing);
        }
        System.out.println("CustomShaderApiSmoke: PASS");
    }
}
