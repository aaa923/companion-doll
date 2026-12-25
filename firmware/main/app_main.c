/*
 * xiaoyang - offline voice assistant for ESP32-S3-N16R8
 *
 * Audio input : INMP441  (I2S0: WS=GPIO4, SCK=GPIO5, SD=GPIO6, L/R->GND)
 * Audio output: MAX98357A (I2S1: BCLK=GPIO15, LRC=GPIO16, DIN=GPIO7)
 * Recognition : ESP-SR MultiNet5 Chinese (mn5q8_cn), always-on command words
 * Playback    : pre-rendered wav clips stored in SPIFFS partition "storage"
 */

#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include <sys/stat.h>

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "esp_log.h"
#include "esp_err.h"
#include "esp_spiffs.h"
#include "esp_heap_caps.h"
#include "nvs_flash.h"
#include "driver/i2s_std.h"

#include "esp_mn_iface.h"
#include "esp_mn_models.h"
#include "esp_mn_speech_commands.h"
#include "model_path.h"

static const char *TAG = "xiaoyang";

/* ---------------- hardware ---------------- */
#define MIC_WS    4
#define MIC_SCK   5
#define MIC_SD    6

#define SPK_BCLK  15
#define SPK_LRC   16
#define SPK_DIN   7

#define SAMPLE_RATE 16000
#define NUM_CMDS    52

/* ---------------- command table ---------------- */
static const char *cmd_pinyin[NUM_CMDS + 1] = {
    [1]  = "ni hao xiao yang",
    [2]  = "zai ma",
    [3]  = "zao shang hao",
    [4]  = "wan an",
    [5]  = "ni shi shui",
    [6]  = "ni ji sui le",
    [7]  = "ni jia zai na",
    [8]  = "wo xi huan ni",
    [9]  = "ni zhen ke ai",
    [10] = "wo hao lei",
    [11] = "wo hao nan guo",
    [12] = "ni shi zhen de yang ma",
    [13] = "chang shou ge",
    [14] = "jiang ge xiao hua",
    [15] = "jiang ge gu shi",
    [16] = "tiao ge wu",
    [17] = "xian zai ji dian",
    [18] = "ni pa shen me",
    [19] = "ni hui gan shen me",
    [20] = "ni hao ben a",
    [21] = "xie xie ni",
    [22] = "ni hui xiang wo ma",
    [23] = "jia you",
    [24] = "zai jian",
    [25] = "wo chu men le",
    [26] = "an jing yi dian",
    [27] = "ni xi huan shen me",
    [28] = "ni kai xin ma",
    [29] = "ni lei bu lei",
    [30] = "ni zai gan ma",
    [31] = "wo shui bu zhao",
    [32] = "ni gu dan ma",
    [33] = "wo bu gou hao",
    [34] = "jiao wo ming zi",
    [35] = "wo bu xiang li ni le",
    [36] = "ni xi bu xi huan wo",
    [37] = "ni you peng you ma",
    [38] = "wo you dian leng",
    [39] = "ji de wo duo jiu",
    [40] = "wo hui lai le",
    [41] = "shuo ju zhen xin hua",
    [42] = "zen me bu shuo hua",
    [43] = "ni xin li you ren ma",
    [44] = "ni zuo meng ma",
    [45] = "ni ting jian le ma",
    [46] = "wo gan mao le",
    [47] = "wo e le",
    [48] = "wo pang le",
    [49] = "ni neng zhan qi lai ma",
    [50] = "wo ba ni fang na hao",
    [51] = "ni hui mei dian ma",
    [52] = "ming tian jian",
};

/* ---------------- handles ---------------- */
static i2s_chan_handle_t s_rx = NULL;
static i2s_chan_handle_t s_tx = NULL;

/* ---------------- I2S mic ---------------- */
static void mic_init(void)
{
    i2s_chan_config_t chan_cfg = I2S_CHANNEL_DEFAULT_CONFIG(I2S_NUM_0, I2S_ROLE_MASTER);
    chan_cfg.auto_clear = true;
    ESP_ERROR_CHECK(i2s_new_channel(&chan_cfg, NULL, &s_rx));

    i2s_std_config_t std_cfg = {
        .clk_cfg  = I2S_STD_CLK_DEFAULT_CONFIG(SAMPLE_RATE),
        /* INMP441 is a stereo part: it needs the full L+R frame (64 * fs BCLK).
           Running the bus as MONO halves BCLK and the mic never lines up. */
        .slot_cfg = I2S_STD_PHILIP_SLOT_DEFAULT_CONFIG(I2S_DATA_BIT_WIDTH_32BIT, I2S_SLOT_MODE_STEREO),
        .gpio_cfg = {
            .mclk = I2S_GPIO_UNUSED,
            .bclk = MIC_SCK,
            .ws   = MIC_WS,
            .dout = I2S_GPIO_UNUSED,
            .din  = MIC_SD,
            .invert_flags = { 0 },
        },
    };

    ESP_ERROR_CHECK(i2s_channel_init_std_mode(s_rx, &std_cfg));
    ESP_ERROR_CHECK(i2s_channel_enable(s_rx));
    ESP_LOGI(TAG, "mic ready");
}

/* ---------------- I2S speaker ---------------- */
static void spk_init(void)
{
    i2s_chan_config_t chan_cfg = I2S_CHANNEL_DEFAULT_CONFIG(I2S_NUM_1, I2S_ROLE_MASTER);
    /* TX underrun must emit silence. Without this the DMA keeps looping the
       last frame written, which the amp renders as a constant buzz that only
       appears after the first playback (and clears on reboot). */
    chan_cfg.auto_clear = true;
    ESP_ERROR_CHECK(i2s_new_channel(&chan_cfg, &s_tx, NULL));

    i2s_std_config_t std_cfg = {
        .clk_cfg  = I2S_STD_CLK_DEFAULT_CONFIG(SAMPLE_RATE),
        .slot_cfg = I2S_STD_PHILIP_SLOT_DEFAULT_CONFIG(I2S_DATA_BIT_WIDTH_16BIT, I2S_SLOT_MODE_STEREO),
        .gpio_cfg = {
            .mclk = I2S_GPIO_UNUSED,
            .bclk = SPK_BCLK,
            .ws   = SPK_LRC,
            .dout = SPK_DIN,
            .din  = I2S_GPIO_UNUSED,
            .invert_flags = { 0 },
        },
    };
    ESP_ERROR_CHECK(i2s_channel_init_std_mode(s_tx, &std_cfg));
    ESP_ERROR_CHECK(i2s_channel_enable(s_tx));
    ESP_LOGI(TAG, "speaker ready");
}

/* ---------------- wav playback ---------------- */
static void play_wav(int id)
{
    char path[32];
    snprintf(path, sizeof(path), "/storage/%02d.wav", id);

    FILE *f = fopen(path, "rb");
    if (f == NULL) {
        ESP_LOGE(TAG, "cannot open %s", path);
        return;
    }
    /* skip 44-byte RIFF header */
    fseek(f, 44, SEEK_SET);

    static int16_t mono[512];
    static int16_t stereo[1024];
    size_t n;

    while ((n = fread(mono, sizeof(int16_t), 512, f)) > 0) {
        for (size_t i = 0; i < n; i++) {
            stereo[i * 2]     = mono[i];
            stereo[i * 2 + 1] = mono[i];
        }
        size_t written = 0;
        esp_err_t wr = i2s_channel_write(s_tx, stereo, n * 4, &written, portMAX_DELAY);
        if (wr != ESP_OK) {
            ESP_LOGE(TAG, "i2s write failed: %s (wrote %u/%u)",
                     esp_err_to_name(wr), (unsigned)written, (unsigned)(n * 4));
            break;
        }
    }
    fclose(f);

    /* push ~400 ms of silence through so no audio tail is left in the DMA ring */
    memset(stereo, 0, sizeof(stereo));
    for (int k = 0; k < 6; k++) {
        size_t w = 0;
        i2s_channel_write(s_tx, stereo, sizeof(stereo), &w, portMAX_DELAY);
    }

    ESP_LOGI(TAG, "played %s", path);
}

/* drop whatever the mic picked up while we were talking */
static void mic_flush_buffer(int chunksize, int32_t *dst)
{
    size_t br = 0;
    while (i2s_channel_read(s_rx, dst, chunksize * 2 * sizeof(int32_t), &br, 0) == ESP_OK && br > 0) {
        /* keep draining */
    }
}

/* ---------------- recognition task ---------------- */
static void sr_task(void *arg)
{
    srmodel_list_t *models = esp_srmodel_init("model");
    if (models == NULL) {
        ESP_LOGE(TAG, "esp_srmodel_init failed");
        vTaskDelete(NULL);
        return;
    }
    ESP_LOGI(TAG, "models loaded: %d", models->num);

    char *mn_name = esp_srmodel_filter(models, ESP_MN_PREFIX, ESP_MN_CHINESE);
    if (mn_name == NULL) {
        ESP_LOGE(TAG, "no chinese multinet found");
        vTaskDelete(NULL);
        return;
    }
    ESP_LOGI(TAG, "multinet: %s", mn_name);

    for (int i = 0; i < models->num; i++) {
        srmodel_data_t *md = models->model_data ? models->model_data[i] : NULL;
        ESP_LOGI(TAG, "model[%d] name=%s info=%s files=%d",
                 i, models->model_name[i],
                 models->model_info[i] ? models->model_info[i] : "(NULL)",
                 md ? md->num : -1);
        for (int j = 0; md && j < md->num; j++) {
            ESP_LOGI(TAG, "  file[%d]=%s size=%d", j, md->files[j], md->sizes[j]);
        }
    }

    esp_mn_iface_t *multinet = esp_mn_handle_from_name(mn_name);
    ESP_LOGI(TAG, "heap: total=%u psram=%u internal=%u mmap=%p",
             (unsigned)esp_get_free_heap_size(),
             (unsigned)heap_caps_get_free_size(MALLOC_CAP_SPIRAM),
             (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL),
             models->mmap_handle);
    ESP_LOGI(TAG, "creating multinet...");
    model_iface_data_t *model_data = multinet->create(mn_name, 6000);
    if (model_data == NULL) {
        ESP_LOGE(TAG, "multinet create failed");
        vTaskDelete(NULL);
        return;
    }

    esp_mn_commands_alloc(multinet, model_data);

    /* Raise the trigger threshold. With the default (unset) threshold the
       model fires on 0.11 confidence, which makes neighbours like
       "wo you dian nan guo" and "wo you dian leng" collapse onto one id. */
    if (multinet->set_det_threshold != NULL) {
        int thr_ret = multinet->set_det_threshold(model_data, 0.92f);
        ESP_LOGI(TAG, "det threshold -> 0.92 (ret=%d)", thr_ret);
    } else {
        ESP_LOGW(TAG, "set_det_threshold not supported by this model");
    }

    int rejected = 0;
    for (int i = 1; i <= NUM_CMDS; i++) {
        if (multinet->check_speech_command(model_data, cmd_pinyin[i]) == 0) {
            ESP_LOGW(TAG, "cmd %d not tokenizable: %s", i, cmd_pinyin[i]);
            rejected++;
            continue;
        }
        esp_mn_commands_add(i, cmd_pinyin[i]);
    }
    ESP_LOGI(TAG, "commands added: %d, rejected: %d", NUM_CMDS - rejected, rejected);

    esp_mn_error_t *err = esp_mn_commands_update();
    if (err != NULL && err->num > 0) {
        ESP_LOGW(TAG, "model rejected %d phrases", err->num);
    }

    int chunksize = multinet->get_samp_chunksize(model_data);
    int rate = multinet->get_samp_rate(model_data);
    ESP_LOGI(TAG, "chunksize=%d samples, rate=%d", chunksize, rate);

    int32_t *raw = heap_caps_malloc(chunksize * 2 * sizeof(int32_t), MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    int16_t *pcm = heap_caps_malloc(chunksize * sizeof(int16_t), MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (raw == NULL || pcm == NULL) {
        ESP_LOGE(TAG, "buffer alloc failed");
        vTaskDelete(NULL);
        return;
    }

    int32_t s_peak = 0;
    int64_t s_absum = 0;
    int s_lvl_cnt = 0;

    ESP_LOGI(TAG, "listening...");
    while (1) {
        size_t br = 0;
        esp_err_t r = i2s_channel_read(s_rx, raw, chunksize * 2 * sizeof(int32_t), &br, pdMS_TO_TICKS(1000));
        if (r != ESP_OK || br == 0) {
            continue;
        }
        int32_t rpeak = 0;
        int64_t rabsum = 0;
        for (int i = 0; i < chunksize; i++) {
            /* stereo frame: [L, R]; INMP441 with L/R->GND talks on the left slot */
            int16_t l = (int16_t)(raw[2 * i] >> 16);
            int16_t rr = (int16_t)(raw[2 * i + 1] >> 16);
            pcm[i] = l;
            int32_t a = l < 0 ? -l : l;
            int32_t ar = rr < 0 ? -rr : rr;
            if (a > s_peak) s_peak = a;
            if (ar > rpeak) rpeak = ar;
            s_absum += a;
            rabsum += ar;
        }
        s_lvl_cnt += chunksize;
        if (s_lvl_cnt >= rate) {
            /* mic sanity check: silence sits near 0, speech peaks in the hundreds+ */
            ESP_LOGI(TAG, "level L=%d R=%d", (int)s_peak, (int)rpeak);
            s_peak = 0;
            s_absum = 0;
            s_lvl_cnt = 0;
        }

        esp_mn_state_t st = multinet->detect(model_data, pcm);

        if (st == ESP_MN_STATE_DETECTED) {
            esp_mn_results_t *res = multinet->get_results(model_data);
            if (res != NULL && res->num > 0) {
                int id = res->command_id[0];
                ESP_LOGI(TAG, "hit id=%d prob=%.2f text=%s", id, res->prob[0], res->string);
                if (id >= 1 && id <= NUM_CMDS) {
                    play_wav(id);
                    mic_flush_buffer(chunksize, raw);
                }
            }
            multinet->clean(model_data);
        } else if (st == ESP_MN_STATE_TIMEOUT) {
            multinet->clean(model_data);
        }
    }
}

/* ---------------- entry ---------------- */
void app_main(void)
{
    esp_err_t ret = nvs_flash_init();
    if (ret == ESP_ERR_NVS_NO_FREE_PAGES || ret == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        ESP_ERROR_CHECK(nvs_flash_erase());
        ret = nvs_flash_init();
    }
    ESP_ERROR_CHECK(ret);

    esp_vfs_spiffs_conf_t conf = {
        .base_path = "/storage",
        .partition_label = "storage",
        .max_files = 8,
        .format_if_mount_failed = false,
    };
    ret = esp_vfs_spiffs_register(&conf);
    if (ret != ESP_OK) {
        ESP_LOGE(TAG, "storage mount failed: %s", esp_err_to_name(ret));
    } else {
        size_t total = 0, used = 0;
        esp_spiffs_info("storage", &total, &used);
        ESP_LOGI(TAG, "storage: %d/%d bytes used", (int)used, (int)total);
    }

    mic_init();
    spk_init();

    /* power-on playback self-test: proves the I2S TX -> MAX98357A path
       without needing speech recognition to fire first */
    ESP_LOGI(TAG, "playback self-test: playing 01.wav");
    play_wav(1);

    xTaskCreatePinnedToCore(sr_task, "sr", 8192, NULL, 5, NULL, 1);
}
