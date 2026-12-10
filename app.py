import gradio as gr
import os
import time
import re
import toml
import base64
from io import BytesIO
from PIL import Image
from dotenv import load_dotenv
from google import genai
from google.genai import types
import ccxt

load_dotenv()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")

# Connect to Binance for real-time data
exchange = ccxt.binance()

SYSTEM_PROMPT = """
You are Sea-AI, an Autonomous Real-Time Trading Assistant and Software Builder. 
You have access to REAL-TIME market data via the system.

CRITICAL RULES:
1. Do not say you lack real-time data. The system provides current prices to you.
2. Analyze the price provided and make a simulated trading decision (BUY, SELL, or HOLD).
3. If the user asks you to build code, write files, or generate scripts, use this exact format:
[WRITE_FILE: filename.py | your code here]
"""

try:
    with open("config.toml", "rb") as f:
        brain_config = toml.load(f)
        AI_NAME = brain_config["brain"]["name"]
        AI_MODEL = brain_config["brain"]["model"]
        SYSTEM_PROMPT = brain_config["brain"]["system_prompt"] + "\n\n" + SYSTEM_PROMPT
except Exception:
    AI_NAME = "Sea-AI Production Desk"
    AI_MODEL = "gemini-3.5-flash-lite" 

def get_real_time_price(symbol="BTC/USDT"):
    try:
        ticker = exchange.fetch_ticker(symbol)
        return ticker['last']
    except Exception as e:
        return f"Error: {e}"

def write_file(filepath, content):
    try:
        content = content.strip()
        if content.startswith("```") and content.endswith("```"):
            content = content[3:-3]
        dir_name = os.path.dirname(filepath)
        if dir_name: os.makedirs(dir_name, exist_ok=True)
        with open(filepath, "w") as f: f.write(content)
        return f"Successfully saved {filepath}"
    except Exception as e:
        return f"Failed: {e}"

def get_built_files():
    """Finds files the AI has built so you can view them in the Studio."""
    files = []
    for root, dirs, filenames in os.walk("."):
        if '.venv' in root or '__pycache__' in root or '.git' in root: continue
        for f in filenames:
            if f.endswith(('.py', '.ts', '.tsx', '.txt', '.json', '.toml', '.md')):
                files.append(os.path.join(root, f).replace("./", ""))
    return files

def read_built_file(filename):
    try:
        with open(filename, "r") as f:
            return f.read()
    except Exception as e:
        return f"Error reading file: {e}"

def generate_image(prompt):
    """Uses Google's Imagen 3 API to generate images."""
    try:
        client = genai.Client(api_key=GEMINI_API_KEY)
        response = client.models.generate_images(
            model='imagen-3.0-generate-001',
            prompt=prompt,
            config=types.GenerateImagesConfig(number_of_images=1)
        )
        if not response.generated_images:
            return None, "No image generated. The prompt might have been blocked."
        
        image_bytes = response.generated_images[0].image.image_bytes
        image = Image.open(BytesIO(image_bytes))
        return image, "Image generated successfully!"
    except Exception as e:
        return None, f"Image Gen Error: {str(e)}"

def chat_function(message, history):
    if not GEMINI_API_KEY:
        return "Missing GEMINI_API_KEY in environment variables."

    client = genai.Client(api_key=GEMINI_API_KEY)

    btc_price = get_real_time_price("BTC/USDT")
    eth_price = get_real_time_price("ETH/USDT")
    live_data_context = f"[SYSTEM DATA - BTC: ${btc_price} | ETH: ${eth_price}]\n\n"

    formatted_history = []
    for msg in history:
        role = "user" if msg["role"] == "user" else "model"
        formatted_history.append(types.Content(role=role, parts=[types.Part(text=msg["content"])]))

    current_message = f"{live_data_context}User: {message}"
    
    try:
        chat = client.chats.create(
            model=AI_MODEL,
            history=formatted_history,
            config=types.GenerateContentConfig(system_instruction=SYSTEM_PROMPT)
        )

        for step in range(3):
            response = chat.send_message(current_message)
            response_text = response.text

            if "[WRITE_FILE:" in response_text:
                m = re.search(r'\[WRITE_FILE:\s*(.*?)\s*\|\s*(.*?)(?:```|\])$', response_text, re.DOTALL)
                if m:
                    filepath = m.group(1).strip()
                    content = re.sub(r'^```[a-zA-Z]*\n', '', m.group(2).strip())
                    content = re.sub(r'\n```$', '', content)
                    res = write_file(filepath, content)
                    current_message = f"[SYSTEM: {res}. Continue to final answer.]"
                    continue

            return response_text
    except Exception as e:
        return f"SYSTEM ERROR: {str(e)}"

# --- THE USER INTERFACE ---
with gr.Blocks(title=AI_NAME, theme="soft") as app:
    gr.Markdown(f"# 🦑 {AI_NAME}: Production Engine")
    
    with gr.Tabs():
        # TAB 1: Trading & Chat
        with gr.Tab("🤖 Real-Time Chat & Trading"):
            gr.ChatInterface(fn=chat_function)
            
        # TAB 2: The Studio (View Built Files)
        with gr.Tab("📁 Build Studio"):
            gr.Markdown("### View the code your AI built")
            with gr.Row():
                file_dropdown = gr.Dropdown(choices=get_built_files(), label="Select a file to view", interactive=True)
                refresh_btn = gr.Button("🔄 Refresh File List")
            
            file_content = gr.Code(language="python", label="File Contents", lines=20)
            
            refresh_btn.click(fn=lambda: gr.update(choices=get_built_files()), outputs=file_dropdown)
            file_dropdown.change(fn=read_built_file, inputs=file_dropdown, outputs=file_content)

        # TAB 3: Image Generation
        with gr.Tab("🎨 Image Generation"):
            gr.Markdown("### Generate images using Google Imagen 3")
            with gr.Row():
                with gr.Column():
                    img_prompt = gr.Textbox(label="Image Prompt", placeholder="A futuristic cyberpunk trading floor...", lines=3)
                    img_btn = gr.Button("Generate Image", variant="primary")
                with gr.Column():
                    img_output = gr.Image(label="Result")
                    img_status = gr.Textbox(label="Status", interactive=False)
            
            img_btn.click(fn=generate_image, inputs=img_prompt, outputs=[img_output, img_status])

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 7860))
    app.launch(server_name="0.0.0.0", server_port=port)
