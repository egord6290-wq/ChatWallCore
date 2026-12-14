#!/usr/bin/env python3
"""Static guards for the atomic scene command-buffer JNI path."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read(path):
    return (ROOT / path).read_text(encoding="utf-8")


def require(source, *tokens):
    for token in tokens:
        assert token in source, "missing scene command-buffer contract token: " + token


def main():
    graphics = read("src/main/java/com/chatwallcore/NativeGraphics.java")
    jni = read("native/src/main/cpp/native_graphics_jni.cpp")
    facade = read("plugin/chatwall_engine.py")
    native_core = read("native/src/main/cpp/native_graphics.cpp")
    runtime_test = read("tools/test_engine_runtime_api.py")

    render_scene = graphics.split("public synchronized Future<Boolean> renderScene(", 1)[1].split(
        "public synchronized Future<Boolean> frameEnd(", 1)[0]
    require(render_scene,
        "NativeGraphics.nativeRenderScene(",
        "ownedTextureIds, ownedLayerData, ownedFitModes")
    assert "NativeGraphics.textureDrawRegionFit(" not in render_scene, (
        "scene layers must not cross JNI individually")

    require(graphics,
        "private static native boolean nativeRenderScene(long sessionId,",
        "long[] textureIds, float[] layerData, int[] fitModes);")
    require(jni,
        "Java_com_chatwallcore_NativeGraphics_nativeRenderScene(",
        "GetLongArrayRegion(textureIdsArray",
        "GetFloatArrayRegion(layerDataArray",
        "GetIntArrayRegion(fitModesArray",
        "count > 16",
        "std::isfinite(rotation)",
        "wlc_graphics_frame_begin(sessionId",
        "wlc_graphics_texture_draw_region_fit(sessionId",
        "wlc_graphics_frame_end(sessionId)")
    require(facade,
        "def render_scene(",
        'self._method("_native_api", "render_scene"',
        "render_scene",
        "SCENE_COMMAND_BUFFER PASS:")
    require(native_core,
        'constexpr char kVersion[] = "0.37.1-video-frame-conversion-dedupe-build1";')
    require(runtime_test,
        "NativeGraphics.nativeRenderScene(")

    print("Engine scene command buffer static guards: PASS")


if __name__ == "__main__":
    main()
