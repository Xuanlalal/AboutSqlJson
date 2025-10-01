import json
import requests
from concurrent.futures import ThreadPoolExecutor, as_completed
from multiprocessing import Process, Queue

def query_vllm_chat(messages, api_url="http://localhost:8000/v1/chat/completions"):
    payload = {"messages": messages, "temperature": 0.4, "top_p": 0.95, "max_tokens": 2048}
    headers = {"Content-Type": "application/json"}
    try:
        response = requests.post(api_url, headers=headers, data=json.dumps(payload), timeout=300)
        if response.status_code == 200:
            data = response.json()
            return data["choices"][0]["message"]["content"]
        else:
            return f"Error {response.status_code}: {response.text}"
    except Exception as e:
        return f"Exception: {str(e)}"

def producer(msgs_list, queue: Queue, max_workers=35):
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_to_item = {executor.submit(query_vllm_chat, item['msgs']): item for item in msgs_list}
        for future in as_completed(future_to_item):
            item = future_to_item[future]
            try:
                result = future.result()
                result = result.split('</think>')[-1]
            except Exception as e:
                result = f"Exception: {str(e)}"
            queue.put({'id': item['id'], 'question': item['question'], 'answer': item['answer'], 'result': result})
    queue.put(None)  # 结束标志

def consumer(queue: Queue, output_file, prepareDataLen):
    with open(output_file, 'a', encoding='utf-8') as f:
        while True:
            item = queue.get()
            if item is None:
                break
            print(f"Processed {item['id']}: {item}")
            print(f'Processed {item["id"]}: {prepareDataLen}')
            f.write(json.dumps(item, ensure_ascii=False) + '\n')
            f.flush()

# 其余部分保持不变
def getPromot(question: str, answer: str):
    message = f'''
请根据“问题”和“答案”生成一个清晰、按步骤的推理过程，要求逐步解释答案是如何得到的，语言简洁、每一步都有逻辑连接并（可选）包含对结果的简单检验。输出必须严格遵循下面格式。
格式：
问题：{question}
答案：{answer}
推理过程：
1. （第一步）...
2. （第二步）...
...
n. （结论/检验）...

示例 1：
问题：'1945 年上映的电影指的是 movie_release_year = 1945;列出 1945 年上映的电影名称。按电影受欢迎程度降序排列列表。'
答案：'SELECT movie_title FROM movies WHERE movie_release_year = 1945 ORDER BY movie_popularity DESC;'
推理过程：
1. 理解问题：
- 问题要求提供片名最长的电影名称及其上映年份。
- “最长的电影名称”指的是 `movie_title` 列的最大长度。
- “上映时间”指的是 `movie_release_year` 列。

2. 确定相关表：
- `movies` 表包含 `movie_title` 和 `movie_release_year` 列，它们与问题直接相关。

3. 确定所需的 SQL 函数：
- 要查找最长的电影名称，我们需要使用 `LENGTH()` 函数计算 `movie_title` 列的长度。
- 要获取片名最长的电影，我们需要使用 `ORDER BY LENGTH(movie_title) DESC` 语句，按 `movie_title` 的长度降序排列行。
- 要仅检索最长的片名，我们使用 `LIMIT 1`。

4. 构建查询：
- 选择 `movie_title` 和 `movie_release_year` 列。
- 使用 `ORDER BY LENGTH(movie_title) DESC` 语句，按片名长度降序排序。
- 使用 `LIMIT 1` 语句，仅获取最前面的结果。

5. 编写 SQL 查询：
- 该查询应检索片名最长的电影的片名和上映年份。

现在请按上述格式为下面的输入生成推理过程：
问题：<在这里填入问题>
答案：<在这里填入答案>
推理过程：
'''
    return message


if __name__ == "__main__":
    # 这里假设 msgs_list 已经准备好
    writeFile = '/mnt/datasets/Yangyang/shenjie/vpt/VisualPerceptionToken/beiDaHuang/output2.jsonl'
    with open('/mnt/datasets/Yangyang/shenjie/vpt/VisualPerceptionToken/beiDaHuang/prepareData.json') as f:
        data = json.load(f)
    try:
        with open(writeFile) as f:
            outputData = [json.loads(line) for line in f]
            start = sorted(outputData, key=lambda x: x['id'])[-1]['id'] + 1
    except Exception as e:
            start = 3000 

    prepareDataLen = len(data)

    msgs_list = []
    for index, item in enumerate(data, start=start):
        question = item['question']
        answer = item['query']
        theItem = {
            "id": index,
            "question": question,
            "answer": answer,
            'msgs': [
                {"role": "user", "content": f"{getPromot(question, answer)}"}
            ]
        }
        msgs_list.append(theItem)

    q = Queue()
    p1 = Process(target=producer, args=(msgs_list, q))
    p2 = Process(target=consumer, args=(q, writeFile, prepareDataLen))
    p1.start()
    p2.start()
    p1.join()
    p2.join()