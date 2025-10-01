import json
from pathlib import Path

def keep_question_and_sql(input_path: str, output_path: str) -> None:
    in_path = Path(input_path)
    out_path = Path(output_path)

    with in_path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, list):
        raise ValueError("输入文件的顶层结构必须是 JSON 数组。")

    # 仅保留 question / sql；若不存在则用空字符串占位
    trimmed = [
        {"input_seq": obj.get("question", ""), "output_seq": obj.get("sql", "")}
        for obj in data if isinstance(obj, dict)
    ]

    with out_path.open("w", encoding="utf-8", newline="\n") as f:
        json.dump(trimmed, f, ensure_ascii=False, indent=2)

    print(f"完成：输入 {len(data)} 条，输出 {len(trimmed)} 条。保存至：{out_path}")

if __name__ == "__main__":
    keep_question_and_sql(
        "D:/data_1w/data_1w.json",
        "D:/data_1w/data_1w_only_q_sql.json"
    )
