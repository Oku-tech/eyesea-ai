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
