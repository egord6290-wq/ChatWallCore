cmake_minimum_required(VERSION 3.22.1)

project(wlc_graphics LANGUAGES C CXX)

option(WLC_ENABLE_EGL_CONTEXT_LOSS_TEST_HOOKS "Enable one-shot EGL_CONTEXT_LOST injection in the standalone NativeTest build only" OFF)

# Graphics Core is a renderer/platform-neutral build target. It can be
# configured and linked on a host without Android, EGL, or GLES headers.
add_library(
    wlc_graphics_core
    STATIC
    src/main/cpp/native_graphics.cpp
    src/main/cpp/wlc_resource_manager.cpp
    src/main/cpp/wlc_compositor_policy.cpp
    src/main/cpp/wlc_compositor_geometry.cpp
    src/main/cpp/wlc_compositor_mask_policy.cpp
    src/main/cpp/wlc_compositor_draw_packet.cpp
    src/main/cpp/wlc_compositor_command_executor.cpp
)
set_target_properties(wlc_graphics_core PROPERTIES
    POSITION_INDEPENDENT_CODE ON
)
target_compile_features(wlc_graphics_core PUBLIC cxx_std_17)
target_include_directories(wlc_graphics_core
    PUBLIC include
    PRIVATE src/main/cpp
)
target_compile_options(wlc_graphics_core PRIVATE
    -Wall
    -Wextra
    -Werror
    -fvisibility=hidden
)

if(NOT ANDROID)
    find_package(Threads REQUIRED)
    add_executable(
        wlc_graphics_core_host_smoke
        src/test/graphics_session_lifecycle_smoke.cpp
    )
    target_include_directories(wlc_graphics_core_host_smoke PRIVATE
        include
        src/main/cpp
    )
    target_compile_features(wlc_graphics_core_host_smoke PRIVATE cxx_std_17)
    target_compile_options(wlc_graphics_core_host_smoke PRIVATE
        -Wall
        -Wextra
        -Werror
    )
    target_link_libraries(wlc_graphics_core_host_smoke PRIVATE
        wlc_graphics_core
        Threads::Threads
    )
    enable_testing()
    add_test(NAME wlc_graphics_core_host_smoke
             COMMAND wlc_graphics_core_host_smoke)

    # Integration smokes link the exact production Core archive instead of
    # recompiling its source list independently in CI shell commands.
    function(wlc_add_core_host_smoke target source)
        add_executable(${target} ${source})
        target_include_directories(${target} PRIVATE include src/main/cpp)
        target_compile_features(${target} PRIVATE cxx_std_17)
        target_compile_options(${target} PRIVATE -Wall -Wextra -Werror)
        target_link_libraries(${target} PRIVATE wlc_graphics_core Threads::Threads)
        add_test(NAME ${target} COMMAND ${target})
    endfunction()

    add_executable(wlc_effects_executor_smoke
        src/test/effects_executor_smoke.cpp
        src/main/cpp/wlc_effects_executor.cpp
    )
    target_include_directories(wlc_effects_executor_smoke PRIVATE src/main/cpp)
    target_compile_features(wlc_effects_executor_smoke PRIVATE cxx_std_17)
    target_compile_options(wlc_effects_executor_smoke PRIVATE -Wall -Wextra -Werror)
    add_test(NAME wlc_effects_executor_smoke COMMAND wlc_effects_executor_smoke)

    wlc_add_core_host_smoke(
        wlc_graphics_resource_manager_integration_smoke
        src/test/graphics_resource_manager_integration_smoke.cpp
    )
    wlc_add_core_host_smoke(
        wlc_graphics_compositor_integration_smoke
        src/test/graphics_compositor_integration_smoke.cpp
    )
    wlc_add_core_host_smoke(
        wlc_graphics_blur_integration_smoke
        src/test/graphics_blur_integration_smoke.cpp
    )

    add_executable(wlc_effects_executor_stress_smoke
        src/test/effects_executor_stress_smoke.cpp
        src/main/cpp/wlc_effects_executor.cpp
    )
    target_include_directories(wlc_effects_executor_stress_smoke PRIVATE src/main/cpp)
    target_compile_features(wlc_effects_executor_stress_smoke PRIVATE cxx_std_17)
    target_compile_options(wlc_effects_executor_stress_smoke PRIVATE -Wall -Wextra -Werror)
    add_test(NAME wlc_effects_executor_stress_smoke COMMAND wlc_effects_executor_stress_smoke)

    add_executable(wlc_graphics_effects_integration_smoke
        src/test/graphics_effects_integration_smoke.cpp
        src/main/cpp/wlc_effects_executor.cpp
    )
    target_include_directories(wlc_graphics_effects_integration_smoke PRIVATE
        include src/main/cpp
    )
    target_compile_features(wlc_graphics_effects_integration_smoke PRIVATE cxx_std_17)
    target_compile_options(wlc_graphics_effects_integration_smoke PRIVATE
        -Wall -Wextra -Werror
    )
    target_link_libraries(wlc_graphics_effects_integration_smoke PRIVATE
        wlc_graphics_core Threads::Threads
    )
    add_test(NAME wlc_graphics_effects_integration_smoke
             COMMAND wlc_graphics_effects_integration_smoke)

    add_executable(wlc_gles_blur_shader_manager_smoke
        src/test/gles_blur_adapter_smoke.cpp
        src/main/cpp/wlc_gles_blur_adapter.cpp
        src/main/cpp/wlc_gles_render_target_adapter.cpp
        src/main/cpp/wlc_gles_pass_state_adapter.cpp
        src/main/cpp/wlc_gles_shader.cpp
        src/main/cpp/wlc_gles_shader_manager.cpp
    )
    target_include_directories(wlc_gles_blur_shader_manager_smoke PRIVATE
        src/test/gles_blur_stubs
        src/main/cpp
    )
    target_compile_features(wlc_gles_blur_shader_manager_smoke PRIVATE cxx_std_17)
    target_compile_options(wlc_gles_blur_shader_manager_smoke PRIVATE -Wall -Wextra -Werror)
    add_test(NAME wlc_gles_blur_shader_manager_smoke
             COMMAND wlc_gles_blur_shader_manager_smoke)

    add_executable(wlc_gles_shader_manager_smoke
        src/test/gles_shader_manager_smoke.cpp
        src/main/cpp/wlc_gles_shader.cpp
        src/main/cpp/wlc_gles_shader_manager.cpp
        src/main/cpp/wlc_gles_program.cpp
        src/main/cpp/wlc_gles_texture_pipeline_adapter.cpp
    )
    target_include_directories(wlc_gles_shader_manager_smoke PRIVATE
        src/test/gles_shader_manager_stubs
        src/main/cpp
    )
    target_compile_features(wlc_gles_shader_manager_smoke PRIVATE cxx_std_17)
    target_compile_options(wlc_gles_shader_manager_smoke PRIVATE -Wall -Wextra -Werror)
    add_test(NAME wlc_gles_shader_manager_smoke COMMAND wlc_gles_shader_manager_smoke)

    add_executable(wlc_custom_shader_registry_smoke
        src/test/custom_shader_registry_smoke.cpp
        src/main/cpp/wlc_custom_shader_registry.cpp
    )
    target_include_directories(wlc_custom_shader_registry_smoke PRIVATE src/main/cpp)
    target_compile_features(wlc_custom_shader_registry_smoke PRIVATE cxx_std_17)
    target_compile_options(wlc_custom_shader_registry_smoke PRIVATE -Wall -Wextra -Werror)
    add_test(NAME wlc_custom_shader_registry_smoke COMMAND wlc_custom_shader_registry_smoke)

    add_executable(wlc_gles_custom_shader_effects_smoke
        src/test/gles_custom_shader_effects_smoke.cpp
        src/main/cpp/wlc_custom_shader_registry.cpp
        src/main/cpp/wlc_gles_effects_adapter.cpp
        src/main/cpp/wlc_effects_executor.cpp
        src/main/cpp/wlc_gles_shader.cpp
        src/main/cpp/wlc_gles_shader_manager.cpp
        src/main/cpp/wlc_gles_program.cpp
        src/main/cpp/wlc_gles_draw.cpp
    )
    target_include_directories(wlc_gles_custom_shader_effects_smoke PRIVATE
        src/test/gles_custom_shader_stubs
        src/main/cpp
        include
    )
    target_compile_features(wlc_gles_custom_shader_effects_smoke PRIVATE cxx_std_17)
    target_compile_options(wlc_gles_custom_shader_effects_smoke PRIVATE -Wall -Wextra -Werror)
    add_test(NAME wlc_gles_custom_shader_effects_smoke
             COMMAND wlc_gles_custom_shader_effects_smoke)
endif()

# The final Android facade keeps the existing libwlc_graphics.so name and
# exported C/JNI surface. Platform composition and concrete renderers live here.
if(ANDROID)
    add_library(
        wlc_graphics
        SHARED
        src/main/cpp/wlc_gles_shader.cpp
        src/main/cpp/wlc_gles_shader_manager.cpp
        src/main/cpp/wlc_custom_shader_registry.cpp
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
        src/main/cpp/wlc_gles_compositor_adapter.cpp
        src/main/cpp/wlc_gles_render_target_adapter.cpp
        src/main/cpp/wlc_gles_blur_adapter.cpp
        src/main/cpp/wlc_gles_effects_adapter.cpp
        src/main/cpp/wlc_effects_executor.cpp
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
    target_include_directories(wlc_graphics
        PUBLIC include
        PRIVATE src/main/cpp
    )
    target_compile_options(wlc_graphics PRIVATE
        -Wall
        -Wextra
        -Werror
        -fvisibility=hidden
    )

    # Android 15+ devices may use 16 KB memory pages. 16 KB-aligned PT_LOAD
    # segments remain compatible with devices using traditional 4 KB pages.
    target_link_options(wlc_graphics PRIVATE
        "-Wl,-z,max-page-size=16384"
    )

    find_library(log-lib log)
    find_library(android-lib android)
    find_library(jnigraphics-lib jnigraphics)
    find_library(egl-lib EGL)
    find_library(gles-lib GLESv2)

    target_link_libraries(wlc_graphics PRIVATE
        wlc_graphics_core
        ${log-lib}
        ${android-lib}
        ${jnigraphics-lib}
        ${egl-lib}
        ${gles-lib}
    )

    if(WLC_ENABLE_EGL_CONTEXT_LOSS_TEST_HOOKS)
        target_sources(wlc_graphics PRIVATE
            src/test/android_egl_context_loss_test_hook.cpp
        )
        target_link_options(wlc_graphics PRIVATE
            "-Wl,--wrap=eglMakeCurrent"
            "-Wl,--wrap=eglGetError"
        )
    endif()
endif()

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
add_executable(wlc_color_adjust_contract_smoke
    src/test/color_adjust_contract_smoke.cpp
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
if(ANDROID)
    add_library(wlc_android_api_header_smoke OBJECT
        src/test/android_api_header_smoke.c
    )
endif()
target_include_directories(wlc_c_api_header_smoke PRIVATE include)
target_compile_features(wlc_c_api_header_smoke PRIVATE c_std_11)
target_compile_options(wlc_c_api_header_smoke PRIVATE
    -Wall
    -Wextra
    -Werror
)
if(ANDROID)
    target_include_directories(wlc_android_api_header_smoke PRIVATE include)
    target_compile_features(wlc_android_api_header_smoke PRIVATE c_std_11)
    target_compile_options(wlc_android_api_header_smoke PRIVATE
        -Wall
        -Wextra
        -Werror
    )
endif()

target_include_directories(wlc_resource_manager_smoke PRIVATE include src/main/cpp)
target_include_directories(wlc_compositor_policy_smoke PRIVATE src/main/cpp)
target_include_directories(wlc_compositor_geometry_mask_smoke PRIVATE src/main/cpp)
target_include_directories(wlc_compositor_draw_packet_smoke PRIVATE src/main/cpp)
target_include_directories(wlc_compositor_command_executor_smoke PRIVATE src/main/cpp)
target_include_directories(wlc_renderer_backend_contract_smoke PRIVATE include src/main/cpp)
target_include_directories(wlc_gles_version_smoke PRIVATE src/main/cpp)
target_include_directories(wlc_color_adjust_contract_smoke PRIVATE src/main/cpp)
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
target_compile_features(wlc_color_adjust_contract_smoke PRIVATE cxx_std_17)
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
target_compile_options(wlc_color_adjust_contract_smoke PRIVATE -Wall -Wextra -Werror)
if(NOT ANDROID)
    add_test(NAME wlc_color_adjust_contract_smoke COMMAND wlc_color_adjust_contract_smoke)
endif()
target_compile_options(wlc_gles_shader_validation_smoke PRIVATE -Wall -Wextra -Werror)
target_compile_options(wlc_gles_texture_resource_smoke PRIVATE -Wall -Wextra -Werror)
target_compile_options(wlc_gles_texture_format_smoke PRIVATE -Wall -Wextra -Werror)
target_compile_options(wlc_gles_texture_sampling_smoke PRIVATE -Wall -Wextra -Werror)
target_compile_options(wlc_gles_error_adapter_smoke PRIVATE -Wall -Wextra -Werror)
