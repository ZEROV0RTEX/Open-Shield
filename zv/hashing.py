import hashlib, json, os, threading

DB = os.path.join(os.path.dirname(__file__), "..", "registry.json")
_lock = threading.Lock()

def sha256(data):
    return hashlib.sha256(data).hexdigest()

def _read():
    if not os.path.exists(DB):
        return {}
    with open(DB) as f:
        return json.load(f)

def register(protected_hash, original_hash, wm_id):
    with _lock:
        db = _read()
        db[protected_hash] = {"original": original_hash, "wm_id": wm_id}
        with open(DB, "w") as f:
            json.dump(db, f)

def by_hash(h):
    return _read().get(h)

def by_wm(wm_id):
    return next((r for r in _read().values() if r["wm_id"] == wm_id), None)
