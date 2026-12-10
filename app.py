import gradio as gr
import re
import os
import subprocess
import requests
import time
from bs4 import BeautifulSoup
from dotenv import load_dotenv
from google import genai
import toml

load_dotenv()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")

try:
    with open("config.toml", "rb") as f:
        brain_config = toml.load(f)
        AI_NAME = brain_config["brain"]["name"]
        AI_MODEL = brain_config["brain"]["model"]
        SYSTEM_PROMPT = brain_config["brain"]["system_prompt"]
except Exception:
    AI_NAME = "Sea-AI"
    AI_MODEL = "gemini-4-hydrogen"
    SYSTEM_PROMPT = "You are Sea-AI. Use [WRITE_FILE: file | code] to build."

# Fallback model if the primary one is overloaded
FALLBACK_MODEL = "gemini-2.5-flash"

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

def run_command(command):
    try:
        res = subprocess.run(command, shell=True, capture_output=True, text=True, timeout=25)
        return f"Output:\n{res.stdout}\nErrors:\n{res.stderr}"
    except Exception as e: return f"Failed: {e}"

def chat_function(message, history):
    if not GEMINI_API_KEY:
        return "ERROR: Missing GEMINI_API_KEY on Render."

    client = genai.Client(api_key=GEMINI_API_KEY)

    formatted_history = []
    for msg in history:
        role = "user" if msg["role"] == "user" else "model"
        formatted_history.append({"role": role, "parts": [{"text": msg["content"]}]})

    current_model = AI_MODEL

    for attempt in range(3): # Try 3 times
        try:
            chat = client.chats.create(model=current_model, history=formatted_history)
            
            # Inner loop for tool calls (max 5 steps)
            for step in range(5):
                response = chat.send_message(message)
                response_text = response.text

                if "[SEARCH:" in response_text:
                    q = re.search(r'\[SEARCH:\s*(.*?)\]', response_text, re.DOTALL).group(1).strip()
                    message = f"[SEARCH RESULT]:\n{web_search(q)}\nAnalyze this and continue."
                    continue
                elif "[WRITE_FILE:" in response_text:
                    m = re.search(r'\[WRITE_FILE:\s*(.*?)\s*\|\s*(.*?)(?:```|\])$', response_text, re.DOTALL)
                    if m:
                        filepath = m.group(1).strip()
                        content = re.sub(r'^```[a-zA-Z]*\n', '', m.group(2).strip())
                        content = re.sub(r'\n```$', '', content)
                        message = f"[WRITE RESULT]: {write_file(filepath, content)}. Analyze and continue."
                        continue
                elif "[RUN_CMD:" in response_text:
                    c = re.search(r'\[RUN_CMD:\s*(.*?)\]', response_text, re.DOTALL).group(1).strip()
                    message = f"[CMD RESULT]:\n{run_command(c)}\nAnalyze this. Fix errors if any, then continue."
                    continue

                return response_text
            
            return "Error: The AI got stuck in a loop."

        except Exception as e:
            error_msg = str(e)
            if "503" in error_msg or "UNAVAILABLE" in error_msg:
                if attempt < 2:
                    time.sleep(2) # Wait 2 seconds and try again
                    continue
                else:
                    # If primary model fails 3 times, switch to fallback
                    if current_model != FALLBACK_MODEL:
                        current_model = FALLBACK_MODEL
                        attempt = 0 # Reset attempts for fallback
                        continue
                    else:
                        return "The AI is currently experiencing very high demand. Please try again in a few minutes."
            else:
                return f"AI ERROR: {error_msg}"

with gr.Blocks(title=AI_NAME) as app:
    gr.Markdown(f"# 🦑 {AI_NAME}: Autonomous Builder")
    gr.Markdown("Command me to build anything.")
    gr.ChatInterface(fn=chat_function)

if __name__ == "__main__":
    app.launch(server_name="0.0.0.0")
