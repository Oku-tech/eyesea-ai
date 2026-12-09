import gradio as gr
import os

def greet(name):
    return "Hello " + name + "! Sea-AI is online."

with gr.Blocks() as demo:
    gr.Markdown("# 👁️ Sea-AI is ALIVE")
    gr.Interface(fn=greet, inputs="text", outputs="text")

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 7860))
    demo.launch(server_name="0.0.0.0", server_port=port)
