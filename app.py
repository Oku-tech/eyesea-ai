import os
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
import uvicorn
import factory_core

load_dotenv()

app = FastAPI(title="eyesea-ai Live Backend")


class RegisterPayload(BaseModel):
    email: str
    handle: str
    role: str = "Builder"
    intent: str = "Building with eyesea-ai"


class PromptPayload(BaseModel):
    prompt: str


@app.get("/manifest.json")
def manifest():
    return {
        "name": "eyesea-ai Brain Engine",
        "short_name": "eyesea-ai",
        "start_url": "/",
        "display": "standalone",
        "background_color": "#0b1020",
        "theme_color": "#0ea5e9",
        "description": "TOML-driven AI brain engine with search, code/chain builder, and Firestore telemetry."
    }


@app.get("/", response_class=HTMLResponse)
def home():
    return """<!doctype html>
<html>
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <meta name="theme-color" content="#0ea5e9" />
  <link rel="manifest" href="/manifest.json" />
  <title>eyesea-ai Brain Engine</title>
  <style>
    body { font-family: system-ui, sans-serif; background: #0b1020; color: #e2e8f0; margin: 0; padding: 20px; }
    .wrap { max-width: 820px; margin: 0 auto; }
    .card { background: #131c31; border: 1px solid #243252; border-radius: 12px; padding: 16px; margin-bottom: 16px; }
    select, input, textarea, button { width: 100%; box-sizing: border-box; margin-top: 8px; padding: 10px; border-radius: 8px; border: 1px solid #334155; background: #0f172a; color: #f8fafc; }
    button { background: #0284c7; border: none; font-weight: 600; cursor: pointer; }
    pre { white-space: pre-wrap; word-break: break-word; background: #090d16; padding: 12px; border-radius: 8px; border: 1px solid #1e293b; max-height: 420px; overflow: auto; }
    a { color: #38bdf8; }
  </style>
</head>
<body>
  <div class="wrap">
    <div class="card">
      <h1>eyesea-ai Brain Engine</h1>
      <p>Firestore configured: <b>%s</b> | Project: <b>%s</b></p>
      <p><a href="/health">/health</a> · <a href="/analytics">/analytics</a> · <a href="/tools">/tools</a></p>
    </div>

    <div class="card">
      <h3>Run TOML Brain Tool</h3>
      <label>Tool</label>
      <select id="tool">
        <option value="search">search (Live Web + Sources)</option>
        <option value="website">website (HTML/CSS/JS Builder)</option>
        <option value="chain">chain (Smart Contract / Web3 / Architecture)</option>
        <option value="image">image (Generate Image)</option>
        <option value="video">video (Start Veo Video Job)</option>
      </select>
      <label>Prompt</label>
      <textarea id="prompt" rows="4" placeholder="Ask a live search question, request a website or smart contract, or describe a video..."></textarea>
      <button onclick="runTool()">Execute Tool</button>
      <pre id="out">Ready.</pre>
    </div>
  </div>
  <script>
    async function runTool() {
      const out = document.getElementById("out");
      out.textContent = "Running...";
      const tool = document.getElementById("tool").value;
      const prompt = document.getElementById("prompt").value;
      const res = await fetch("/run", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({tool, prompt})
      });
      const data = await res.json();
      out.textContent = JSON.stringify(data, null, 2);
    }
  </script>
</body>
</html>""" % (factory_core.is_firestore_configured(), factory_core.get_project_id())


@app.get("/health")
def health():
    return {
        "status": "ok",
        "project_id": factory_core.get_project_id(),
        "firestore_configured": factory_core.is_firestore_configured(),
    }


@app.get("/analytics")
def analytics():
    try:
        return factory_core.analytics_summary()
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/register")
def register(data: RegisterPayload):
    try:
        return factory_core.register_user_backend(data.email, data.handle, data.role, data.intent)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/generate")
def generate(data: PromptPayload):
    try:
        return factory_core.generate_ai_response(data.prompt)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


if __name__ == "__main__":
    port = int(os.getenv("PORT", "7861"))
    uvicorn.run("app:app", host="0.0.0.0", port=port, reload=False)


class ToolRunPayload(BaseModel):
    tool: str
    prompt: str
    aspect_ratio: str = "16:9"


@app.get("/tools")
def tools():
    try:
        return factory_core.list_brain_tools()
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/run")
def run_tool(data: ToolRunPayload):
    try:
        return factory_core.run_brain_tool(data.tool, data.prompt, data.aspect_ratio)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/video/{operation_name:path}")
def video_status(operation_name: str):
    try:
        return factory_core.get_video_status(operation_name)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))
