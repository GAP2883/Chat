import json
import threading
from urllib.request import Request, urlopen

CACTUS = "http://127.0.0.1:8080"
ALLOWED_UNITS = {"kg", "grams", "litres", "ml", "pieces"}
CACTUS_LOCK = threading.Lock()

def detect_action(message):
    with CACTUS_LOCK:
        return _detect_action(message)

def _detect_action(message):
    reset = Request(
        CACTUS + "/reset",
        data=b"{}",
        headers={"Content-Type": "application/json"},
        method="POST"
    )
    with urlopen(reset, timeout=30):
        pass

    req = Request(
        CACTUS + "/complete",
        data=json.dumps({"input": message}).encode(),
        headers={"Content-Type": "application/json"},
        method="POST"
    )
    with urlopen(req, timeout=180) as response:
        result = json.loads(response.read())

    calls = result.get("function_calls", [])
    if not calls:
        return None

    call = calls[0]
    if call.get("name") != "add_shopping_item":
        return None

    args = call.get("arguments", {})
    item = str(args.get("item", "")).strip()
    quantity = args.get("quantity")
    unit = str(args.get("unit", "")).lower().strip()

    if not item or len(item) > 80:
        raise ValueError("Invalid shopping item name")
    if isinstance(quantity, bool) or not isinstance(quantity, (int, float)) or quantity <= 0 or quantity > 100000:
        raise ValueError("Invalid shopping quantity")
    if unit not in ALLOWED_UNITS:
        raise ValueError("Invalid shopping unit")

    return {"item": item, "quantity": float(quantity), "unit": unit}
