import gradio as gr
import re
import os
import subprocess
import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv
import google.generativeai as genai
import tomllib

load_dotenv()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")

try:
    with open("config.toml", "rb") as f:
        brain_config = tomllib.load(f)
        AI_NAME = brain_config["brain"]["name"]
        AI_MODEL = brain_config["brain"]["model"]
        SYSTEM_PROMPT = brain_config["brain"]["system_prompt"]
except Exception as e:
    AI_NAME = "Sea-AI"
    AI_MODEL = "gemini-2.0-flash"
    SYSTEM_PROMPT = "You are Sea-AI. Use [WRITE_FILE: file | code] to build."

if GEMINI_API_KEY:
    genai.configure(api_key=GEMINI_API_KEY)

def web_search(query):
    try:
        url = "https://html.duckduckgo.com/html/"
        res = requests.post(url, headers={'User-Agent': 'Mozilla/5.0'}, data={'q': query}, timeout=10)
        soup = BeautifulSoup(res.text, 'html.parser')
        return "\n".join([f"{r.find('a', class_='result__a').get_text()}: {r.find('a', class_='result__snippet').get_text()}" for r in soup.find_all('div', class_='result')[:3]]) or "No results."
    except Exception as e: return f"Error: {e}"

def get_price(symbol):
    try:
        base = symbol.split('/')[0].upper()
        coin_map = {"BTC": "bitcoin", "ETH": "ethereum", "SOL": "solana"}
        coin_id = coin_map.get(base, base.lower())
        url = f"https://api.coingecko.com/api/v3/simple/price?ids={coin_id}&vs_currencies=usd"
        res = requests.get(url, timeout=10).json()
        return f"Price of {symbol} is ${res[coin_id]['usd']:,.2f}" if coin_id in res else "Error fetching price."
    except Exception as e: return f"Error: {e}"

def write_file(filepath, content):
    try:
        content = content.strip()
        if content.startswith('"') and content.endswith('"'):
            content = content[1:-1]
        content = content.replace('\\n', '\n').replace('\\"', '"')
        dir_name = os.path.dirname(filepath)
        if dir_name: os.makedirs(dir_name, exist_ok=True)
        with open(filepath, "w") as f: f.write(content)
        return f"✅ File '{filepath}' created successfully."
    except Exception as e: return f"Failed: {e}"

def run_command(command):
    try:
        res = subprocess.run(command, shell=True, capture_output=True, text=True, timeout=25)
        return f"Output:\n{res.stdout}\nErrors:\n{res.stderr}"
    except Exception as e: return f"Failed: {e}"

# THE CORE CHAT FUNCTION
def chat_function(message, history):
    if not GEMINI_API_KEY:
        return "❌ ERROR: Missing GEMINI_API_KEY on Render."

    model = genai.GenerativeModel(AI_MODEL, system_instruction=SYSTEM_PROMPT)
    
    formatted_history = []
    for msg in history:
        role = "user" if msg["role"] == "user" else "model"
        formatted_history.append({"role": role, "parts": [msg["content"]]})
        
    try:
        chat = model.start_chat(history=formatted_history)
        
        for step in range(5): # Max 5 steps per prompt to prevent freezing
            response_obj = chat.send_message(message, request_options={"timeout": 30})
            response = response_obj.text
            
            if "[SEARCH:" in response:
                q = re.search(r'\[SEARCH:\s*(.*?)\]', response, re.DOTALL).group(1).strip()
                message = f"[SEARCH RESULT]:\n{web_search(q)}"
                continue
            elif "[GET_PRICE:" in response:
                s = re.search(r'\[GET_PRICE:\s*(.*?)\]', response, re.DOTALL).group(1).strip()
                message = f"[PRICE RESULT]: {get_price(s)}"
                continue
            elif "[WRITE_FILE:" in response:
                m = re.search(r'\[WRITE_FILE:\s*(.*?)\s*\|\s*(.*?)(?:\]|$)', response, re.DOTALL)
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
        return f"❌ AI ERROR: {str(e)}"

# THE MOST STABLE UI POSSIBLE
with gr.Blocks() as app:
    gr.Markdown(f"# 👁️ {AI_NAME}: Autonomous Builder")
    gr.Markdown("Type commands like: `Build a simple HTML website and save it as index.html`")
    
    # ChatInterface is the most stable component in Gradio
    gr.ChatInterface(
        fn=chat_function,
        type="messages",
        title="Command Center"
    )

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 7860))
    app.launch(server_name="0.0.0.0", server_port=port)
