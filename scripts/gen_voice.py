# -*- coding: utf-8 -*-
"""
Bert-VITS2 在线模型 批量合成脚本

端点换成你自己部署/找到的 Bert-VITS2 服务地址（本仓库不附带任何模型与权重）：
    set BERT_VITS_BASE=https://your-endpoint.example.com
参数：(Text, Speaker, SDP/DP混合比, 感情调节, 音素长度, 生成长度)

用法：
    python gen_voice.py                     # 跑内置样片
    python gen_voice.py lines.json 输出目录   # 跑自定义台词表
"""
import hashlib
import json
import os
import sys
import time

import requests

BASE = os.environ.get("BERT_VITS_BASE", "https://your-endpoint.example.com").rstrip("/")
API = BASE + "/api/predict"

# 网关会拦 python-requests 默认 UA，必须伪装成浏览器
HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"),
    "Origin": BASE,
    "Referer": BASE + "/",
    "Content-Type": "application/json",
}

# 样片：覆盖不同语气与 emo 档位，先确认端点通、音色对
DEMO = [
    ("你好，今天过得怎么样？", 0.5),
    ("这件事我得想想——你先别急。", 0.35),
    ("外面下雨了。记得带伞。", 0.55),
    ("不行，我今天真的不想动。", 0.35),
    ("你刚才说什么？我走神了。", 0.45),
    ("谢谢你，一直记着我这边。", 0.45),
    ("困了就先睡，我在这儿。", 0.65),
    ("别关灯，行不行。", 0.25),
    ("嗯……我在听。", 0.55),
    ("明天见。", 0.5),
]


def gen(text, emo=0.5, dpr=0.2, phoneme=0.9, length=0.9, timeout=180, retries=3):
    payload = {
        "data": [text, "Speaker", dpr, emo, phoneme, length],
        "fn_index": 0,
        "session_hash": hashlib.md5(text.encode("utf-8")).hexdigest()[:12],
    }
    last = None
    for i in range(retries):
        try:
            r = requests.post(API, json=payload, headers=HEADERS, timeout=timeout)
            r.raise_for_status()
            j = r.json()
            msg, f = j["data"][0], j["data"][1]
            if msg != "Success" or not isinstance(f, dict):
                raise RuntimeError("合成失败: %r" % (msg,))
            audio = requests.get(BASE + "/file=" + f["name"], headers=HEADERS, timeout=timeout)
            audio.raise_for_status()
            return audio.content
        except Exception as e:
            last = e
            time.sleep(2 + i * 2)
    raise RuntimeError("重试耗尽 %r: %s" % (text, last))


def main():
    if len(sys.argv) >= 3:
        with open(sys.argv[1], encoding="utf-8") as fp:
            items = json.load(fp)          # [{"text":..., "emo":0.5, "file":"line_01"}]
        out_dir = sys.argv[2]
        jobs = [(it["text"], it.get("emo", 0.5), it.get("file")) for it in items]
    else:
        out_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")
        jobs = [(t, e, None) for t, e in DEMO]

    os.makedirs(out_dir, exist_ok=True)
    manifest = []
    for idx, (text, emo, fname) in enumerate(jobs, 1):
        name = fname or "line_%02d" % idx
        path = os.path.join(out_dir, name + ".wav")
        try:
            blob = gen(text, emo=emo)
            with open(path, "wb") as fp:
                fp.write(blob)
            manifest.append({"file": name + ".wav", "text": text, "emo": emo,
                             "bytes": len(blob), "ok": True})
            print("OK  %-12s %6d B  %s" % (name, len(blob), text))
        except Exception as e:
            manifest.append({"file": name + ".wav", "text": text, "emo": emo,
                             "ok": False, "err": str(e)})
            print("ERR %-12s %s" % (name, e))
        time.sleep(1.0)

    with open(os.path.join(out_dir, "manifest.json"), "w", encoding="utf-8") as fp:
        json.dump(manifest, fp, ensure_ascii=False, indent=2)
    ok = sum(1 for m in manifest if m["ok"])
    print("\n完成 %d/%d -> %s" % (ok, len(manifest), out_dir))


if __name__ == "__main__":
    main()