cmake_minimum_required(VERSION 3.16)
project(picoscope2000_c C)

set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)

if(APPLE)
    # PicoScope 7 libps2000.dylib is x86_64 on macOS
    set(CMAKE_OSX_ARCHITECTURES "x86_64" CACHE STRING "Build architecture" FORCE)
    set(PICO_SEARCH_PATHS
        "/Applications/PicoScope 7 T&M.app/Contents/Resources"
        "/Applications/PicoScope 6.app/Contents/Resources/lib"
        "/usr/local/lib"
    )
elseif(WIN32)
    set(PICO_SEARCH_PATHS
        "C:/Program Files/Pico Technology/SDK/lib"
        "C:/Program Files (x86)/Pico Technology/SDK/lib"
        "C:/Program Files/Pico Technology/PicoScope 7 T&M Stable"
    )
else()
    set(PICO_SEARCH_PATHS "/opt/picoscope/lib" "/usr/local/lib" "/usr/lib")
endif()

find_library(PS2000_LIB NAMES ps2000 libps2000 PATHS ${PICO_SEARCH_PATHS})
if(NOT PS2000_LIB)
    message(FATAL_ERROR "Could not find libps2000 / ps2000.lib. Set -DPS2000_LIB=/path/to/libps2000")
endif()

add_library(ps2000_easy STATIC src/ps2000_easy.c)
target_include_directories(ps2000_easy PUBLIC include)
target_link_libraries(ps2000_easy PUBLIC ${PS2000_LIB})
if(NOT WIN32)
    target_link_libraries(ps2000_easy PUBLIC m)
endif()

foreach(ex 01_device_info 02_block_capture 03_siggen_awg 04_loopback_test)
    add_executable(${ex} examples/${ex}.c)
    target_link_libraries(${ex} PRIVATE ps2000_easy)
    if(APPLE)
        get_filename_component(PS2000_DIR "${PS2000_LIB}" DIRECTORY)
        add_custom_command(TARGET ${ex} POST_BUILD
            COMMAND install_name_tool -change libps2000.2.dylib "${PS2000_DIR}/libps2000.2.dylib" $<TARGET_FILE:${ex}>
        )
    endif()
endforeach()
