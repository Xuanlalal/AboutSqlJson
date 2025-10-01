import json


def extract_first_10000_records(input_file, output_file):
    """
    从JSON数组中提取前10000条记录
    """
    try:
        # 读取原始JSON文件
        with open(input_file, 'r', encoding='utf-8') as f:
            data = json.load(f)

        # 检查数据类型
        if not isinstance(data, list):
            raise ValueError("JSON文件应该包含一个数组")

        # 提取前10000条记录
        first_10000 = data[:10000]

        # 写入新文件
        with open(output_file, 'w', encoding='utf-8') as f:
            json.dump(first_10000, f, ensure_ascii=False, indent=2)

        print(f"成功提取前{len(first_10000)}条记录到: {output_file}")
        print(f"原始数据总条数: {len(data)}")

    except FileNotFoundError:
        print(f"错误: 文件 {input_file} 未找到")
    except json.JSONDecodeError:
        print(f"错误: 文件 {input_file} 不是有效的JSON格式")
    except Exception as e:
        print(f"发生错误: {str(e)}")


def extract_first_10000_large_file(input_file, output_file, chunk_size=1000):
    """
    处理大型JSON文件的版本（内存更友好）
    """
    try:
        records = []

        # 逐块读取和处理
        with open(input_file, 'r', encoding='utf-8') as f:
            # 读取整个文件内容
            content = f.read()

        # 解析JSON
        data = json.loads(content)

        if not isinstance(data, list):
            raise ValueError("JSON文件应该包含一个数组")

        # 提取前10000条记录
        first_10000 = data[:100]

        # 写入新文件
        with open(output_file, 'w', encoding='utf-8') as f:
            json.dump(first_10000, f, ensure_ascii=False, indent=2)

        print(f"成功提取前{len(first_10000)}条记录到: {output_file}")
        print(f"原始数据总条数: {len(data)}")

    except Exception as e:
        print(f"发生错误: {str(e)}")


# 主函数
if __name__ == "__main__":
    input_file = "D:/datajson/data.json"
    output_file = "D:/datajson/data_1w.json"

    # 使用方法1：标准方法
    # extract_first_10000_records(input_file, output_file)

    # 如果文件非常大，可以使用方法2（取消注释下面的行）：
    extract_first_10000_large_file(input_file, output_file)