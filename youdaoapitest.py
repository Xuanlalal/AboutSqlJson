# youdao_check_py3.py
# -*- coding: utf-8 -*-
import uuid
import requests
import hashlib
import time
import json
import os

YOUDAO_URL = 'https://openapi.youdao.com/api'
# 用环境变量优先，便于以后隐藏；否则用你给的ID/秘钥
APP_KEY    = os.getenv("YOUDAO_APP_KEY", "58bc15427fe8d848")
APP_SECRET = os.getenv("YOUDAO_APP_SECRET", "XRwy9pmPuPsNFJXBU4bdnTogCLIObxzO")


def encrypt(signStr: str) -> str:
    return hashlib.sha256(signStr.encode('utf-8')).hexdigest()

def truncate(q: str) -> str:
    if q is None:
        q = ""
    size = len(q)
    return q if size <= 20 else (q[0:10] + str(size) + q[size - 10:size])

def do_request(data: dict) -> requests.Response:
    headers = {'Content-Type': 'application/x-www-form-urlencoded'}
    return requests.post(YOUDAO_URL, data=data, headers=headers, timeout=15)

def connect():
    q = "Hello, Youdao! This is a Python3 v3-signature sanity check."

    data = {}
    data['from'] = 'auto'       # 自动检测源语言
    data['to'] = 'zh-CHS'       # 目标中文（简体）
    data['signType'] = 'v3'
    curtime = str(int(time.time()))
    data['curtime'] = curtime
    salt = str(uuid.uuid4())
    signStr = APP_KEY + truncate(q) + salt + curtime + APP_SECRET
    sign = encrypt(signStr)
    data['appKey'] = APP_KEY
    data['q'] = q
    data['salt'] = salt
    data['sign'] = sign
    # data['vocabId'] = "可选：你的用户词表ID"

    resp = do_request(data)
    resp.raise_for_status()

    ct = resp.headers.get('Content-Type', '')
    if 'audio/mp3' in ct:
        millis = int(round(time.time() * 1000))
        filePath = f"youdao_{millis}.mp3"
        with open(filePath, 'wb') as fo:
            fo.write(resp.content)
        print("收到音频，已保存：", filePath)
    else:
        js = resp.json()
        print("原始响应：")
        print(json.dumps(js, ensure_ascii=False, indent=2))
        code = str(js.get('errorCode'))
        if code == '0':
            print("翻译结果：", "".join(js.get('translation', [])))
        else:
            print("❌ 出错：errorCode =", code)

if __name__ == '__main__':
    connect()
