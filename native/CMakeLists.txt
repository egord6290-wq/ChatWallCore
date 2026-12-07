cmake_minimum_required(VERSION 3.22.1)

project(wlc_graphics LANGUAGES C CXX)

add_library(
    wlc_graphics
    SHARED
    src/main/cpp/native_graphics.cpp
)

target_compile_features(wlc_graphics PRIVATE cxx_std_17)
target_include_directories(wlc_graphics PUBLIC include)

target_compile_options(wlc_graphics PRIVATE
    -Wall
    -Wextra
    -Werror
    -fvisibility=hidden
)

# Android 15+ devices may use 16 KB memory pages. 16 KB-aligned PT_LOAD
# segments remain compatible with devices using the traditional 4 KB pages.
target_link_options(wlc_graphics PRIVATE
    "-Wl,-z,max-page-size=16384"
)

find_library(log-lib log)
find_library(android-lib android)
find_library(egl-lib EGL)
find_library(gles-lib GLESv2)

target_link_libraries(wlc_graphics PRIVATE
    ${log-lib}
    ${android-lib}
    ${egl-lib}
    ${gles-lib}
)

# Compile the public header as C as well as C++; the object is a build-only
# smoke test and is not linked into the shared library.
add_library(wlc_c_api_header_smoke OBJECT
    src/test/c_api_header_smoke.c
)
target_include_directories(wlc_c_api_header_smoke PRIVATE include)
target_compile_features(wlc_c_api_header_smoke PRIVATE c_std_11)
target_compile_options(wlc_c_api_header_smoke PRIVATE
    -Wall
    -Wextra
    -Werror
)
