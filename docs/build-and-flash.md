# 从零编译到烧录

---

## 一、准备 ESP-IDF

需要 **ESP-IDF v5.3 或更新**。

```bash
git clone -b v5.3.2 --recursive https://github.com/espressif/esp-idf.git
cd esp-idf
./install.sh esp32s3
. ./export.sh
```

Windows 用 `install.bat esp32s3` + `export.bat`。

---

## 二、准备两个数据目录

工程 CMakeLists 里声明了两个分区镜像，编译前必须存在对应目录：

### model_image/ —— 识别模型

`esp_srmodel_init("model")` 读的不是 SPIFFS，是 esp-sr 自己的容器格式：

```
[4B 模型数][32B 模型名][4B 文件数][每文件: 32B 名字 + 4B 偏移 + 4B 大小][数据区]
```

生成方式：从 esp-sr 组件里取 `mn5q8_cn` 模型目录，拷成 `model_image/mn5q8_cn/`，里面应该有：

```
model_image/mn5q8_cn/_MODEL_INFO_
model_image/mn5q8_cn/mn5q8_data
model_image/mn5q8_cn/mn5q8_index
```

CMakeLists 会自动调 `components/esp-sr/model/pack_model.py` 打包成 `build/model.bin` 并烧到 `model` 分区。

> 如果你用了别的模型（mn6/mn7），很可能崩，见下面第 5 节。

### wav_image/ —— 音频

放 `01.wav` … `52.wav`，16kHz / mono / 16bit。用 `scripts/merge_for_board.py` 生成。

如果暂时没有音频，先放一个 1 秒的静音 wav 占位（文件名 `01.wav`），让编译通过。

---

## 三、编译

```bash
cd firmware
idf.py set-target esp32s3
idf.py build
```

第一次编译会拉 esp-sr 等组件，几分钟。

---

## 四、烧录

### 全量烧录

```bash
idf.py -p COM3 flash monitor
```

会依次写 bootloader、分区表、app、model、storage。

### 只换音频（推荐）

换了台词不用重编固件，只重烧 storage 分区，快得多：

```bash
python scripts/pack_and_flash.py --wav-image build/wav_image --out build/storage.bin --port COM3
```

等价于：

```bash
python $IDF_PATH/components/spiffs/spiffsgen.py \
    --page-size=256 --block-size=4096 --obj-name-len=32 --meta-len=4 \
    --use-magic --use-magic-len \
    0x870000 build/wav_image build/storage.bin

python -m esptool --chip esp32s3 -p COM3 -b 921600 \
    write_flash 0x790000 build/storage.bin
```

> **打包参数必须和 sdkconfig 一致**（page 256 / block 4096 / name 32 / meta 4 / magic + magic-len）。参数不对，板子会报 `storage mount failed` 或读到乱码。

---

## 五、踩过的坑

### mn6_cn / mn7_cn 会崩

现象是能加载、但在 `multinet->create()` 里 panic：

```
Guru Meditation Error: Core 1 panic'ed (LoadProhibited)
Backtrace: _svfprintf_r -> sprintf -> model_create (multinet6_quantized.c:973)
           -> model_init (:1699) -> sr_task (app_main.c)
```

根因：mn6/mn7 的模型目录里带独立的 `vocab` 文件，`model_create()` 在 flash-mmap 模式下要拼这个文件路径并 `sprintf`，而路径基址是 NULL。

排除过程：PSRAM 空闲 8.3MB、内部 RAM 349KB、mmap 句柄有效、4 个文件大小和 `model_info` 全对——都不是原因。

解法：**换 mn5q8_cn**。MultiNet5 的中文词表编译在库里，只有 `mn5q8_data` + `mn5q8_index` 两个文件，不走路径拼接分支。实测 52 条命令词全部通过，`rejected: 0`。

代价：mn5q8 是 8bit 量化，精度略低于 mn6。

### 分区类型写错会崩

`model` 分区的 subtype 是 `spiffs`（0x82），但**内容不是 SPIFFS 镜像**，是 esp-sr 容器。如果误把 SPIFFS 镜像烧进去，加载器会把 SPIFFS 的 magic 当成一个巨大的模型数，第一次 malloc 就崩。

### 内部 RAM 不够

内部 RAM 只有 312KB，MultiNet5 会做大量小分配。必须：

```ini
CONFIG_SPIRAM_MALLOC_ALWAYSINTERNAL=0
CONFIG_SPIRAM_MALLOC_RESERVE_INTERNAL=32768
```

让分配优先走 PSRAM，只给 DMA 留 32KB 内部 RAM。否则 `model_create` 中途 NULL 解引用。

### I2S TX 没开 auto_clear 会有嗡嗡声

```c
chan_cfg.auto_clear = true;
```

不开的话 TX 欠载时 DMA 会循环播放最后一帧，听感是持续的嗡嗡声，而且**只在第一次播放之后出现**，重启就消失——非常容易误判成硬件问题。

---

## 六、验证是否成功

串口 115200，正常启动日志：

```
I (1490) xiaoyang: storage: 7783008/8125121 bytes used
I (1491) xiaoyang: mic ready
I (1492) xiaoyang: speaker ready
I (1493) xiaoyang: playback self-test: playing 01.wav
I (3727) xiaoyang: played /storage/01.wav
I (3738) xiaoyang: Successfully load srmodels
I (3747) xiaoyang: multinet: mn5q8_cn
I (4079) xiaoyang: commands added: 52, rejected: 0
I (4107) xiaoyang: listening...
```

对照检查：

| 看什么 | 正常值 |
|---|---|
| `storage: X/Y bytes used` | X 大于 0，约等于你音频总大小 |
| `played 01.wav` 的耗时 | 约等于 01.wav 时长 + 0.4 秒 |
| `commands added` | 52，`rejected: 0` |
| `level L=` | 说话时几百到几千，静音时接近 0 |

对着麦克风说「你好」（10cm 内），应该出现：

```
I (xxxx) xiaoyang: hit id=1 prob=0.9x text=...
I (xxxx) xiaoyang: played /storage/01.wav
```

`rejected` 不是 0 说明有拼音不在模型词表里，日志会列出是哪条。
