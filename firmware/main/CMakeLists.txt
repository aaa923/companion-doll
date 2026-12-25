idf_component_register(
    SRCS "app_main.c"
    INCLUDE_DIRS "."
    REQUIRES esp-sr driver nvs_flash spiffs esp_partition
)
