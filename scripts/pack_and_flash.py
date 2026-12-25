# -*- coding: utf-8 -*-
"""把 wav_image 目录打成 SPIFFS 镜像，并（可选）烧到板子的 storage 分区。

仓库里不附带任何音频，所以镜像必须由使用者自己生成。打包参数必须和固件
sdkconfig 里的 SPIFFS 配置一致，否则挂载会失败（README 有说明）。

用法：
    # 只打包
    python pack_and_flash.py --wav-image ./build/wav_image --out ./build/storage.bin
    # 打包并烧录
    python pack_and_flash.py --wav-image ./build/wav_image --out ./build/storage.bin --port COM3
"""
import argparse
import os
import shutil
import subprocess
import sys

PART_SIZE = 0x870000      # storage 分区大小（8.4MB），见 firmware/partitions.csv
OFFSET = "0x790000"       # storage 分区偏移

# 必须与 firmware/sdkconfig.defaults 一致
PAGE_SIZE = 256
BLOCK_SIZE = 4096
OBJ_NAME_LEN = 32
META_LEN = 4


def find_spiffsgen():
    idf = os.environ.get("IDF_PATH")
    if idf:
        p = os.path.join(idf, "components", "spiffs", "spiffsgen.py")
        if os.path.exists(p):
            return p
    found = shutil.which("spiffsgen.py")
    if found:
        return found
    sys.exit("找不到 spiffsgen.py，请设置 IDF_PATH 指向 ESP-IDF 目录")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--wav-image", required=True, help="含 01.wav..NN.wav 的目录")
    ap.add_argument("--out", required=True, help="输出的 storage.bin 路径")
    ap.add_argument("--size", type=lambda s: int(s, 0), default=PART_SIZE)
    ap.add_argument("--port", default="", help="串口名，给了就烧录")
    ap.add_argument("--baud", default="921600")
    args = ap.parse_args()

    wavs = [f for f in os.listdir(args.wav_image) if f.lower().endswith(".wav")]
    if not wavs:
        sys.exit("%s 里没有 wav" % args.wav_image)

    raw = sum(os.path.getsize(os.path.join(args.wav_image, f)) for f in wavs)
    print("音频 %d 个，合计 %.2f MB，分区 %.2f MB" % (
        len(wavs), raw / 1048576.0, args.size / 1048576.0))
    if raw > args.size * 0.95:
        print("警告：音频接近分区上限，打包可能失败")

    gen = find_spiffsgen()
    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
    cmd = [sys.executable, gen,
           "--page-size=%d" % PAGE_SIZE,
           "--block-size=%d" % BLOCK_SIZE,
           "--obj-name-len=%d" % OBJ_NAME_LEN,
           "--meta-len=%d" % META_LEN,
           "--use-magic", "--use-magic-len",
           str(args.size), args.wav_image, args.out]
    print("打包:", " ".join(cmd))
    r = subprocess.run(cmd)
    if r.returncode != 0:
        sys.exit("打包失败")
    print("镜像 %.2f MB -> %s" % (os.path.getsize(args.out) / 1048576.0, args.out))

    if args.port:
        flash = [sys.executable, "-m", "esptool", "--chip", "esp32s3",
                 "-p", args.port, "-b", args.baud,
                 "write_flash", OFFSET, args.out]
        print("烧录:", " ".join(flash))
        r = subprocess.run(flash)
        if r.returncode != 0:
            sys.exit("烧录失败")
        print("完成，复位后看串口日志确认 storage 挂载与自检播放")


if __name__ == "__main__":
    main()
