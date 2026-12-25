cmake_minimum_required(VERSION 3.16)

include($ENV{IDF_PATH}/tools/cmake/project.cmake)

project(xiaoyang)

# ---- storage: SPIFFS image holding the 52 wav clips ----
spiffs_create_partition_image(storage wav_image FLASH_IN_PROJECT)

# ---- model: esp-sr binary container (NOT a SPIFFS image) ----
# esp_srmodel_init() parses a custom container built by pack_model.py:
#   [4B model count][32B model name][4B file count]
#   [per file: 32B name + 4B offset + 4B size][data area]
# A plain SPIFFS image in this partition makes the loader treat the SPIFFS
# magic as a huge model count and crash on the first malloc.
set(MODEL_SRC "${CMAKE_CURRENT_SOURCE_DIR}/model_image")
set(MODEL_BIN "${CMAKE_BINARY_DIR}/model.bin")

file(GLOB_RECURSE MODEL_FILES "${MODEL_SRC}/*")

add_custom_command(
    OUTPUT "${MODEL_BIN}"
    COMMAND python3 "${CMAKE_CURRENT_SOURCE_DIR}/components/esp-sr/model/pack_model.py"
            -m "${MODEL_SRC}" -o "${MODEL_BIN}"
    DEPENDS ${MODEL_FILES}
    COMMENT "Packing esp-sr model image into model.bin"
    VERBATIM
)

add_custom_target(xiaoyang_model_bin ALL DEPENDS "${MODEL_BIN}")

esptool_py_flash_to_partition(flash "model" "${MODEL_BIN}")
add_dependencies(flash xiaoyang_model_bin)
