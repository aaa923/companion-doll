# -*- coding: utf-8 -*-
"""批量生成情绪版台词音频。

读 lines.csv（台词表），按「情绪 -> emo」映射逐段调用 TTS，输出 16kHz/mono/16bit wav，
按 voice/<场景>/<文件名> 落盘，同时写 manifest.json 记录每段文本与段后停顿。

规则（实测得出，详见 docs/tts-tuning.md）：
  - emo 是反向的：值越低越有戏，0.25 最有表情，0.75 最平淡
  - 双段句的 a 段若以句号结尾且不超过 8 字，改破折号做拖音
  - a/b 段之间插 gap 静音，固件按 gap_after_ms 留白
  - 第四声字不能拖（会滑成第一声），拖腔要落在语气词上

用法：
    python gen_all.py --lines ../dialogue/lines.csv --out ./build/voice
    python gen_all.py --lines ../dialogue/lines.csv --out ./build/voice --limit 5
"""
import argparse
import csv
import json
import os
import subprocess
import sys
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gen_voice

SR = 16000
LEN = 1.1            # 全局语速系数，越大越慢
GAP_DEFAULT = 300    # 双段句默认段后静音（毫秒）

# 情绪 -> emo。反向映射：低值=更有戏
EMO = {
    "happy": 0.25, "fearful": 0.25, "sad": 0.30, "tease": 0.35,
    "shy": 0.45, "soft": 0.55, "calm": 0.65, "sleepy": 0.75,
}
# 单句特调，键为 (编号, 段序)
OVERRIDE_EMO = {}
OVERRIDE_TEXT = {}
OVERRIDE_GAP = {}
# 读音修正：模型对个别字声调覆盖不足时用同音字替换（只影响合成，不进固件）
PRONOUNCE_FIX = {}


def text_of(r):
    key = (r["编号"], r["段序"])
    if key in OVERRIDE_TEXT:
        return OVERRIDE_TEXT[key]
    t = r["台词段"]
    for src, dst in PRONOUNCE_FIX.items():
        t = t.replace(src, dst)
    if r["总段数"] == "2" and r["段序"] == "1" and t.endswith("。") and len(t) <= 8:
        t = t[:-1] + "——"
    return t


def emo_of(r):
    key = (r["编号"], r["段序"])
    if key in OVERRIDE_EMO:
        return OVERRIDE_EMO[key]
    return EMO[r["情绪"]]


def to_16k(src_bytes, dst_path, ffmpeg):
    tmp = dst_path + ".raw"
    with open(tmp, "wb") as f:
        f.write(src_bytes)
    rc = subprocess.run([ffmpeg, "-y", "-i", tmp, "-ar", str(SR), "-ac", "1",
                         "-sample_fmt", "s16", dst_path], capture_output=True)
    os.remove(tmp)
    if rc.returncode != 0:
        raise RuntimeError("转码失败: " + rc.stderr.decode("utf-8", "ignore")[-300:])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lines", required=True, help="台词表 csv 路径")
    ap.add_argument("--out", required=True, help="音频输出根目录")
    ap.add_argument("--limit", type=int, default=0, help="只跑前 N 句，用于试听")
    ap.add_argument("--ffmpeg", default="ffmpeg", help="ffmpeg 可执行文件")
    args = ap.parse_args()

    with open(args.lines, encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    rows.sort(key=lambda r: (int(r["编号"]), int(r["段序"])))

    if args.limit:
        keep, ids = [], []
        for r in rows:
            if r["编号"] not in ids:
                ids.append(r["编号"])
            if len(ids) <= args.limit:
                keep.append(r)
        rows = keep

    manifest_path = os.path.join(args.out, "manifest.json")
    os.makedirs(args.out, exist_ok=True)
    manifest = {}
    if os.path.exists(manifest_path):
        manifest = json.load(open(manifest_path, encoding="utf-8"))

    ok = skip = 0
    for r in rows:
        idx, seg = r["编号"], r["段序"]
        fname = r["文件名"].replace(".opus", ".wav")
        scene = r["场景"]
        final = os.path.join(args.out, "voice", scene, fname)
        os.makedirs(os.path.dirname(final), exist_ok=True)

        if os.path.exists(final) and os.path.getsize(final) > 1000:
            skip += 1
            continue

        text, emo = text_of(r), emo_of(r)
        try:
            blob = gen_voice.gen(text, emo=emo, length=LEN)
            to_16k(blob, final, args.ffmpeg)
            dur = os.path.getsize(final) / (SR * 2.0)
            manifest["%s_%s" % (idx, seg)] = {
                "file": fname, "scene": scene, "emotion": r["情绪"],
                "emo": emo, "text": text, "dur": round(dur, 2),
                "gap_after_ms": (OVERRIDE_GAP.get(idx, GAP_DEFAULT)
                                 if r["总段数"] == "2" and seg == "1" else 0),
            }
            json.dump(manifest, open(manifest_path, "w", encoding="utf-8"),
                      ensure_ascii=False, indent=2)
            print("OK  %s_%s %-30s emo=%.2f %5.2fs" % (idx, seg, fname, emo, dur), flush=True)
            ok += 1
        except Exception as e:
            print("ERR %s_%s %s" % (idx, seg, e), flush=True)
            traceback.print_exc()
        time.sleep(1.2)

    print("\n新生成 %d 段，跳过已完成 %d 段 -> %s" % (ok, skip, args.out))


if __name__ == "__main__":
    main()
