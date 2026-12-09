import gradio as gr
import re
import os
import subprocess
import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv
import google.generativeai as genai
import toml

load_dotenv()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")

try:
    with open("config.toml", "rb") as f:
        brain_config = toml.load(f)
        AI_NAME = brain_config["brain"]["name"]
        AI_MODEL = brain_config["brain"]["model"]
        SYSTEM_PROMPT = brain_config["brain"]["system_prompt"]
except Exception as e:
    AI_NAME = "Sea-AI"
    AI_MODEL = "gemini-1.5-flash"
    SYSTEM_PROMPT = "You are Sea-AI. Use [WRITE_FILE: file | code] to build."

if GEMINI_API_KEY:
    genai.configure(api_key=GEMINI_API_KEY)

def web_search(query):
    try:
        url = "https://html.duckduckgo.com/html/"
        res = requests.post(url, headers={'User-Agent': 'Mozilla/5.0'}, data={'q': query}, timeout=15)
        soup = BeautifulSoup(res.text, 'html.parser')
        results = []
        for r in soup.find_all('div', class_='result'):
            a_tag = r.find('a', class_='result__a')
            snippet_tag = r.find('a', class_='result__snippet')
            if a_tag and snippet_tag:
                results.append(f"{a_tag.get_text()}: {snippet_tag.get_text()}")
        return "\n".join(results) if results else "No results found."
    except Exception as e:
        return f"Search Error: {e}"

def write_file(filepath, content):
    try:
        content = content.strip()
        if content.startswith("```") and content.endswith("```"):
            content = content[3:-3]
        content = content.replace('\\n', '\n').replace('\\"', '"')
        dir_name = os.path.dirname(filepath)
        if dir_name: os.makedirs(dir_name, exist_ok=True)
        with open(filepath, "w") as f: f.write(content)
        return f"File '{filepath}' created successfully."
    except Exception as e: return f"Failed: {e}"

2wdef run_command(command):
    try:
        res = subprocess.run(command, shell=True, capture_output=True, text=True, timeout=25)
        return f"Output:\n{res.stdout}\nErrors:\n{res.stderr}"
    except Exception as e: return f"Failed: {e}"

def chat_function(message, history):
    if not GEMINI_API_KEY:
        return "ERROR: Missing GEMINI_API_KEY on Render."

    model = genai.GenerativeModel(AI_MODEL, system_instruction=SYSTEM_PROMPT)

    formatted_history = []
    for msg in history:
        role = "user" if msg["role"] == "user" else "model"
        formatted_history.append({"role": role, "parts": [msg["content"]]})

    try:
        chat = model.start_chat(history=formatted_history)
        for step in range(5):
            response_obj = chat.send_message(message, request_options={"timeout": 30})
            response = response_obj.text

            if "[SEARCH:" in response:
                q = re.search(r'\[SEARCH:\s*(.*?)\]', response, re.DOTALL).group(1).strip()
                message = f"[SEARCH RESULT]:\n{web_search(q)}\nAnalyze this and continue."
                continue
            elif "[WRITE_FILE:" in response:
                m = re.search(r'\[WRITE_FILE:\s*(.*?)\s*\|\s*(.*?)(?:```|\])$', response, re.DOTALL)
                if m:
                    filepath = m.group(1).strip()
                    content = re.sub(r'^```[a-zA-Z]*\n', '', m.group(2).strip())
                    content = re.sub(r'\n```$', '', content)
                    message = f"[WRITE RESULT]: {write_file(filepath, content)}. Analyze and continue."
                    continue
            elif "[RUN_CMD:" in response:
                c = re.search(r'\[RUN_CMD:\s*(.*?)\]', response, re.DOTALL).group(1).strip()
                message = f"[CMD RESULT]:\n{run_command(c)}\nAnalyze this. Fix errors if any, then continue."
                continue

            return response

    except Exception as e:
        return f"AI ERROR: {str(e)}"

with gr.Blocks(title=AI_NAME) as app:
    gr.Markdown(f"# 🦑 {AI_NAME}: Autonomous Builder")
    gr.Markdown("Command me to build anything. Example: `Build a python script to calculate fibonacci and run it`")
    gr.ChatInterface(
        fn=chat_function,
        type="messages"
    )


if __name__ == "__main__":
    import os
    port = int(os.environ.get("PORT", 7860))
    app.launch(server_name="0.0.0.0", server_port=port)
