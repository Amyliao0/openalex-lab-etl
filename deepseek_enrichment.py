#!/usr/bin/env python3
# deepseek_enrichment.py
import os, time, json, requests
from tenacity import retry, wait_exponential, stop_after_attempt
from dotenv import load_dotenv

load_dotenv()

DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY")
BASE_URL = (os.getenv("DEEPSEEK_BASE_URL") or "https://api.deepseek.com").rstrip("/")
CHAT_URL = f"{BASE_URL}/chat/completions"  # OpenAI-compatible endpoint

HEADERS = {
    "Authorization": f"Bearer {DEEPSEEK_API_KEY}",
    "Content-Type": "application/json"
}

def _safe_json_parse(raw: str) -> dict:

    try:
        return json.loads(raw)
    except Exception:
        # crude bracket slicing fallback
        start = raw.find("{")
        end = raw.rfind("}")
        if start != -1 and end != -1 and end > start:
            try:
                return json.loads(raw[start:end+1])
            except Exception:
                pass
    return {"topic": (raw or "").strip()[:80], "methods": [], "domain": ""}

def _chat(messages, model="deepseek-chat", temperature=0.2, timeout=60):
    if not DEEPSEEK_API_KEY:
        raise RuntimeError("Missing DEEPSEEK_API_KEY in .env")
    payload = {
        "model": model,
        "messages": messages,
        "stream": False,
        "temperature": temperature,
    }
    r = requests.post(CHAT_URL, headers=HEADERS, json=payload, timeout=timeout)
    # simple second try on rate limit
    if r.status_code == 429:
        time.sleep(2)
        r = requests.post(CHAT_URL, headers=HEADERS, json=payload, timeout=timeout)
    r.raise_for_status()
    data = r.json()
    return data["choices"][0]["message"]["content"]

@retry(wait=wait_exponential(min=1, max=16), stop=stop_after_attempt(4))
def summarize_row(title: str, abstract: str | None = None) -> str:
    text = ((abstract or "").strip()) or ((title or "").strip())
    if not text:
        return ""
    msgs = [
        {"role": "system", "content": "You are a concise scientific editor."},
        {"role": "user", "content": f"Summarize in 1 sentence (<=25 words):\n{text}"}
    ]
    out = _chat(msgs)
    return (out or "").strip()

@retry(wait=wait_exponential(min=1, max=16), stop=stop_after_attempt(4))
def categorize_row(title: str, abstract: str | None = None) -> dict:
    t = (title or "").strip()
    a = (abstract or "").strip()
    if not t and not a:
        return {"topic": "", "methods": [], "domain": ""}
    prompt = f"""
Return strict JSON with keys: ["topic","methods","domain"].
- topic: short phrase (e.g., "audio representation learning")
- methods: list of method tags (e.g., ["transformer","self-distillation","masked modeling"])
- domain: short phrase (e.g., "computer vision","NLP","audio")
Title: {t}
Abstract: {a if a else "(none)"}
"""
    msgs = [
        {"role": "system", "content": "You extract structured labels. Reply ONLY with JSON."},
        {"role": "user", "content": prompt}
    ]
    raw = _chat(msgs)
    data = _safe_json_parse(raw)

    # normalize shape & types
    topic = str(data.get("topic", "") or "")
    methods = data.get("methods", [])
    if not isinstance(methods, list):
        if isinstance(methods, str):
            methods = [m.strip() for m in methods.split(",") if m.strip()]
        else:
            methods = []
    domain = str(data.get("domain", "") or "")

    return {"topic": topic, "methods": methods, "domain": domain}



