"""Secure pickup QR codes: HMAC-signed token, persisted secret, robust generation and decoding."""
import hashlib
import hmac
import io
import os
import re
import secrets
import cv2
import numpy as np
from core import config


def _secret():
    s = config.get_secret("QR_SECRET")
    if s:
        return s.encode()
    path = os.path.join(config.data_dir(), "qr_secret.key")  # persisted so tokens stay valid across restarts
    if not os.path.exists(path):
        with open(path, "w") as f:
            f.write(secrets.token_hex(32))
    with open(path) as f:
        return f.read().strip().encode()


def _sig(body):
    return hmac.new(_secret(), body.encode(), hashlib.sha256).hexdigest()[:16]


def make_token(pickup_id):
    body = f"EWP:{int(pickup_id)}:{secrets.token_hex(8)}"
    return f"{body}:{_sig(body)}"


def normalize(token):
    """Tolerate whitespace, quotes, line breaks and letter case from scanners / copy-paste."""
    if not token:
        return ""
    t = re.sub(r"[\s\u200b\u200c\u200d\ufeff\"'`]", "", str(token))
    parts = t.split(":")
    if len(parts) == 4:
        return f"{parts[0].upper()}:{parts[1]}:{parts[2].lower()}:{parts[3].lower()}"
    return t


def parse(token):
    """Return the pickup id if the token is well formed AND correctly signed, else None."""
    try:
        tag, pid, nonce, sig = normalize(token).split(":")
        if tag == "EWP" and pid.isdigit() and hmac.compare_digest(sig, _sig(f"{tag}:{pid}:{nonce}")):
            return int(pid)
    except ValueError:
        pass
    return None


def png(token, box=8):
    try:
        import qrcode
        q = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=box, border=3)
        q.add_data(token)
        q.make(fit=True)
        buf = io.BytesIO()
        q.make_image(fill_color="black", back_color="white").save(buf, format="PNG")
        return buf.getvalue()
    except ImportError:  # pure-OpenCV fallback if the qrcode package is missing
        m = cv2.QRCodeEncoder.create().encode(token)
        m = cv2.resize(m, None, fx=box, fy=box, interpolation=cv2.INTER_NEAREST)
        m = cv2.copyMakeBorder(m, 3 * box, 3 * box, 3 * box, 3 * box, cv2.BORDER_CONSTANT, value=255)
        return cv2.imencode(".png", m)[1].tobytes()


def decode(image_bytes):
    """Decode a QR from a photo/screenshot; tries several preprocessing variants. Returns normalised text or None."""
    img = cv2.imdecode(np.frombuffer(image_bytes, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        return None
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    h, w = gray.shape
    variants = [img, gray, cv2.copyMakeBorder(gray, 40, 40, 40, 40, cv2.BORDER_CONSTANT, value=255),
                cv2.resize(gray, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC),
                cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1]]
    if max(h, w) > 1000:
        s = 800 / max(h, w)
        variants.append(cv2.resize(gray, None, fx=s, fy=s, interpolation=cv2.INTER_AREA))
    det = cv2.QRCodeDetector()
    for v in variants:
        try:
            val, _, _ = det.detectAndDecode(v)
        except cv2.error:
            continue
        if val:
            return normalize(val)
    return None
