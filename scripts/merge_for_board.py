# -*- coding: utf-8 -*-
"""把分段音频按句合并成 01.wav..NN.wav，gap 静音就地烤进文件。

固件 play_wav(id) 只认 /storage/%02d.wav。台词表里一句可以拆成多段（句中情绪转折），
本脚本按「编号」把同一句的 a/b 段拼起来，按 manifest 的 gap_after_ms 插入静音，
最终一句一个文件，固件完全不用知道分段这回事。

用法：
    python merge_for_board.py --lines ../dialogue/lines.csv --voice ./build/voice --out ./build/wav_image
"""
import argparse
import csv
import json
import os
import sys
import wave
from collections import defaultdict

SR = 16000


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lines", required=True, help="台词表 csv")
    ap.add_argument("--voice", required=True, help="gen_all.py 的输出目录（含 manifest.json 与 voice/）")
    ap.add_argument("--out", required=True, help="输出的 01.wav..NN.wav 目录")
    ap.add_argument("--start", type=int, default=1, help="起始编号")
    ap.add_argument("--end", type=int, default=0, help="结束编号，0 表示到表尾")
    args = ap.parse_args()

    man = json.load(open(os.path.join(args.voice, "manifest.json"), encoding="utf-8"))
    rows = list(csv.DictReader(open(args.lines, encoding="utf-8-sig")))
    rows.sort(key=lambda r: (int(r["编号"]), int(r["段序"])))

    groups = defaultdict(list)
    for r in rows:
        groups[r["编号"]].append(r)

    ids = sorted(int(k) for k in groups)
    end = args.end if args.end else max(ids)
    os.makedirs(args.out, exist_ok=True)

    total = 0
    for idx in range(args.start, end + 1):
        segs = groups.get(str(idx))
        if not segs:
            print("跳过 %02d（表里没有）" % idx)
            continue
        pcm = b""
        for r in segs:
            m = man["%s_%s" % (r["编号"], r["段序"])]
            p = os.path.join(args.voice, "voice", m["scene"], m["file"])
            with wave.open(p, "rb") as w:
                if w.getnchannels() != 1 or w.getsampwidth() != 2 or w.getframerate() != SR:
                    raise SystemExit("%s 不是 16k/mono/16bit" % p)
                pcm += w.readframes(w.getnframes())
            gap = m.get("gap_after_ms", 0)
            if gap:
                pcm += b"\x00" * (gap * SR // 1000 * 2)

        dst = os.path.join(args.out, "%02d.wav" % idx)
        with wave.open(dst, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(SR)
            w.writeframes(pcm)
        size = os.path.getsize(dst)
        total += size
        print("%02d  %d 段  %6.2fs  %6d B" % (idx, len(segs), size / (SR * 2.0), size))

    print("\n合计 %.2f MB（%d 字节）" % (total / 1048576.0, total))


if __name__ == "__main__":
    main()
