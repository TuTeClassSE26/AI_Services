import re
import json

path = 'data/seed_rubrics/12/math/c1_b1.json'
with open(path, 'r', encoding='utf-8') as f:
    text = f.read()

# Fix raw markdown/latex backslashes in JSON
# Replace \ that is not valid json escape (\", \\, \/, \b, \f, \n, \r, \t, \uXXXX)
def clean_json_escapes(raw: str) -> str:
    # Match strings inside json
    # A safe approach is regex replacing backslashes not followed by valid escape chars
    pattern = r'\\(?![\\"/bfnrtu]|u[0-9a-fA-F]{4})'
    return re.sub(pattern, r'\\\\', raw)

cleaned = clean_json_escapes(text)

try:
    data = json.loads(cleaned)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print("SUCCESS: JSON is valid and reformatted cleanly!")
except Exception as e:
    print(f"FAILED: {e}")
