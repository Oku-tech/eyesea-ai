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


@app.get("/", response_class=HTMLResponse)
def home():
    return """
    <html>
      <head><title>eyesea-ai Live</title></head>
      <body style="font-family: sans-serif; padding: 24px;">
        <h1>eyesea-ai Backend is Live</h1>
        <p>Firestore configured: <b>%s</b> | Project: <b>%s</b></p>
        <ul>
          <li><a href="/health">/health</a></li>
          <li><a href="/analytics">/analytics</a></li>
          <li>POST /register</li>
          <li>POST /generate</li>
        </ul>
      </body>
    </html>
    """ % (factory_core.is_firestore_configured(), factory_core.get_project_id())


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
