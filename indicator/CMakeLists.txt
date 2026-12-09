cmake_minimum_required(VERSION 3.16)

# Standard ESP-IDF top-level project file. Requires ESP-IDF v5.1.x+ (built
# and verified locally against v5.3.5) on $IDF_PATH / a sourced export.sh.
include($ENV{IDF_PATH}/tools/cmake/project.cmake)

# The Indicator's screen/touch/RP2040-link bring-up is NOT reimplemented in
# this project (see main/board/display_init.h's doc comment for why) — it
# reuses the "bsp" component from Seeed's own SenseCAP_Indicator_ESP32
# reference firmware instead of vendoring ~2.5MB of board-support C (LCD
# panel driver, touch driver, IO-expander/RP2040 reset sequencing, onboard
# LoRa radio and barometric sensor bring-up) into this git repo. Clone
# that repo as a sibling of this one so the default path below resolves:
#   cd .. && git clone https://github.com/Seeed-Solution/SenseCAP_Indicator_ESP32.git
# or set SENSECAP_INDICATOR_BSP_DIR to wherever you keep it.
if(DEFINED ENV{SENSECAP_INDICATOR_BSP_DIR})
    set(EXTRA_COMPONENT_DIRS $ENV{SENSECAP_INDICATOR_BSP_DIR})
else()
    set(EXTRA_COMPONENT_DIRS ${CMAKE_CURRENT_LIST_DIR}/../../SenseCAP_Indicator_ESP32/components)
endif()
# LoRaWAN is a heavyweight, unrelated protocol stack that also lives under
# that components/ dir — this app only needs bsp's board-init/display/
# touch/button pieces, same exclusion Seeed's own indicator_basis example
# applies for the same reason.
set(EXCLUDE_COMPONENTS LoRaWAN)

# The vendored bsp/bus/i2c_devices/lora components carry pre-existing
# warnings (e.g. bus/i2c_bus.c's %d-vs-size_t format specifier) that
# ESP-IDF's default -Werror=all turns fatal — not this project's code to
# fix. Seeed's own indicator_basis example works around the same thing
# the same way (see its top-level CMakeLists.txt); matched here rather
# than patching vendored, not-ours files.
add_compile_options(-w)

# Firmware version, embedded in the app image (esp_app_get_description()'s
# `version`, logged at boot); without it ESP-IDF stamps a `git describe`
# string. Matches the other platforms' app version. Must be set before
# project().
set(PROJECT_VER "1.0.0")

project(sensecap_weather_indicator)
