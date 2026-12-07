# ChatWallCore

A standalone Java/Dex core for the chat live wallpaper plugin.

## Project status

This repository currently contains the build foundation and a deliberately small core bootstrap. It does **not** yet replace the existing Python implementation or the legacy DEX.

## Planned components

- VideoEngine — video playback lifecycle and surface ownership.
- ImageEngine — still images, GIF/WebP decoding and frame caching.
- WallpaperEngine — wallpaper layer creation and sizing.
- GlassEngine — transparent chat panels and bubbles.
- BlurEngine — standard background and fade handling.
- LifecycleEngine — chat/view recreation, pause/resume and cleanup.
- CacheEngine — bounded caches and resource release.

Components will be ported incrementally against the actual exteraGram/Telegram runtime APIs. No reflective hook signatures will be guessed.

## Experimental native graphics

The isolated `native/` module builds an optional Android library, `libwlc_graphics.so`, with a reusable C ABI and a Java/JNI facade. It currently provides EGL Surface setup and a diagnostic clear frame. It is not yet integrated into the wallpaper plugin or the existing `VideoEngine`; device/runtime validation is still required. `ChatWallCore` exposes it through integer handles for the embedded-Python bridge. See [`native/README.md`](native/README.md) for the API, thread contract and CI artifacts.

## Build

Push to `main` or run the **Build ChatWallCore DEX** workflow manually. The workflow compiles Java sources and converts the resulting JAR to DEX using Android Build Tools.

The output is uploaded as a workflow artifact named `ChatWallCore-dex`.

## Compatibility

The initial source targets Java 8 bytecode. Android-specific integrations will be added only after the target plugin runtime/API signatures have been inspected.
