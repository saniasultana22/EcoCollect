"""Feature 1 - AI E-Waste Identification (Claude vision, with an offline fallback)."""
import base64
import io
import json
import os
import re
from PIL import Image
from core import config
from core.rewards import CATEGORIES

MODEL = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5-5")

PROMPT = f"""You are an e-waste classifier. Look at the photo and reply with ONLY a JSON object:
{{"category": one of {CATEGORIES}, "item": "short name", "brand": "brand or Unknown",
"condition": "Working" | "Used" | "Damaged / Not working", "hazardous": true|false,
"hazard_note": "one short sentence", "confidence": number between 0 and 1}}
If the photo does not show electronic waste use category "Others", item "Not e-waste", confidence 0."""

KEYWORDS = {"Mobiles": ["phone", "mobile", "iphone", "android"], "Laptops": ["laptop", "notebook", "macbook"],
            "Batteries": ["battery", "powerbank", "cell"], "Charger & Cables": ["charger", "cable", "adapter", "wire"],
            "Electronics": ["tv", "monitor", "printer", "fridge", "speaker", "router"]}


def api_key():
    return config.get_secret("ANTHROPIC_API_KEY")


def _prep(data):
    img = Image.open(io.BytesIO(data)).convert("RGB")
    img.thumbnail((1024, 1024))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=85)
    return base64.b64encode(buf.getvalue()).decode()


def _fallback(filename, reason):
    name = (filename or "").lower()
    for cat, words in KEYWORDS.items():
        if any(w in name for w in words):
            return {"category": cat, "item": cat, "brand": "Unknown", "condition": "Used", "hazardous": cat == "Batteries",
                    "hazard_note": "", "confidence": 0.4, "source": "Offline guess from the file name"}
    return {"category": "Others", "item": "Unknown", "brand": "Unknown", "condition": "Used", "hazardous": False,
            "hazard_note": "", "confidence": 0.0, "source": "Please choose the category yourself"}


def identify(data, filename=""):
    key = api_key()
    if not key:
        return _fallback(filename, "offline")
    try:
        import anthropic
        client = anthropic.Anthropic(api_key=key)
        r = client.messages.create(model=MODEL, max_tokens=300, messages=[{"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": _prep(data)}},
            {"type": "text", "text": PROMPT}]}])
        out = json.loads(re.search(r"\{.*\}", r.content[0].text, re.S).group(0))
        if out.get("category") not in CATEGORIES:
            out["category"] = "Others"
        out["confidence"] = float(out.get("confidence", 0))
        out["source"] = "Claude Vision"
        return out
    except Exception:  # network, quota, bad JSON... never bother the user with technical details
        return _fallback(filename, "unavailable")
