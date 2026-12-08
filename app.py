import gradio as gr
import re
import os
import subprocess
import requests
import json
from bs4 import BeautifulSoup
from web3 import Web3
from dotenv import load_dotenv
import google.generativeai as genai
import tomllib

# --- FIREBASE SETUP ---
import firebase_admin
from firebase_admin import credentials, firestore

# Load environment variables
load_dotenv()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
FIREBASE_CREDS_JSON = os.getenv("FIREBASE_CREDENTIALS", "")

# Initialize Firebase securely
db = None
if FIREBASE_CREDS_JSON:
    try:
        cred_dict = json.loads(FIREBASE_CREDS_JSON)
        cred = credentials.Certificate(cred_dict)
        firebase_admin.initialize_app(cred)
        db = firestore.client()
        print("✅ Firebase initialized successfully.")
    except Exception as e:
        print(f"❌ Firebase Initialization Error: {e}")
else:
    print("⚠️ FIREBASE_CREDENTIALS not found. Running without database.")

# --- LOAD THE TOML BRAIN ---
try:
    with open("config.toml", "rb") as f:
        brain_config = tomllib.load(f)
        AI_NAME = brain_config["brain"]["name"]
        AI_MODEL = brain_config["brain"]["model"]
        SYSTEM_PROMPT = brain_config["brain"]["system_prompt"]
except Exception as e:
    AI_NAME = "Eyesea-AI"
    AI_MODEL = "gemini-1.5-flash"
    SYSTEM_PROMPT = "You are Eyesea-AI. Use tools."

if GEMINI_API_KEY:
    genai.configure(api_key=GEMINI_API_KEY)

RPC_NODES = ["https://eth.drpc.org", "https://1rpc.io/eth", "https://cloudflare-eth.com"]

# --- TOOLS ---
def get_price(symbol):
    try:
        base = symbol.split('/')[0].upper()
        coin_map = {"BTC": "bitcoin", "ETH": "ethereum", "SOL": "solana", "XRP": "ripple"}
        coin_id = coin_map.get(base, base.lower())
        url = f"https://api.coingecko.com/api/v3/simple/price?ids={coin_id}&vs_currencies=usd"
        response = requests.get(url, timeout=10)
        data = response.json()
        if coin_id in data and "usd" in data[coin_id]:
            return f"The live price of {symbol} is ${data[coin_id]['usd']:,.2f}"
        return f"Price error: {data}"
    except Exception as e: return f"Error: {e}"

def web_search(query):
    try:
        url = "https://html.duckduckgo.com/html/"
        response = requests.post(url, headers={'User-Agent': 'Mozilla/5.0'}, data={'q': query}, timeout=10)
        soup = BeautifulSoup(response.text, 'html.parser')
        return "\n".join([f"{r.find('a', class_='result__a').get_text()}: {r.find('a', class_='result__snippet').get_text()}" for r in soup.find_all('div', class_='result')[:3]]) or "No results."
    except Exception as e: return f"Search failed: {e}"

def write_file(filepath, content):
    try:
        content = content.strip()
        if content.startswith('"') and content.endswith('"'):
            content = content[1:-1]
        content = content.replace('\\n', '\n').replace('\\"', '"')
        dir_name = os.path.dirname(filepath)
        if dir_name: os.makedirs(dir_name, exist_ok=True)
        with open(filepath, "w") as f: f.write(content)
        
        # Log to Firebase if connected
        if db:
            db.collection("built_files").add({
                "filename": filepath,
                "timestamp": firestore.SERVER_TIMESTAMP,
                "size": len(content)
            })
            
        return f"✅ SUCCESS: Built and saved {filepath} ({len(content)} bytes)"
    except Exception as e: return f"Failed: {e}"

def run_command(command):
    try:
        res = subprocess.run(command, shell=True, capture_output=True, text=True, timeout=15)
        return res.stdout if res.stdout else res.stderr
    except Exception as e: return f"Failed: {e}"

def check_balance(address):
    for node in RPC_NODES:
        try:
            w3 = Web3(Web3.HTTPProvider(node, request_kwargs={'timeout': 5}))
            if w3.is_connected():
                return f"Live ETH Balance: {w3.from_wei(w3.eth.get_balance(address.strip()), 'ether')} ETH."
        except: continue
    return "Error: Nodes busy."

# --- ENGINE LOOP ---
def eyesea_chat(message, history):
    if not GEMINI_API_KEY:
        yield "❌ ERROR: Please add GEMINI_API_KEY to your Render Environment Variables."
        return

    model = genai.GenerativeModel(AI_MODEL, system_instruction=SYSTEM_PROMPT)
    
    formatted_history = []
    for msg in history:
        role = "user" if msg["role"] == "user" else "model"
        if msg["content"] == "Thinking...": continue
        formatted_history.append({"role": role, "parts": [msg["content"]]})
        
    try:
        chat = model.start_chat(history=formatted_history)
        for _ in range(3):
            response_obj = chat.send_message(message)
            response = response_obj.text
            
            if "[SEARCH:" in response:
                q = re.search(r'\[SEARCH:\s*(.*?)\]', response, re.DOTALL).group(1).strip()
                yield f"⚙️ System: Searching '{q}'..."
                message = f"[SEARCH RESULT]:\n{web_search(q)}"
                continue
            elif "[GET_PRICE:" in response:
                s = re.search(r'\[GET_PRICE:\s*(.*?)\]', response, re.DOTALL).group(1).strip()
                yield f"⚙️ System: Fetching price for {s}..."
                message = f"[PRICE RESULT]: {get_price(s)}"
                continue
            elif "[WRITE_FILE:" in response:
                m = re.search(r'\[WRITE_FILE:\s*(.*?)\s*\|\s*(.*?)(?:\]|$)', response, re.DOTALL)
                if m:
                    filepath = m.group(1).strip()
                    content = re.sub(r'^```[a-zA-Z]*\n', '', m.group(2).strip())
                    content = re.sub(r'\n```$', '', content)
                    yield f"⚙️ System: Building '{filepath}'..."
                    message = f"[WRITE RESULT]: {write_file(filepath, content)}"
                    continue
            elif "[RUN_CMD:" in response:
                c = re.search(r'\[RUN_CMD:\s*(.*?)\]', response, re.DOTALL).group(1).strip()
                yield f"⚙️ System: Running `{c}`..."
                message = f"[CMD RESULT]:\n{run_command(c)}"
                continue
            elif "[CHECK_BALANCE:" in response:
                a = re.search(r'\[CHECK_BALANCE:\s*(.*?)\]', response, re.DOTALL).group(1).strip()
                yield f"⚙️ System: Checking balance..."
                message = f"[BALANCE RESULT]: {check_balance(a)}"
                continue

            yield response
            break
    except Exception as e:
        yield f"❌ GEMINI ERROR: {str(e)}"

def get_built_files():
    valid_exts = ('.html', '.css', '.js', '.sol', '.py', '.txt', '.md')
    return [f for f in os.listdir('.') if os.path.isfile(f) and f.endswith(valid_exts) and f not in ['app.py', 'requirements.txt', 'config.toml']]

# --- UI ---
with gr.Blocks(theme=gr.themes.Monochrome(), title=AI_NAME) as app:
    gr.Markdown(f"# 🌊 {AI_NAME}: The All-Seeing Engine (Powered by Gemini)")
    with gr.Tabs():
        with gr.Tab("💬 Command Center"):
            chatbot = gr.Chatbot(height=400, show_label=False)
            msg = gr.Textbox(placeholder="Command Eyesea-AI...", show_label=False)
        with gr.Tab("📥 Download Built Files"):
            file_output = gr.File(label="Generated Files", file_count="multiple")
            refresh_btn = gr.Button("🔄 Refresh File List")
            refresh_btn.click(fn=get_built_files, inputs=[], outputs=file_output)
            
    def respond(message, chat_history):
        chat_history.append({"role": "user", "content": message})
        chat_history.append({"role": "assistant", "content": "Thinking..."})
        yield "", chat_history
        for update in eyesea_chat(message, chat_history[:-1]):
            chat_history[-1]["content"] = update
            yield "", chat_history

    msg.submit(respond, [msg, chatbot], [msg, chatbot])

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 7860))
    app.launch(server_name="0.0.0.0", server_port=port, share=False)
