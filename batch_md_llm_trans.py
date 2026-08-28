import os
import re
import time
import requests

# ====================== 【只修改这里】配置区 ======================
API_KEY = "sk-XXXX"
MODEL = "deepseek-v4-flash"
# Kimi: https://api.moonshot.cn/v1/chat/completions
# DeepSeek: https://api.deepseek.com/v1/chat/completions
# 通义千问兼容模式: https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions
# 智谱GLM: https://open.bigmodel.cn/api/paas/v4/chat/completions
# 积算平台 OpenAI兼容：https://api.icompify.com/v1/chat/completions
API_URL = "https://api.icompify.com/v1/chat/completions"

INPUT_DIR = "./en_docs2"
OUTPUT_DIR = "./output_zh"
MAX_FILE_SIZE = 80 * 1024     # 80KB上限
REQUEST_INTERVAL = 2.0        # 请求间隔，防429
TIMEOUT = 120
# ==============================================================

code_block_store = []
CODE_BLOCK_PLACEHOLDER_TPL = "|||CODE_BLOCK_{idx}|||"

def extract_code_blocks(md_text: str):
    global code_block_store
    code_block_store.clear()
    pattern = re.compile(r"```[\s\S]*?```", re.MULTILINE)

    def replacer(match):
        code_block_store.append(match.group(0))
        idx = len(code_block_store) - 1
        return CODE_BLOCK_PLACEHOLDER_TPL.format(idx=idx)
    return pattern.sub(replacer, md_text)

def restore_code_blocks(translated_text: str):
    for idx, code in enumerate(code_block_store):
        ph = CODE_BLOCK_PLACEHOLDER_TPL.format(idx=idx)
        translated_text = translated_text.replace(ph, code)
    return translated_text

def translate_markdown(text_no_code: str) -> str:
    system_prompt = """你是专业技术文档翻译。输入是Markdown文本，执行英译中翻译。
严格规则：
1. 只翻译自然语言正文；Markdown语法全部原样保留：#标题、-列表、>引用、|表格、[链接](url)。
2. 遇到占位标记 |||CODE_BLOCK_xxx||| 直接原样保留，不要改动。
3. URL、函数名、变量名、配置标识符不翻译。
4. 输出只返回翻译完成后的Markdown内容，不要前言、总结、解释、多余输出。
5. 技术名词采用国内IT行业通用标准译法。
"""
    headers = {
        "Authorization": f"Bearer {API_KEY}",
        "Content-Type": "application/json"
    }
    payload = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": text_no_code}
        ],
        "temperature": 0.1
    }
    resp = requests.post(API_URL, json=payload, headers=headers, timeout=TIMEOUT)
    resp.raise_for_status()
    ret_json = resp.json()
    return ret_json["choices"][0]["message"]["content"]

def process_one_md(filepath: str):
    fsize = os.path.getsize(filepath)
    if fsize > MAX_FILE_SIZE:
        print(f"[SKIP] {filepath} 超过70KB，跳过")
        return False

    with open(filepath, "r", encoding="utf-8") as f:
        raw_md = f.read()

    md_with_placeholder = extract_code_blocks(raw_md)
    translated_part = translate_markdown(md_with_placeholder)
    final_md = restore_code_blocks(translated_part)

    rel_path = os.path.relpath(filepath, INPUT_DIR)
    out_path = os.path.join(OUTPUT_DIR, rel_path)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(final_md)
    print(f"[OK] {filepath} -> {out_path}")
    return True

def batch_run():
    os.makedirs(INPUT_DIR, exist_ok=True)
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    success = 0
    skip = 0
    fail = 0
    for root, _, files in os.walk(INPUT_DIR):
        for name in files:
            if not name.lower().endswith(".md"):
                continue
            fullpath = os.path.join(root, name)
            try:
                ok = process_one_md(fullpath)
                if ok:
                    success +=1
                else:
                    skip +=1
            except Exception as e:
                print(f"[ERROR] {fullpath} 处理失败：{str(e)}")
                fail +=1
            time.sleep(REQUEST_INTERVAL)
    print(f"\n===== 处理汇总 =====")
    print(f"成功:{success} 跳过:{skip} 失败:{fail}")

if __name__ == "__main__":
    batch_run()
