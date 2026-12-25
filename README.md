# 陪伴玩偶 · Companion Doll

把一只 50cm 的毛绒玩偶，做成一个**不联网、离线就能对话**的语音伙伴。

说一句「你好」，它接一句；说「我好累」，它让你靠着；说「再见」，它会低落地跟你说走了啊，然后等你回来。

硬件成本 60 元出头，全部跑在 ESP32-S3 上：本地命令词识别 + 预置语音播报，不依赖云端、不需要 Wi-Fi、断网也能用。

![status](https://img.shields.io/badge/ESP32--S3-N16R8-blue) ![status](https://img.shields.io/badge/license-MIT-green)

---

## 这个仓库里没有音频

只有代码、脚本、台词文本和文档。

音频文件、TTS 模型权重，以及任何形式的转存，都没有，也不会补。

台词是我自己写的，随便用。角色的声音属于原权利方，这个项目不主张什么。

如果你只想要一个能说话的玩偶，用哪个 TTS 都行，把 `dialogue/lines.csv` 换成你自己写的台词就行。

---

## 使用声明

`docs/tts-tuning.md` 仅提供技术路径说明，不构成对任何第三方音色、角色形象或相关知识产权的授权、许可或认可。

本仓库不提供、不附带、不代为分发任何角色音色模型或成品音频，亦未获得任何角色权利方的授权、认可或背书，与任何角色权利方无关联。

使用者基于本仓库生成的全部音频内容，其来源合法性、使用范围及由此产生的一切后果，由使用者自行判断并承担全部责任，与本项目作者无关。

基于本仓库生成的音频，不得用于公开发布、商业用途、二次分发，亦不得宣称其为官方出品或经权利方授权。

---

## 它能做什么

| 能力 | 说明 |
|---|---|
| 离线命令词识别 | 52 条中文命令词，本地 MultiNet5 模型，不联网、不录音上传 |
| 情绪化语音 | 一句台词可以拆成两段，段间插静音，做出「先低落、再撒娇」的转折 |
| 上电自检 | 开机自动播一句，方便判断喇叭链路通不通 |
| 单板运行 | 识别 + 播报都在一颗 ESP32-S3 上，无外部服务 |

**它做不到**：自由对话。这是预置台词的语音助手，不是大模型。想接大模型，看 [xiaozhi-esp32](https://github.com/78/xiaozhi-esp32)。

---

## 硬件清单

| 件 | 型号 | 参考价 |
|---|---|---|
| 主控 | ESP32-S3-N16R8 开发板（16MB Flash / 8MB PSRAM） | 35 元 |
| 麦克风 | INMP441（I2S 数字麦） | 8 元 |
| 功放 | MAX98357A（I2S 功放，3W） | 8 元 |
| 喇叭 | 4Ω 3W 小喇叭 + 端子线 | 5 元 |
| 供电 | 充电宝 + USB 线 | 已有 |
| 外壳 | 50cm 毛绒玩偶 + 小背包 | 已有 |
| 接线 | 免焊面包板 + 杜邦线（母对母） | 10 元 |

不需要焊接。全部用杜邦线插面包板。

---

## 接线

### INMP441 麦克风

| INMP441 | ESP32-S3 | 说明 |
|---|---|---|
| VDD | 3V3 | |
| GND | GND | |
| L/R | **GND** | 必须接地，选左声道 |
| SCK | GPIO5 | |
| WS | GPIO4 | |
| SD | GPIO6 | |

### MAX98357A 功放

| MAX98357A | ESP32-S3 | 说明 |
|---|---|---|
| VIN | **5V** | 用 3.3V 声音会明显变小 |
| GND | GND | |
| LRC | GPIO16 | |
| BCLK | GPIO15 | |
| DIN | GPIO7 | |
| **SD** | **3V3** | **必须接**，悬空会静音 |
| GAIN | 悬空 | 默认 9dB |

> **`SD` 引脚必须拉高。** 它是关断兼模式复用脚，悬空时电平不确定，芯片大概率一直处于关断状态。症状极具迷惑性：串口日志一路正常（`played /storage/01.wav`、播放耗时和音频时长完全对得上），但喇叭一点声音都没有。

> 喇叭红线接端子 `+`，白线接 `-`。**不要接耳机**，BTL 输出不能共地，会烧功放。

---

## 三步跑起来

### 1. 编译固件

需要 ESP-IDF v5.3 以上。

```bash
cd firmware
idf.py set-target esp32s3
idf.py build
idf.py -p /dev/ttyUSB0 flash monitor
```

首次编译前要准备 `model_image/`（识别模型）和 `wav_image/`（音频），否则 CMake 会报错。两个目录的生成方法见 `docs/build-and-flash.md`。

### 2. 合成音频

```bash
pip install -r scripts/requirements.txt

# 逐段合成（--limit 5 先试听前 5 句）
python scripts/gen_all.py --lines dialogue/lines.csv --out build/voice

# 把一句的多段拼成整句，gap 静音烤进文件
python scripts/merge_for_board.py \
    --lines dialogue/lines.csv \
    --voice build/voice \
    --out build/wav_image
```

`merge_for_board.py` 输出 `01.wav` … `52.wav`，一句一个文件。**固件只认这个命名**，所以句中分段这件事对固件是透明的。

### 3. 打包并烧录

```bash
# 只打包
python scripts/pack_and_flash.py --wav-image build/wav_image --out build/storage.bin

# 打包 + 烧到 storage 分区
python scripts/pack_and_flash.py --wav-image build/wav_image --out build/storage.bin --port COM3
```

正常启动的串口日志应该是：

```
I (1490) xiaoyang: storage: 7783008/8125121 bytes used
I (1493) xiaoyang: playback self-test: playing 01.wav
I (3727) xiaoyang: played /storage/01.wav
I (4079) xiaoyang: commands added: 52, rejected: 0
I (4107) xiaoyang: listening...
```

`storage used` 有数字、`played 01.wav` 耗时和音频时长对得上，就说明音频烧对了。

---

## 目录结构

```
companion-doll/
├── firmware/               ESP-IDF 工程
│   ├── main/app_main.c     识别 + 播放主程序
│   ├── CMakeLists.txt      含 model / storage 两个分区的打包规则
│   ├── partitions.csv      16MB 分区表
│   └── sdkconfig.defaults  PSRAM、MultiNet5、SPIFFS 参数
├── scripts/
│   ├── gen_voice.py        TTS 接口封装
│   ├── gen_all.py          批量合成 + 情绪映射
│   ├── merge_for_board.py  分段音频合并成整句
│   └── pack_and_flash.py   SPIFFS 打包 + 烧录
├── dialogue/lines.csv      示例台词表（52 句 / 82 段，换成你自己的）
└── docs/
    ├── wiring.md           接线细节与排查
    ├── tts-tuning.md       音色复刻 + 情绪参数规律
    ├── build-and-flash.md  从零编译到烧录
    └── doll-mount.md       塞进玩偶：走线、供电、固定
```

---

## 几个踩坑换来的设计

**一句台词拆成多段，在文件里拼回去。**
情绪转折靠段间停顿和语速落差。与其改固件做播放序列，不如在生成阶段就把 a 段、gap、b 段拼成一个 wav。固件保持「一个 id 一个文件」的简单逻辑，`app_main.c` 里没有一行播放调度代码。

**gap 用 150~300ms，不是随便定的。**
太短（<120ms）听着像句子卡了一下，太长（>400ms）像两句话。300ms 是多数句子的甜点，个别情绪转换紧的句子用 150ms。

**识别模型必须用 mn5q8_cn。**
mn6_cn / mn7_cn 在 esp-sr v2.0.0 的 flash-mmap 模式下会在 `model_create()` 里因为 `vocab` 路径拼接崩溃（`sprintf` 解引用空指针）。这个 bug 花了大半天才定位，换 mn5q8 后 52 条命令词全部通过。详见 `docs/build-and-flash.md`。

**PSRAM 分配策略很关键。**
内部 RAM 只有 312KB，MultiNet5 会做大量小分配。`CONFIG_SPIRAM_MALLOC_ALWAYSINTERNAL=0` 让分配优先走 PSRAM，只给 DMA 保留 32KB 内部 RAM，否则 `model_create` 中途就会 NULL。

---

## 已知限制

- 播报时麦克风仍在采集，靠播放后清空缓冲避免自触发；环境吵时可能连续触发
- 命令词最短 2 个音节，短词误触发率高于长词
- 没有唤醒词门控，MultiNet 常开，功耗约 100~150mA，充电宝能撑一天多
- 52 条台词是固定回复，不会组合、不会追问

---

## 致谢与来源

- [ESP-IDF](https://github.com/espressif/esp-idf) — Apache-2.0
- [esp-sr](https://github.com/espressif/esp-sr) — Apache-2.0，中文 MultiNet 模型随组件分发
- Bert-VITS2 音色方案来自社区公开项目，仓库**不包含**其模型与音频，详见 `docs/tts-tuning.md`

## 许可

本仓库的代码以 [MIT](LICENSE) 发布，台词文本可自由使用、修改与再分发。

MIT 许可的覆盖范围仅限本仓库内的代码与文本，不延及任何第三方音色、角色形象或相关知识产权。据此生成的音频不属于本许可的授权对象，使用限制见上文「使用声明」。
