import os
import json
from datetime import datetime, timezone
from pathlib import Path
from dotenv import load_dotenv
import firebase_admin
from firebase_admin import credentials, firestore
from google import genai

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

_db = None


def get_service_account_path() -> str:
    return (
        os.getenv("FIREBASE_SERVICE_ACCOUNT_JSON", "").strip()
        or os.getenv("GOOGLE_APPLICATION_CREDENTIALS", "").strip()
    )


def get_project_id() -> str:
    return (
        os.getenv("FIREBASE_PROJECT_ID", "").strip()
        or os.getenv("GOOGLE_CLOUD_PROJECT", "").strip()
        or "eyesea-ai"
    )


def is_firestore_configured() -> bool:
    sa_path = get_service_account_path()
    return bool(sa_path and os.path.isfile(sa_path))


def get_db():
    global _db
    if _db is not None:
        return _db
    if not is_firestore_configured():
        raise RuntimeError("Service account JSON file not found in FIREBASE_SERVICE_ACCOUNT_JSON")
    sa_path = get_service_account_path()
    project_id = get_project_id()
    if not firebase_admin._apps:
        cred = credentials.Certificate(sa_path)
        firebase_admin.initialize_app(cred, {"projectId": project_id})
    _db = firestore.client()
    return _db


def log_activity(actor: str, action: str, details: dict) -> None:
    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "actor": actor,
        "action": action,
        "details": details,
        "store": "firebase_firestore",
    }
    db = get_db()
    db.collection("eyesea_activities").add(record)


def register_user_backend(email: str, handle: str, role: str, intent: str) -> dict:
    db = get_db()
    doc_id = email.strip().lower().replace("/", "_")
    payload = {
        "email": email.strip(),
        "handle": handle.strip(),
        "role": role.strip(),
        "intent": intent.strip(),
        "project_id": get_project_id(),
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "storage_backend": "firebase_firestore",
    }
    db.collection("eyesea_registrations").document(doc_id).set(payload, merge=True)
    log_activity(email.strip(), "builder_registered", {"role": role, "intent": intent})
    return {
        "ok": True,
        "message": "Registration saved to Cloud Firestore (eyesea-ai).",
        "builder": payload,
        "storage_backend": "firebase_firestore",
    }


def analytics_summary() -> dict:
    db = get_db()
    reg_count = len(list(db.collection("eyesea_registrations").stream()))
    act_count = len(list(db.collection("eyesea_activities").stream()))
    log_activity("system", "analytics_summary", {"registrations": reg_count, "activities": act_count})
    return {
        "ok": True,
        "source": "firebase_firestore",
        "project_id": get_project_id(),
        "total_registered_builders": reg_count,
        "total_recorded_activities": act_count,
    }


def generate_ai_response(prompt: str) -> dict:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is missing in .env")
    model_name = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite"
    client = genai.Client(api_key=api_key)
    response = client.models.generate_content(
        model=model_name,
        contents=prompt,
    )
    text = response.text or ""
    log_activity("builder", "gemini_generate", {"prompt_preview": prompt[:80]})
    return {"ok": True, "source": "firebase_firestore", "response": text}

import base64
import tomllib
from pathlib import Path
from google.genai import types

BRAIN_CONFIG_PATH = Path(__file__).with_name("config.toml")


def load_brain_config() -> dict:
    if not BRAIN_CONFIG_PATH.exists():
        return {"engine": {}, "tools": {}}
    with BRAIN_CONFIG_PATH.open("rb") as f:
        return tomllib.load(f)


def list_brain_tools() -> dict:
    cfg = load_brain_config()
    return {
        "ok": True,
        "engine": cfg.get("engine", {}),
        "tools": cfg.get("tools", {}),
    }


def _get_genai_client():
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is missing")
    return genai.Client(api_key=api_key)


def _record_tool_activity(tool_name: str, prompt: str, model_used: str) -> None:
    try:
        db = get_firestore_client()
        db.collection("eyesea_activities").add({
            "event_type": f"tool_{tool_name}",
            "model": model_used,
            "prompt_preview": prompt[:200],
            "created_at": firestore.SERVER_TIMESTAMP,
        })
    except Exception:
        pass


def run_brain_tool(tool_name: str, prompt: str, aspect_ratio: str = "16:9") -> dict:
    cfg = load_brain_config()
    engine = cfg.get("engine", {})
    tools_cfg = cfg.get("tools", {})
    if tool_name not in tools_cfg and tool_name not in ("search", "website", "chain", "image", "video"):
        raise ValueError(f"Unknown tool '{tool_name}'. Available: {list(tools_cfg.keys()) + ['image']}")

    tool_meta = tools_cfg.get(tool_name, {})
    client = _get_genai_client()

    if tool_name == "video":
        video_model = engine.get("video_model", "veo-3.1-fast-generate-001")
        op = client.models.generate_videos(
            model=video_model,
            prompt=prompt,
            config=types.GenerateVideosConfig(
                aspect_ratio=aspect_ratio,
                generate_audio=True,
            ),
        )
        _record_tool_activity(tool_name, prompt, video_model)
        return {
            "ok": True,
            "tool": "video",
            "model": video_model,
            "operation_name": op.name,
            "status": "submitted",
        }

    if tool_name == "image":
        image_model = engine.get("image_model", "gemini-nano-banana-2.1")
        resp = client.models.generate_content(
            model=image_model,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_modalities=["IMAGE"],
                image_config=types.ImageConfig(aspect_ratio=aspect_ratio),
            ),
        )
        images_b64 = []
        for part in getattr(resp, "parts", []) or []:
            inline = getattr(part, "inline_data", None)
            if inline and getattr(inline, "data", None):
                images_b64.append({
                    "mime_type": inline.mime_type,
                    "data_b64": base64.b64encode(inline.data).decode("utf-8"),
                })
        _record_tool_activity(tool_name, prompt, image_model)
        return {
            "ok": True,
            "tool": "image",
            "model": image_model,
            "images": images_b64,
        }

    system_instruction = tool_meta.get("system_instruction", "You are Eyesea AI.")
    use_search = bool(tool_meta.get("use_google_search", False))

    if tool_name in ("website", "chain"):
        models_to_try = [
            engine.get("builder_model", "gemini-4-carbon"),
            os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite"),
        ]
    else:
        env_model = os.getenv("GEMINI_MODEL", "").strip()
        fallbacks = engine.get("fallback_models", ["gemini-3.5-flash-lite", "gemini-4-hydrogen"])
        models_to_try = ([env_model] if env_model else []) + [m for m in fallbacks if m != env_model]

    gen_config = types.GenerateContentConfig(
        system_instruction=system_instruction,
        tools=[types.Tool(google_search=types.GoogleSearch())] if use_search else None,
    )

    last_err = None
    for model_name in models_to_try:
        try:
            resp = client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=gen_config,
            )
            sources = []
            candidates = getattr(resp, "candidates", None) or []
            gm = getattr(candidates[0], "grounding_metadata", None) if candidates else None
            for chunk in getattr(gm, "grounding_chunks", None) or []:
                web = getattr(chunk, "web", None)
                if web and getattr(web, "uri", None):
                    sources.append({"title": getattr(web, "title", ""), "uri": web.uri})
            _record_tool_activity(tool_name, prompt, model_name)
            return {
                "ok": True,
                "tool": tool_name,
                "model": model_name,
                "response": resp.text,
                "sources": sources,
            }
        except Exception as exc:
            last_err = exc
            if "503" in str(exc) or "UNAVAILABLE" in str(exc) or "404" in str(exc):
                continue
            raise

    raise RuntimeError(f"All models failed for tool '{tool_name}': {last_err}")


def get_video_status(operation_name: str) -> dict:
    client = _get_genai_client()
    op = client.operations.get(operation_name)
    done = bool(getattr(op, "done", False))
    videos = []
    if done and getattr(op, "response", None):
        for gen_vid in getattr(op.response, "generated_videos", None) or []:
            vid = getattr(gen_vid, "video", None)
            videos.append({
                "uri": getattr(vid, "uri", None),
                "mime_type": getattr(vid, "mime_type", "video/mp4"),
            })
    return {
        "ok": True,
        "operation_name": operation_name,
        "done": done,
        "videos": videos,
    }
