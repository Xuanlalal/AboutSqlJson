# -*- coding: utf-8 -*-

import csv
import io
import json
import os
import re
import sys
from typing import List, Dict, Any, Optional

# === 配置：输入/输出路径（可按需修改） ===
INPUT_PATH = r"C:\Users\lenovo\Desktop\DuSQL\DuSQL\tables.txt"
OUTPUT_PATH = None  # 留空则自动生成同名 .json
LIMIT = None        # 例如只导出前 1000 条：设置为 1000

def read_text_with_fallback(path: str) -> str:
    """优先 utf-8-sig（兼容 BOM），再尝试 utf-8，最后 gbk；再兜底忽略错误。"""
    for enc in ("utf-8-sig", "utf-8", "gbk"):
        try:
            with open(path, "r", encoding=enc, errors="strict") as f:
                return f.read()
        except Exception:
            continue
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        return f.read()

def write_json(obj: Any, out_path: str):
    """写出带缩进与中文的 JSON。"""
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)

def looks_like_header(row: List[str]) -> bool:
    """简单判断 CSV 第一行是否像表头：都非空、包含字母/中文/下划线，且列名相对唯一。"""
    if not row or any(cell.strip() == "" for cell in row):
        return False
    uniq = len(set(row)) == len(row)
    alpha_like = all(bool(re.search(r"[A-Za-z_\u4e00-\u9fa5]", c)) for c in row)
    return uniq and alpha_like

def try_parse_json_whole(text: str) -> Optional[Any]:
    try:
        return json.loads(text)
    except Exception:
        return None

def try_parse_jsonl(lines: List[str], limit: Optional[int] = None) -> Optional[List[Any]]:
    """尝试按 JSONL 解析：非空行中至少 60% 能成功解析才视为 JSONL。"""
    objs = []
    ok = 0
    for ln in lines:
        s = ln.strip()
        if not s:
            continue
        try:
            obj = json.loads(s)
            objs.append(obj)
            ok += 1
        except Exception:
            pass
        if limit and len(objs) >= limit:
            break
    total_nonempty = sum(1 for ln in lines if ln.strip())
    if total_nonempty == 0:
        return None
    return objs if ok / total_nonempty >= 0.6 else None

def sniff_delimiter(sample: str) -> Optional[str]:
    """嗅探常见分隔符。"""
    candidates = [",", "\t", ";", "|"]
    counts = {c: sample.count(c) for c in candidates}
    best = max(counts, key=counts.get)
    return best if counts[best] > 0 else None

def parse_csv_like(text: str, sep: Optional[str], limit: Optional[int] = None) -> Optional[List[Dict[str, Any]]]:
    """解析 CSV/TSV/常见分隔文件；无表头则自动生成 col1,col2,..."""
    lines = [ln for ln in text.splitlines() if ln.strip() != ""]
    if not lines:
        return []
    sample = "\n".join(lines[:10])
    delimiter = sep or sniff_delimiter(sample)
    if not delimiter:
        return None
    reader = csv.reader(io.StringIO("\n".join(lines)), delimiter=delimiter)
    rows = list(reader)
    if not rows:
        return []
    if looks_like_header(rows[0]):
        header = rows[0]
        data_rows = rows[1:]
    else:
        max_len = max(len(r) for r in rows)
        header = [f"col{i+1}" for i in range(max_len)]
        data_rows = rows
    out = []
    for r in data_rows:
        d = {header[i]: (r[i] if i < len(r) else None) for i in range(len(header))}
        out.append(d)
        if limit and len(out) >= limit:
            break
    return out

def parse_kv_lines(lines: List[str], kv_sep: Optional[str], pair_sep: Optional[str], limit: Optional[int] = None) -> Optional[List[Dict[str, Any]]]:
    """
    解析“键值对行”：
      一行内多个键值对：k=v,k2=v2  或  k:v; k2:v2  或  k 1 b 2
    自动识别键值分隔符(:,=)与对分隔符(,;|\t|空格)；非空行解析成功率≥60% 才视为该模式。
    """
    kv_candidates = [":", "="] if not kv_sep else [kv_sep]
    pair_candidates = [",", ";", "\t", "|", " "] if not pair_sep else [pair_sep]
    parsed = []
    ok = 0
    total = 0
    for ln in lines:
        s = ln.strip()
        if not s:
            continue
        total += 1
        d = {}
        chosen_pair = None
        for c in pair_candidates:
            if c in s:
                chosen_pair = c
                break
        parts = s.split(chosen_pair) if chosen_pair else [s]
        for part in parts:
            part = part.strip()
            if not part:
                continue
            chosen_kv = None
            for k in kv_candidates:
                if k in part:
                    chosen_kv = k
                    break
            if not chosen_kv:
                pieces = part.split()
                if len(pieces) == 2:
                    d[pieces[0]] = pieces[1]
            else:
                k, v = part.split(chosen_kv, 1)
                d[k.strip()] = v.strip()
        if d:
            parsed.append(d)
            ok += 1
            if limit and len(parsed) >= limit:
                break
    if total == 0:
        return None
    return parsed if ok / total >= 0.6 else None

def lines_to_array(lines: List[str], limit: Optional[int] = None) -> List[str]:
    """兜底：把每一行作为一个字符串元素。"""
    arr = [ln.rstrip("\n") for ln in lines if ln.strip() != ""]
    if limit:
        arr = arr[:limit]
    return arr

def auto_convert(text: str, limit: Optional[int]) -> Any:
    """自动识别格式并转换。"""
    # 1) 整体 JSON
    whole = try_parse_json_whole(text)
    if whole is not None:
        if isinstance(whole, list) and limit is not None:
            return whole[:limit]
        return whole

    lines = text.splitlines()

    # 2) JSON Lines
    jsonl = try_parse_jsonl(lines, limit=limit)
    if jsonl is not None and len(jsonl) > 0:
        return jsonl

    # 3) CSV/TSV/常见分隔
    csv_like = parse_csv_like(text, sep=None, limit=limit)
    if csv_like is not None and len(csv_like) > 0:
        return csv_like

    # 4) KV 行
    kv = parse_kv_lines(lines, kv_sep=None, pair_sep=None, limit=limit)
    if kv is not None and len(kv) > 0:
        return kv

    # 5) 兜底：逐行数组
    return lines_to_array(lines, limit=limit)

def convert_file(in_path: str, out_path: Optional[str] = None, limit: Optional[int] = None):
    """主转换流程。"""
    if not os.path.exists(in_path):
        raise FileNotFoundError(f"找不到输入文件: {in_path}")
    text = read_text_with_fallback(in_path)
    if out_path is None:
        base, _ = os.path.splitext(in_path)
        out_path = base + ".json"
    obj = auto_convert(text, limit)
    write_json(obj, out_path)
    print(f"✅ 已输出: {out_path}（记录数预览：{len(obj) if isinstance(obj, list) else '1个对象'}）")

if __name__ == "__main__":
    try:
        convert_file(INPUT_PATH, OUTPUT_PATH, LIMIT)
    except Exception as e:
        print(f"❌ 发生错误：{e}", file=sys.stderr)
        sys.exit(1)
