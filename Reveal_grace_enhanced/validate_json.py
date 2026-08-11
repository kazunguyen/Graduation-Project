import json
import sys

file_path = '/mnt/c/MY-FILES/LAB-THAY-THO/Graduation-Project/Reveal_grace_enhanced/optimize_prompt_dspy.ipynb'

try:
    with open(file_path, 'r', encoding='utf-8') as f:
        content = f.read()
    json.loads(content)
    print('JSON OK')
except json.JSONDecodeError as e:
    print(f'JSONDecodeError at line {e.lineno}, column {e.colno}: {e.msg}')
    lines = content.split('\n')
    start = max(0, e.lineno - 5)
    end = min(len(lines), e.lineno + 5)
    for i in range(start, end):
        print(f"{i+1:4d}: {lines[i]}")
    print("---")
except Exception as e:
    print(f'Error: {e}')
