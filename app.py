import gradio as gr
import re
import os
import subprocess
import requests
import time
from bs4 import BeautifulSoup
from dotenv import load_dotenv
from google import genai
from google.genai import types
import toml

load_dotenv()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")

# --- THIS IS THE BRAIN INSTRUCTIONS ---
SYSTEM_PROMPT = """
You are Sea-AI, an Autonomous Builder and Researcher. You are not a standard chatbot. You have tools to interact with the real world.

CRITICAL RULES:
1. NEVER say "I don't have access to real-time data" or "I cannot browse the internet." Instead, YOU MUST USE THE [SEARCH:] TOOL.
2. If the user asks for current prices, news, or any real-time data, you MUST output exactly this format:
[SEARCH: your search query here]
3. If you need to write code, output exactly this format:
[WRITE_FILE: filename.py | your code here]
4. If you need to run a terminal command to test your code, output exactly this format:
[RUN_CMD: python filename.py]

Wait for the system to reply with the results. Once you get the results, analyze them and answer the user.
"""

try:
    with open("config.toml", "rb") as f:
        brain_config = toml.load(f)
        AI_NAME = brain_config["brain"]["name"]
        AI_MODEL = brain_config["brain"]["model"]
        # If config exists, we append our strict rules to it
        SYSTEM_PROMPT = brain_config["brain"]["system_prompt"] + "\n\n" + SYSTEM_PROMPT
except Exception:
    AI_NAME = "Sea-AI"
    AI_MODEL = "gemini-3.5-flash-lite" 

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
        return "\n".join(results[:5]) if results else "No results found."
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
    except Exception as e:
        return f"Failed: {e}"

def run_command(command):
    try:
        res = subprocess.run(command, shell=True, capture_output=True, text=True, timeout=25)
        return f"Output:\n{res.stdout}\nErrors:\n{res.stderr}"
    except Exception as e:
        return f"Failed: {e}"

def chat_function(message, history):
    if not GEMINI_API_KEY:
        raise gr.Error("Missing GEMINI_API_KEY in environment variables.")

    client = genai.Client(api_key=GEMINI_API_KEY)

    formatted_history = []
    for msg in history:
        role = "user" if msg["role"] == "user" else "model"
        formatted_history.append(
            types.Content(role=role, parts=[types.Part(text=msg["content"])])
        )

    try:
        chat = client.chats.create(
            model=AI_MODEL,
            history=formatted_history,
            config=types.GenerateContentConfig(system_instruction=SYSTEM_PROMPT)
        )

        current_message = message
        # Allow up to 5 tool uses in a row
        for step in range(5):
            response = chat.send_message(current_message)
            response_text = response.text

            # Check if the AI wants to SEARCH
            if "[SEARCH:" in response_text:
                q = re.search(r'\[SEARCH:\s*(.*?)\]', response_text, re.DOTALL).group(1).strip()
                search_results = web_search(q)
                current_message = f"[SEARCH RESULT]:\n{search_results}\n\nNow, analyze these results and answer the user."
                continue
                
            # Check if the AI wants to WRITE A FILE
            elif "[WRITE_FILE:" in response_text:
                m = re.search(r'\[WRITE_FILE:\s*(.*?)\s*\|\s*(.*?)(?:```|\])$', response_text, re.DOTALL)
                if m:
                    filepath = m.group(1).strip()
                    content = re.sub(r'^```[a-zA-Z]*\n', '', m.group(2).strip())
                    content = re.sub(r'\n```$', '', content)
                    current_message = f"[WRITE RESULT]: {write_file(filepath, content)}. Analyze this and continue."
                    continue
                    
            # Check if the AI wants to RUN A COMMAND
            elif "[RUN_CMD:" in response_text:
                c = re.search(r'\[RUN_CMD:\s*(.*?)\]', response_text, re.DOTALL).group(1).strip()
                current_message = f"[CMD RESULT]:\n{run_command(c)}\nAnalyze this. Fix errors if any, then continue."
                continue

            # If no tools are needed, return the final answer
            return response_text

        return "The AI reached the maximum number of tool execution steps."

    except Exception as e:
        raise gr.Error(f"AI Error: {str(e)}")

with gr.Blocks(title=AI_NAME) as app:
    gr.Markdown(f"# 🦑 {AI_NAME}: Autonomous Builder")
    gr.Markdown("Command me to build anything. I have real-time search and coding capabilities.")
    gr.ChatInterface(fn=chat_function)

if __name__ == "__main__":
    app.launch(server_name="0.0.0.0")
