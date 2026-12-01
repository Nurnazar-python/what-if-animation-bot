"""Send a progress callback to the Telegram bot."""
import os
import requests

url = os.environ.get("BOT_URL", "").rstrip("/")
if not url:
    print("BOT_URL not set; skipping")
    raise SystemExit(0)
data = {
    "chat_id": int(os.environ["CHAT_ID"]),
    "status": os.environ.get("STATUS", "done"),
    "stage": os.environ.get("STAGE", ""),
    "title": os.environ.get("TITLE", ""),
    "kind": "progress",
}
if os.environ.get("CALLBACK_SECRET"):
    data["secret"] = os.environ["CALLBACK_SECRET"]
try:
    r = requests.post(url + "/workflow_done", json=data, timeout=30)
    print("callback:", r.status_code)
except Exception as e:
    print("callback failed:", e)
