cmake_minimum_required(VERSION 3.22.1)

project(wlc_graphics LANGUAGES CXX)

add_library(
    wlc_graphics
    SHARED
    src/main/cpp/native_graphics.cpp
)

target_compile_features(wlc_graphics PRIVATE cxx_std_17)

target_compile_options(wlc_graphics PRIVATE
    -Wall
    -Wextra
    -Werror
    -fvisibility=hidden
)

find_library(log-lib log)

target_link_libraries(wlc_graphics PRIVATE ${log-lib})
