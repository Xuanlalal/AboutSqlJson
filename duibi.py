 # 读取D:\AboutSqlJson\data_1h_trs.json数组中的第一个对象中的cot属性、cot_trs属性
import json
file_path = r'D:/AboutSqlJson/data_1h_trs.json'
with open(file_path, 'r', encoding='utf-8') as f:
     data = json.load(f)
     # 检查数据是否为空且包含预期结构
     if data and len(data) > 0 and 'cot' in data[0] and 'cot_trs' in data[0]:
         print("===============cot======================")
         print(data[0]['cot'])
         print("===============cot_trs======================")
         print(data[0]['cot_trs'])
         print("===============question======================")
         print(data[0]['question'])
         print("===============question_trs======================")
         print(data[0]['question_trs'])


