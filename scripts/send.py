"""Send one message to a running service: text, a photo, or a voice file.

  python scripts/send.py --brand aurora --phone 01711000001 --text "refund ORD-2001" --photo examples/torn-saree.png
  python scripts/send.py --brand greenleaf --phone 01711000001 --voice examples/voice-order-status.mp3

Add --url http://HOST:8000 for the live service. Needs only Python.
"""
import argparse
import base64
import json
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
parser.add_argument("--url", default="http://localhost:8000")
parser.add_argument("--brand", required=True, choices=["aurora", "bytekart", "greenleaf"])
parser.add_argument("--phone", required=True)
parser.add_argument("--text")
parser.add_argument("--photo")
parser.add_argument("--voice")
args = parser.parse_args()
if not (args.text or args.voice):
    parser.error("give --text or --voice")


def encoded(path):
    with open(path, "rb") as f:
        return base64.b64encode(f.read()).decode()


now = time.time()
event = {"event_id": f"send-{int(now * 1000)}", "tenant": args.brand, "from": args.phone,
         "seq": int(now),  # always newer than the last message
         "sent_at": datetime.now(timezone.utc).isoformat()}
if args.voice:
    event["audio"] = encoded(args.voice)
else:
    event["text"] = args.text
if args.photo:
    event["photo"] = encoded(args.photo)

sys.stdout.reconfigure(encoding="utf-8")
request = urllib.request.Request(args.url.rstrip("/") + "/webhook", data=json.dumps(event).encode())
try:
    with urllib.request.urlopen(request, timeout=90) as response:
        print(json.dumps(json.load(response), ensure_ascii=False, indent=2))
except urllib.error.HTTPError as e:
    sys.exit(f"{e.code} {e.read().decode('utf-8', 'replace')}")
