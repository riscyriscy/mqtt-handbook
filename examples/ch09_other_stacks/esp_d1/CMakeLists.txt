cmake_minimum_required(VERSION 3.16)
# ESP-MQTT is taken from its own repository: pass -DESP_MQTT=<path> (tools/fetch_third_party.sh clones it).
set(EXTRA_COMPONENT_DIRS ${ESP_MQTT})
set(COMPONENTS main)
include($ENV{IDF_PATH}/tools/cmake/project.cmake)
project(d1_esp)
