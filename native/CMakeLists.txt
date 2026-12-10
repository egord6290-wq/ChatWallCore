cmake_minimum_required(VERSION 3.22.1)

project(wlc_graphics LANGUAGES C CXX)

add_library(
    wlc_graphics
    SHARED
    src/main/cpp/native_graphics.cpp
    src/main/cpp/wlc_resource_manager.cpp
    src/main/cpp/wlc_gles_shader.cpp
    src/main/cpp/wlc_gles_texture.cpp
    src/main/cpp/wlc_gles_texture_resource_adapter.cpp
    src/main/cpp/wlc_gles_texture_sampling_adapter.cpp
    src/main/cpp/wlc_gles_texture_format_adapter.cpp
    src/main/cpp/wlc_gles_error_adapter.cpp
    src/main/cpp/wlc_gles_framebuffer.cpp
    src/main/cpp/wlc_gles_buffer.cpp
    src/main/cpp/wlc_gles_draw.cpp
    src/main/cpp/wlc_gles_program.cpp
    src/main/cpp/wlc_gles_state.cpp
    src/main/cpp/wlc_gles_pass_state_adapter.cpp
    src/main/cpp/wlc_compositor_policy.cpp
    src/main/cpp/wlc_compositor_geometry.cpp
    src/main/cpp/wlc_compositor_mask_policy.cpp
    src/main/cpp/wlc_compositor_draw_packet.cpp
    src/main/cpp/wlc_compositor_command_executor.cpp
    src/main/cpp/wlc_gles_compositor_adapter.cpp
    src/main/cpp/wlc_gles_render_target_adapter.cpp
    src/main/cpp/wlc_gles_blur_adapter.cpp
    src/main/cpp/wlc_gles_texture_pipeline_adapter.cpp
    src/main/cpp/wlc_gles_renderer_session.cpp
    src/main/cpp/wlc_gles_renderer_factory.cpp
    src/main/cpp/wlc_gles_texture_draw_adapter.cpp
    src/main/cpp/wlc_gles_frame_adapter.cpp
    src/main/cpp/native_graphics_android.cpp
    src/main/cpp/wlc_android_egl_platform.cpp
    src/main/cpp/native_graphics_jni.cpp
    src/main/cpp/wlc_egl_backend.cpp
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
find_library(jnigraphics-lib jnigraphics)
find_library(egl-lib EGL)
find_library(gles-lib GLESv2)

target_link_libraries(wlc_graphics PRIVATE
    ${log-lib}
    ${android-lib}
    ${jnigraphics-lib}
    ${egl-lib}
    ${gles-lib}
)

# Compile the public header as C as well as C++; the object is a build-only
# smoke test and is not linked into the shared library.
add_library(wlc_c_api_header_smoke OBJECT
    src/test/c_api_header_smoke.c
)
add_library(wlc_resource_manager_smoke OBJECT
    src/test/resource_manager_smoke.cpp
)
add_library(wlc_compositor_policy_smoke OBJECT
    src/test/compositor_policy_smoke.cpp
    src/main/cpp/wlc_compositor_policy.cpp
)
add_executable(wlc_compositor_geometry_mask_smoke
    src/test/compositor_geometry_mask_smoke.cpp
    src/main/cpp/wlc_compositor_geometry.cpp
    src/main/cpp/wlc_compositor_mask_policy.cpp
)
add_executable(wlc_compositor_draw_packet_smoke
    src/test/compositor_draw_packet_smoke.cpp
    src/main/cpp/wlc_compositor_draw_packet.cpp
    src/main/cpp/wlc_compositor_geometry.cpp
    src/main/cpp/wlc_compositor_mask_policy.cpp
    src/main/cpp/wlc_compositor_policy.cpp
)
add_executable(wlc_compositor_command_executor_smoke
    src/test/compositor_command_executor_smoke.cpp
    src/main/cpp/wlc_compositor_command_executor.cpp
)
add_executable(wlc_renderer_backend_contract_smoke
    src/test/renderer_backend_contract_smoke.cpp
)
add_executable(wlc_gles_version_smoke
    src/test/gles_version_smoke.cpp
)
add_executable(wlc_gles_shader_validation_smoke
    src/test/gles_shader_validation_smoke.cpp
)
add_executable(wlc_gles_texture_resource_smoke
    src/test/gles_texture_resource_smoke.cpp
    src/main/cpp/wlc_gles_texture_resource_adapter.cpp
)
add_executable(wlc_gles_texture_format_smoke
    src/test/gles_texture_format_smoke.cpp
    src/main/cpp/wlc_gles_texture_format_adapter.cpp
)
add_executable(wlc_gles_texture_sampling_smoke
    src/test/gles_texture_sampling_smoke.cpp
    src/main/cpp/wlc_gles_texture_sampling_adapter.cpp
)
add_executable(wlc_gles_error_adapter_smoke
    src/test/gles_error_adapter_smoke.cpp
    src/main/cpp/wlc_gles_error_adapter.cpp
)
add_library(wlc_android_api_header_smoke OBJECT
    src/test/android_api_header_smoke.c
)
foreach(target wlc_c_api_header_smoke wlc_android_api_header_smoke)
    target_include_directories(${target} PRIVATE include)
    target_compile_features(${target} PRIVATE c_std_11)
    target_compile_options(${target} PRIVATE
        -Wall
        -Wextra
        -Werror
    )
endforeach()

target_include_directories(wlc_resource_manager_smoke PRIVATE include src/main/cpp)
target_include_directories(wlc_compositor_policy_smoke PRIVATE src/main/cpp)
target_include_directories(wlc_compositor_geometry_mask_smoke PRIVATE src/main/cpp)
target_include_directories(wlc_compositor_draw_packet_smoke PRIVATE src/main/cpp)
target_include_directories(wlc_compositor_command_executor_smoke PRIVATE src/main/cpp)
target_include_directories(wlc_renderer_backend_contract_smoke PRIVATE include src/main/cpp)
target_include_directories(wlc_gles_version_smoke PRIVATE src/main/cpp)
target_include_directories(wlc_gles_shader_validation_smoke PRIVATE src/main/cpp)
target_include_directories(wlc_gles_texture_resource_smoke PRIVATE src/main/cpp src/test/stubs)
target_include_directories(wlc_gles_texture_format_smoke PRIVATE src/main/cpp src/test/stubs)
target_include_directories(wlc_gles_texture_sampling_smoke PRIVATE src/main/cpp src/test/stubs)
target_include_directories(wlc_gles_error_adapter_smoke PRIVATE src/main/cpp src/test/gles_error_stubs)
target_compile_features(wlc_resource_manager_smoke PRIVATE cxx_std_17)
target_compile_features(wlc_compositor_policy_smoke PRIVATE cxx_std_17)
target_compile_features(wlc_compositor_geometry_mask_smoke PRIVATE cxx_std_17)
target_compile_features(wlc_compositor_draw_packet_smoke PRIVATE cxx_std_17)
target_compile_features(wlc_compositor_command_executor_smoke PRIVATE cxx_std_17)
target_compile_features(wlc_renderer_backend_contract_smoke PRIVATE cxx_std_17)
target_compile_features(wlc_gles_version_smoke PRIVATE cxx_std_17)
target_compile_features(wlc_gles_shader_validation_smoke PRIVATE cxx_std_17)
target_compile_features(wlc_gles_texture_resource_smoke PRIVATE cxx_std_17)
target_compile_features(wlc_gles_texture_format_smoke PRIVATE cxx_std_17)
target_compile_features(wlc_gles_texture_sampling_smoke PRIVATE cxx_std_17)
target_compile_features(wlc_gles_error_adapter_smoke PRIVATE cxx_std_17)
target_compile_options(wlc_resource_manager_smoke PRIVATE -Wall -Wextra -Werror)
target_compile_options(wlc_compositor_policy_smoke PRIVATE -Wall -Wextra -Werror)
target_compile_options(wlc_compositor_geometry_mask_smoke PRIVATE -Wall -Wextra -Werror)
target_compile_options(wlc_compositor_draw_packet_smoke PRIVATE -Wall -Wextra -Werror)
target_compile_options(wlc_compositor_command_executor_smoke PRIVATE -Wall -Wextra -Werror)
target_compile_options(wlc_renderer_backend_contract_smoke PRIVATE -Wall -Wextra -Werror)
target_compile_options(wlc_gles_version_smoke PRIVATE -Wall -Wextra -Werror)
target_compile_options(wlc_gles_shader_validation_smoke PRIVATE -Wall -Wextra -Werror)
target_compile_options(wlc_gles_texture_resource_smoke PRIVATE -Wall -Wextra -Werror)
target_compile_options(wlc_gles_texture_format_smoke PRIVATE -Wall -Wextra -Werror)
target_compile_options(wlc_gles_texture_sampling_smoke PRIVATE -Wall -Wextra -Werror)
target_compile_options(wlc_gles_error_adapter_smoke PRIVATE -Wall -Wextra -Werror)
