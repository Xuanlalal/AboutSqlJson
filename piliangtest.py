# -*- coding: utf-8 -*-
"""
将原 tojson 脚本中的有道逐条翻译，替换为“批量翻译(piliangfanyi)”调用，
但**不改变原有业务逻辑**：
  - 读取 JSON 数组/NDJSON
  - 对每条对象同时处理 `cot` 与 `question`
  - 保护 ```code blocks``` 不翻译
  - 要求两者翻译都成功且非空（且可选要求含中文）才写入新 JSON
  - 输出计数从 1 重新编号，满 targetnum(默认 1000) 即截止
  - 失败项写入 .errors.log

批量翻译实现要点：
  - 允许一次请求携带多个字符串（q 为数组）
  - 签名：sign = sha256(appKey + truncate(''.join(qArray)) + salt + curtime + appSecret)
  - URL 使用 v2 批量接口：https://openapi.youdao.com/v2/api

提示：若你希望继续使用 v3(/api) 也可兼容，但此处严格按“piliangfanyi 模板”走。
"""

import json, os, re, time, uuid, hashlib, requests
from pathlib import Path
from typing import Iterable, Dict, Any, List, Optional, Tuple

# ========= 基础路径（与原 tojson 保持一致，可自行修改） =========
INPUT_PATH  = Path(r"D:/data_1w/data_1w.json")
OUTPUT_PATH = Path(r"D:/data_1w/data_1k_trstest.json")
ERROR_LOG_PATH = OUTPUT_PATH.with_suffix(".errors.log")

# ========= 批量翻译(piliangfanyi)配置 =========
YOUDAO_URL = "https://openapi.youdao.com/v2/api"  # 批量接口
APP_KEY    = os.getenv("YOUDAO_APP_KEY", "58bc15427fe8d848")
APP_SECRET = os.getenv("YOUDAO_APP_SECRET", "XRwy9pmPuPsNFJXBU4bdnTogCLIObxzO")
FROM_LANG  = "auto"
TO_LANG    = "zh-CHS"

# ========= 逻辑与稳健性配置（保持原意） =========
MAX_CHARS_PER_REQ = 1800   # 单段最大字符数（翻译前的自然段，尽量保守）
RATE_LIMIT_SEC     = 0.08   # 简单限速
RETRIES            = 1      # 请求失败重试次数
ID_AS_STRING       = True   # 输出 id 为字符串
REQUIRE_CHINESE    = True   # 译文需包含中文
TARGET_NUM         = 10   # 满 1000 条即截止

# ========= 工具：签名、截断、中文检测、代码块处理 =========
CODEBLOCK_SPLIT_RE = re.compile(r"(```.*?```)", flags=re.S)
CJK_RE             = re.compile(r"[\u4e00-\u9fff]")


def contains_chinese(s: str) -> bool:
    return bool(CJK_RE.search(s or ""))


def split_preserve_codeblocks(text: str) -> List[str]:
    """将文本按 ```code block``` 切分，奇数段(1,3,5,...)是代码块，原样保留。"""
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
    if cur:
        chunks.append("".join(cur))
    return chunks


def _sha256(s: str) -> str:
    h = hashlib.sha256(); h.update(s.encode("utf-8")); return h.hexdigest()


def _truncate(q: str) -> str:
    if q is None:
        q = ""
    return q if len(q) <= 20 else (q[:10] + str(len(q)) + q[-10:])


# ========= 批量翻译核心 =========
BATCH_ELEMS = 20  # 一次请求最多携带的段数（可按需调整）


def piliangfanyi_translate_batch(session: requests.Session, pieces: List[str],
                                 timeout: float = 15.0, retries: int = RETRIES) -> List[str]:
    """对 pieces 批量翻译，返回等长译文列表。失败会抛出异常。"""
    if not pieces:
        return []

    # 构造签名（注意 qArray 需要拼接后 truncate）
    curtime = str(int(time.time()))
    salt    = str(uuid.uuid4())
    sign    = _sha256(APP_KEY + _truncate("".join(pieces)) + salt + curtime + APP_SECRET)

    payload = {
        "q": pieces,
        "from": FROM_LANG,
        "to": TO_LANG,
        "signType": "v3",
        "curtime": curtime,
        "appKey": APP_KEY,
        "salt": salt,
        # 可选："vocabId": "",
    }

    last_err: Optional[Exception] = None
    last_resp_text: Optional[str] = None

    for attempt in range(retries + 1):
        try:
            resp = session.post(
                YOUDAO_URL,
                data={**payload, "sign": sign},
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                timeout=timeout,
            )
            last_resp_text = resp.text
            resp.raise_for_status()
            data = resp.json()
            code = str(data.get("errorCode"))
            if code == "0" and isinstance(data.get("translation"), list):
                return list(map(str, data["translation"]))
            # 对参数/签名类错误不做重试
            if code in {"101", "103", "108"}:
                raise RuntimeError(f"Youdao param/sign errorCode={code}, resp={data}")
            last_err = RuntimeError(f"Youdao nonzero errorCode={code}, resp={data}")
        except Exception as e:
            last_err = e
        if attempt < retries:
            time.sleep(RATE_LIMIT_SEC * (attempt + 1))
            continue
        break

    raise RuntimeError(f"批量翻译失败: last_err={last_err}; last_resp={last_resp_text}")


def translate_one_text_preserving_codeblocks(text: str, session: requests.Session) -> str:
    """对单条文本进行分段→分片→批量调用→还原。代码块不翻译。"""
    if not text:
        return text

    parts = split_preserve_codeblocks(text)
    # 需要翻译的自然段切成小片，汇总到队列
    translate_queue: List[str] = []
    # 映射：每个需翻译段在 translate_queue 中的 (start, count)
    mapping: List[Optional[Tuple[int, int]]] = []

    for i, seg in enumerate(parts):
        if i % 2 == 1 and seg.startswith("```"):
            mapping.append(None)  # 代码块
        else:
            pieces = chunk_text(seg or "", MAX_CHARS_PER_REQ)
            mapping.append((len(translate_queue), len(pieces)))
            translate_queue.extend(pieces)

    # 批量发请求（分多批，每批 BATCH_ELEMS 条）
    translated_queue: List[str] = []
    j = 0
    while j < len(translate_queue):
        batch = translate_queue[j:j + BATCH_ELEMS]
        if any(p.strip() for p in batch):
            translated = piliangfanyi_translate_batch(session, batch)
        else:
            translated = batch[:]  # 全空白就原样
        translated_queue.extend(translated)
        j += BATCH_ELEMS
        time.sleep(RATE_LIMIT_SEC)

    # 还原为完整文本
    out_parts: List[str] = []
    k = 0
    for i, seg in enumerate(parts):
        m = mapping[i]
        if m is None:  # 代码块
            out_parts.append(seg)
        else:
            start, count = m
            # 取回对应片段
            sub = translated_queue[start:start + count]
            out_parts.append("".join(sub))
    return "".join(out_parts)


# ========= I/O：识别数组/NDJSON，流式处理 =========

def detect_json_kind(path: Path) -> str:
    with path.open("r", encoding="utf-8") as f:
        while True:
            ch = f.read(1)
            if not ch:
                return "ndjson"
            if ch.isspace():
                continue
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
                if not line:
                    continue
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
            if not first:
                f.write(",\n")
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


# ========= 主流程（保持原逻辑） =========

def main():
    if not INPUT_PATH.exists():
        raise FileNotFoundError(f"找不到输入文件: {INPUT_PATH}")

    if not APP_KEY or not APP_SECRET:
        raise RuntimeError("缺少有道 APP_KEY/APP_SECRET，请设置环境变量或在脚本中填写。")

    # 清空旧日志
    if ERROR_LOG_PATH.exists():
        ERROR_LOG_PATH.unlink()

    def processed_iter():
        with requests.Session() as sess:
            success = 0
            for idx, obj in enumerate(iter_objects(INPUT_PATH), start=1):
                if not isinstance(obj, dict):
                    obj = {"_raw": obj}

                obj_id = obj.get("id", idx)

                cot_src = "" if obj.get("cot") is None else str(obj.get("cot"))
                q_src   = "" if obj.get("question") is None else str(obj.get("question"))
                if not cot_src.strip() or not q_src.strip():
                    log_error(f"skip[{obj_id}]: missing 'cot' or 'question'")
                    print(f"❌ [{obj_id}] 跳过: 缺少 'cot' 或 'question' 字段")
                    continue

                try:
                    print(f"🔄 [{obj_id}] 批量翻译中…")
                    cot_zh = translate_one_text_preserving_codeblocks(cot_src, sess)
                    q_zh   = translate_one_text_preserving_codeblocks(q_src,   sess)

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
                    continue  # 整条不输出

                out = dict(obj)
                out["cot_trs"] = cot_zh
                out["question_trs"] = q_zh
                out["id"] = str(success + 1) if ID_AS_STRING else (success + 1)

                print(f"✅ [{obj_id}] 翻译成功")
                yield out
                success += 1

                if success >= TARGET_NUM:
                    return

    total = write_json_array_stream(processed_iter(), OUTPUT_PATH)
    print(f"✅ 完成：写入 {total} 条到 {OUTPUT_PATH}")
    if ERROR_LOG_PATH.exists():
        print(f"⚠️ 部分条目翻译失败，详见日志：{ERROR_LOG_PATH}")


if __name__ == "__main__":
    main()
