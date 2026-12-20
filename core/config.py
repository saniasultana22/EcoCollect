"""Central configuration: environment variable first, then .streamlit/secrets.toml. Keys are never shown in the UI."""
import os


def data_dir():
    d = os.getenv("ECOCOLLECT_DATA_DIR") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
    os.makedirs(os.path.join(d, "uploads"), exist_ok=True)
    return d


def _placeholder(v):
    v = v.strip()
    return (not v) or v.upper().startswith("YOUR_") or v.endswith("...") or v.lower() in {"changeme", "none", "null"}


def get_secret(name, default=None):
    v = os.getenv(name)
    if not v:
        try:
            import streamlit as st
            v = st.secrets.get(name)
        except Exception:
            v = None
    if v is None or isinstance(v, (dict, list)):
        return default
    v = str(v)
    return default if _placeholder(v) else v.strip()
