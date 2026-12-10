#ifndef CHATWALL_WLC_ANDROID_EGL_PLATFORM_H
#define CHATWALL_WLC_ANDROID_EGL_PLATFORM_H

#include "wlc_graphics_internal.h"

#include <android/native_window.h>

#include <cstdint>

// Creates an Android/EGL platform and transfers its lifetime to the returned
// WlcGraphicsPlatform destroy callback. On failure, output remains empty and
// every partially acquired Android/EGL resource is released.
bool wlc_android_egl_platform_create(ANativeWindow* window,
                                     WlcGraphicsPlatform* output,
                                     char* error,
                                     uint32_t error_capacity);

#endif  // CHATWALL_WLC_ANDROID_EGL_PLATFORM_H
