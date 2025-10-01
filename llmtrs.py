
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
请将“问题”进行翻译。“问题”中关键字不翻译。
示例 1：
问题：'To translate the natural language question into an executable SQLite query, we need to identify the key components of the question and map them to the database schema. Here’s a step-by-step breakdown:

1. **Identify the required tables**: 
   - `posts`: Contains the posts made by users.
   - `users`: Contains user information, including usernames.
   - `sentiments`: Contains sentiment information, including sentiment names.

2. **Identify the conditions**:
   - Users who have made more than 5 posts with a positive sentiment.
   - Positive sentiment is indicated by the `sentiment_name` in the `sentiments` table being 'positive'.

3. **Select the required columns**:
   - `username` from the `users` table.
   - The count of posts (`COUNT(p.post_id)`) as `total_posts`.

4. **Join the necessary tables**:
   - Join `posts` and `sentiments` using the `sentiment_id`.
   - Join `users` and `posts` using the `user_id`.

5. **Apply the conditions**:
   - Filter posts with a positive sentiment (`s.sentiment_name = 'positive'`).
   - Group the results by `user_id` and `username`, and count the number of posts per user.

6. **Filter users with more than 5 positive posts** using `HAVING COUNT(p.post_id) > 5`.

7. **Order the results** by the total number of positive posts in descending order.

Here is the SQL query that meets the requirements:

```sql
SELECT u.username, COUNT(p.post_id) AS total_posts
FROM posts p
JOIN sentiments s ON p.sentiment_id = s.sentiment_id
JOIN users u ON p.user_id = u.user_id
WHERE s.sentiment_name = 'positive'
GROUP BY u.user_id, u.username
HAVING COUNT(p.post_id) > 5
ORDER BY total_posts DESC;
```

This query retrieves the usernames of users who have more than 5 posts with a positive sentiment and returns the total number of such posts, ordered from highest to lowest.'
应该翻译为：'要将自然语言问题转换为可执行的SQLite查询，我们需要识别问题的关键组件并将它们映射到数据库模式。下面是一步一步的细分：

1. **确定所需表格**：
—“posts”：包含用户发布的帖子。
—“users”：包含用户信息，包括用户名。
—“emotions”：包含情绪信息，包括情绪名称。

2. **确定条件**：
-发表正面评论5条以上的用户。
-“emotions”表中的“sentiment_name”为“Positive”表示积极情绪。

3. **选择所需列**：
-“users”表中的“username”。
-帖子的计数（‘ count (p.p post_id) ‘）为’ total_posts ’。

4. **加入必要的表**：
-使用‘ sentiment_id ’加入‘ posts ’和‘ sentiments ’。
-使用‘ user_id ’连接‘ users ’和‘ posts ’。

5. **适用条件**：
-过滤具有积极情绪的帖子。Sentiment_name = 'positive')。
-按‘ user_id ’和‘ username ’分组结果，并计算每个用户的帖子数量。

6. **使用‘ HAVING COUNT(p.) ’过滤正面帖子超过5个的用户**。Post_id) > 5 '。

7. **将结果**按正面帖子总数降序排列。

下面是满足要求的SQL查询：```sql
SELECT u.username, COUNT(p.post_id) AS total_posts
FROM posts p
JOIN sentiments s ON p.sentiment_id = s.sentiment_id
JOIN users u ON p.user_id = u.user_id
WHERE s.sentiment_name = 'positive'
GROUP BY u.user_id, u.username
HAVING COUNT(p.post_id) > 5
ORDER BY total_posts DESC;
```

该查询检索拥有超过5篇正面文章的用户的用户名，并返回此类文章的总数，按从高到低排序。'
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