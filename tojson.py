# tojson_youdao_perfect.py
# -*- coding: utf-8 -*-
"""
读取 D:/datajson/data.json（JSON 数组或 NDJSON），对每条对象：
  - 添加 id（1 开始递增，默认字符串）
  - 将 'cot' 翻译为中文写入 'cot_trs'（保留 ```代码块``` 不翻译）
  - 将 'question' 翻译为中文写入 'question_trs'
流式写出到 D:/datajson/data_all.json，并将失败记录到 D:/datajson/data_all.errors.log

依赖：
  pip install requests ijson

环境变量（可选，优先使用）：
  YOUDAO_APP_KEY, YOUDAO_APP_SECRET
若未设置，将使用代码内的默认值（可改）。
"""

import json, os, re, time, uuid, hashlib, requests
from pathlib import Path
from typing import Iterable, Dict, Any, List, Optional

# ========= 基础路径 =========
INPUT_PATH  = Path(r"D:/data_1w/data_1w.json")
OUTPUT_PATH = Path(r"D:/data_1w/data_1k_trs.json")
ERROR_LOG_PATH = OUTPUT_PATH.with_suffix(".errors.log")

# ========= 有道配置 =========
YOUDAO_URL = "https://openapi.youdao.com/api"
APP_KEY    = os.getenv("YOUDAO_APP_KEY", "58bc15427fe8d848")
APP_SECRET = os.getenv("YOUDAO_APP_SECRET", "XRwy9pmPuPsNFJXBU4bdnTogCLIObxzO")
FROM_LANG  = "auto"
TO_LANG    = "zh-CHS"
targetnum    = 1000

# ========= 翻译与稳健性配置 =========
MAX_CHARS_PER_REQ = 1800     # 单次请求最大字符数（保守值，避免超长）
RETRIES            = 1        # 每片重试次数
RATE_LIMIT_SEC     = 0.08     # 每次请求后小憩，防止 QPS 过高
ID_AS_STRING       = True     # id 写为字符串；设为 False 则为数字
REQUIRE_CHINESE    = True     # 要求整段翻译后含中文
ON_ERROR           = "log_and_empty"
# 可选： "raise"（第一处失败即终止）
#       "log_and_empty"（记录日志，字段留空字符串）
#       "log_and_original"（记录日志，字段保留原文）

# ========= 工具：签名、分片、检测中文、代码块保护 =========
CODEBLOCK_SPLIT_RE = re.compile(r"(```.*?```)", flags=re.S)
CJK_RE             = re.compile(r"[\u4e00-\u9fff]")

def contains_chinese(s: str) -> bool:
    return bool(CJK_RE.search(s or ""))

def split_preserve_codeblocks(text: str) -> List[str]:
    return CODEBLOCK_SPLIT_RE.split(text or "")

def chunk_text(s: str, max_len: int = MAX_CHARS_PER_REQ) -> List[str]:
    if not s or len(s) <= max_len:
        return [s]
    chunks, cur, cur_len = [], [], 0
    for tok in re.split(r"(\s+)", s):
        tlen = len(tok)
        if cur_len + tlen > max_len and cur:
            chunks.append("".join(cur)); cur, cur_len = [tok], tlen
        else:
            cur.append(tok); cur_len += tlen
    if cur: chunks.append("".join(cur))
    return chunks

def _encrypt(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()

def _truncate(q: str) -> str:
    if q is None:
        q = ""
    return q if len(q) <= 20 else (q[:10] + str(len(q)) + q[-10:])

# ========= 有道调用（带重试与错误上下文） =========
def youdao_translate_text(text: str, session: requests.Session,
                          timeout: float = 15.0, retries: int = RETRIES) -> str:
    if not text:
        return text
    last_err: Optional[Exception] = None
    last_resp: Optional[str] = None

    for attempt in range(retries + 1):
        try:
            curtime = str(int(time.time()))
            salt    = str(uuid.uuid4())
            sign    = _encrypt(APP_KEY + _truncate(text) + salt + curtime + APP_SECRET)
            payload = {
                "q": text, "from": FROM_LANG, "to": TO_LANG,
                "appKey": APP_KEY, "salt": salt,
                "signType": "v3", "curtime": curtime, "sign": sign,
            }
            resp = session.post(
                YOUDAO_URL, data=payload,
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                timeout=timeout
            )
            last_resp = resp.text
            resp.raise_for_status()
            data = resp.json()
            code = str(data.get("errorCode"))
            if code == "0" and data.get("translation"):
                return "".join(data["translation"])
            # 参数错误类，没必要重试
            if code in {"101", "103", "108"}:
                raise RuntimeError(f"Youdao param/sign errorCode={code}, resp={data}")
            last_err = RuntimeError(f"Youdao nonzero errorCode={code}, resp={data}")
        except Exception as e:
            last_err = e
        # 退避
        if attempt < retries:
            time.sleep(RATE_LIMIT_SEC * (attempt + 1))
            continue
        break

    raise RuntimeError(f"Youdao 翻译失败。last_err={last_err}; last_resp={last_resp}")

def translate_preserve_codeblocks(text: str, session: requests.Session) -> str:
    if not text:
        return text
    parts = split_preserve_codeblocks(text)
    out: List[str] = []
    for i, seg in enumerate(parts):
        if i % 2 == 1 and seg.startswith("```"):
            out.append(seg)  # 代码块原样保留
            continue
        for piece in chunk_text(seg, MAX_CHARS_PER_REQ):
            if not piece or not piece.strip():
                out.append(piece)
                continue
            out.append(youdao_translate_text(piece, session))
            time.sleep(RATE_LIMIT_SEC)  # 简单限速
    return "".join(out)

# ========= I/O：识别数组/NDJSON，流式读写 =========
def detect_json_kind(path: Path) -> str:
    with path.open("r", encoding="utf-8") as f:
        while True:
            ch = f.read(1)
            if not ch: return "ndjson"
            if ch.isspace(): continue
            return "array" if ch == "[" else "ndjson"

def iter_objects(path: Path) -> Iterable[Dict[str, Any]]:
    kind = detect_json_kind(path)
    if kind == "array":
        try:
            import ijson
            with path.open("r", encoding="utf-8") as f:
                for item in ijson.items(f, "item"):
                    yield item if isinstance(item, dict) else {"_raw": item}
        except Exception:
            with path.open("r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, list):
                raise ValueError("输入不是 JSON 数组。")
            for item in data:
                yield item if isinstance(item, dict) else {"_raw": item}
    else:
        with path.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line: continue
                try:
                    obj = json.loads(line)
                except Exception:
                    continue
                yield obj if isinstance(obj, dict) else {"_raw": obj}

def write_json_array_stream(objs: Iterable[Dict[str, Any]], out_path: Path) -> int:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with out_path.open("w", encoding="utf-8") as f:
        f.write("[\n")
        first = True
        for obj in objs:
            if not first: f.write(",\n")
            json.dump(obj, f, ensure_ascii=False)
            first = False
            count += 1
        f.write("\n]\n")
    return count

# ========= 错误日志 =========
def log_error(msg: str):
    ERROR_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with ERROR_LOG_PATH.open("a", encoding="utf-8") as lf:
        lf.write(msg.rstrip() + "\n")

# ========= 主流程 =========
def main():
    if not INPUT_PATH.exists():
        raise FileNotFoundError(f"找不到输入文件: {INPUT_PATH}")

    # 简单校验 key/secret
    if not APP_KEY or not APP_SECRET:
        raise RuntimeError("缺少有道 APP_KEY/APP_SECRET，请设置环境变量或在脚本中填写。")

    # 清空上一轮错误日志
    if ERROR_LOG_PATH.exists():
        ERROR_LOG_PATH.unlink()

    def processed_iter():
        with requests.Session() as sess:
            success = 0  # 成功写入计数（用于重排 id）
            for idx, obj in enumerate(iter_objects(INPUT_PATH), start=1):
                # 保持原有：非 dict 包装为 dict
                if not isinstance(obj, dict):
                    obj = {"_raw": obj}

                # 获取对象标识符
                obj_id = obj.get("id", idx)

                # 读取源字段；任一缺失则跳过
                cot_src = "" if obj.get("cot") is None else str(obj.get("cot"))
                q_src = "" if obj.get("question") is None else str(obj.get("question"))
                if not cot_src.strip() or not q_src.strip():
                    log_error(f"skip[{obj_id}]: missing 'cot' or 'question'")
                    print(f"❌ [{obj_id}] 跳过: 缺少 'cot' 或 'question' 字段")
                    continue

                # 翻译；任一失败或结果为空/非中文（在 REQUIRE_CHINESE=True 时）都跳过
                try:
                    print(f"🔄 [{obj_id}] 正在翻译...")
                    cot_zh = translate_preserve_codeblocks(cot_src, sess)
                    q_zh = translate_preserve_codeblocks(q_src, sess)

                    if not cot_zh.strip() or not q_zh.strip():
                        log_error(f"skip[{obj_id}]: empty translated field (cot_trs/question_trs)")
                        print(f"❌ [{obj_id}] 跳过: 翻译结果为空")
                        continue

                    if REQUIRE_CHINESE:
                        if not contains_chinese(cot_zh):
                            raise RuntimeError("cot translated but no Chinese detected")
                        if not contains_chinese(q_zh):
                            raise RuntimeError("question translated but no Chinese detected")

                except Exception as e:
                    log_error(f"skip[{obj_id}]: translation error: {e}")
                    print(f"❌ [{obj_id}] 翻译失败: {e}")
                    continue  # 整条数据不输出

                # 生成输出对象：保留原字段 + 新增翻译；id 重新计数
                out = dict(obj)
                out["cot_trs"] = cot_zh
                out["question_trs"] = q_zh
                out["id"] = str(success + 1) if ID_AS_STRING else (success + 1)

                print(f"✅ [{obj_id}] 翻译成功")
                yield out
                success += 1

                # 满 1000 条即截止
                if success >= targetnum:
                    return

    total = write_json_array_stream(processed_iter(), OUTPUT_PATH)
    print(f"✅ 完成：写入 {total} 条到 {OUTPUT_PATH}")
    if ERROR_LOG_PATH.exists():
        print(f"⚠️ 部分条目翻译失败，详见日志：{ERROR_LOG_PATH}")


if __name__ == "__main__":
    main()
