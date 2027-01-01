import os, io, re, json, uuid, base64, hashlib, sqlite3, secrets, hmac
from pathlib import Path
from datetime import datetime, timezone
from functools import wraps

from flask import Flask, render_template, request, jsonify, send_file, session, redirect, url_for
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization
from PIL import Image, ImageDraw, ImageFont, ImageChops, ImageStat, UnidentifiedImageError

BASE = Path(__file__).resolve().parent
DATA, VAULT, REPORTS = BASE/"data", BASE/"data"/"vault", BASE/"data"/"reports"
DB = DATA/"shieldpix.db"
MASTER_KEY = DATA/"master.key"
PRIVATE_KEY = DATA/"signing_private.pem"
PUBLIC_KEY = DATA/"signing_public.pem"
MAX_BYTES = 15 * 1024 * 1024
ALLOWED = {"png", "jpg", "jpeg", "webp", "bmp", "gif", "pdf"}
IMAGE_EXTS = {"png", "jpg", "jpeg", "webp", "bmp", "gif"}

app = Flask(__name__)
app.secret_key = os.environ.get("SHIELDPIX_SESSION_SECRET") or secrets.token_hex(32)
app.config.update(MAX_CONTENT_LENGTH=MAX_BYTES, SESSION_COOKIE_HTTPONLY=True,
                  SESSION_COOKIE_SAMESITE="Lax", SESSION_COOKIE_SECURE=False)

def utcnow(): return datetime.now(timezone.utc).isoformat()
def sha(data): return hashlib.sha256(data).hexdigest()
def connect():
    c = sqlite3.connect(DB); c.row_factory = sqlite3.Row; return c

def init():
    DATA.mkdir(exist_ok=True); VAULT.mkdir(exist_ok=True); REPORTS.mkdir(exist_ok=True)
    if not MASTER_KEY.exists(): MASTER_KEY.write_bytes(AESGCM.generate_key(256))
    if not PRIVATE_KEY.exists():
        key = Ed25519PrivateKey.generate()
        PRIVATE_KEY.write_bytes(key.private_bytes(serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        PUBLIC_KEY.write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM,
            serialization.PublicFormat.SubjectPublicKeyInfo))
    with connect() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY,v TEXT NOT NULL)""")
        c.execute("""CREATE TABLE IF NOT EXISTS assets(
          token TEXT PRIMARY KEY, filename TEXT NOT NULL, ext TEXT NOT NULL, mime TEXT NOT NULL,
          original_hash TEXT NOT NULL, protected_hash TEXT NOT NULL, original_blob TEXT NOT NULL,
          protected_blob TEXT NOT NULL, original_nonce TEXT NOT NULL, protected_nonce TEXT NOT NULL,
          signature TEXT NOT NULL, created_at TEXT NOT NULL)""")
        c.execute("""CREATE TABLE IF NOT EXISTS events(
          id INTEGER PRIMARY KEY AUTOINCREMENT, token TEXT, event TEXT NOT NULL,
          detail TEXT NOT NULL, created_at TEXT NOT NULL)""")

def setting(key):
    with connect() as c:
        row = c.execute("SELECT v FROM settings WHERE k=?", (key,)).fetchone()
        return row["v"] if row else None

def log(token, event, detail=""):
    with connect() as c:
        c.execute("INSERT INTO events(token,event,detail,created_at) VALUES(?,?,?,?)",
                  (token, event, detail[:400], utcnow()))

def key_private():
    return serialization.load_pem_private_key(PRIVATE_KEY.read_bytes(), password=None)

def key_public():
    return serialization.load_pem_public_key(PUBLIC_KEY.read_bytes())

def encrypt(raw):
    nonce = os.urandom(12)
    return nonce, AESGCM(MASTER_KEY.read_bytes()).encrypt(nonce, raw, None)

def decrypt(nonce, blob):
    return AESGCM(MASTER_KEY.read_bytes()).decrypt(nonce, blob, None)

def signed_payload(token, filename, original_hash, protected_hash):
    return f"SHIELDPIX|3.0|{token}|{filename}|{original_hash}|{protected_hash}".encode()

def allowed_name(name):
    name = secure_filename(name or "upload.bin")
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext not in ALLOWED: raise ValueError("Unsupported file type.")
    return name, ext

def visible_watermark(raw, token):
    im = Image.open(io.BytesIO(raw)).convert("RGBA")
    w, h = im.size
    draw = ImageDraw.Draw(im, "RGBA")
    label = "SHIELDPIX  |  " + token[:12].upper()
    try: font = ImageFont.truetype("DejaVuSans.ttf", max(12, min(26, w//35)))
    except Exception: font = ImageFont.load_default()
    box = draw.textbbox((0,0), label, font=font)
    tw, th = box[2]-box[0], box[3]-box[1]
    pad = max(8, w//100)
    x, y = max(0, w-tw-3*pad), max(0, h-th-3*pad)
    draw.rounded_rectangle((x-pad,y-pad,x+tw+pad,y+th+pad), radius=8, fill=(4,12,22,190),
                           outline=(92,232,221,240), width=2)
    draw.text((x,y), label, font=font, fill=(220,255,250,255))
    out = io.BytesIO()
    if im.mode == "RGBA": im.save(out, format="PNG")
    return out.getvalue()

def invisible_marker(raw, token):
    # Small LSB payload in RGB pixels. This is a fragile demo marker, not robust watermarking.
    im = Image.open(io.BytesIO(raw)).convert("RGB")
    payload = ("SPX3:" + token[:24]).encode("ascii")
    bits = ''.join(f'{b:08b}' for b in payload) + '00000000'
    pixels = list(im.getdata())
    capacity = len(pixels) * 3
    if len(bits) > capacity: return raw
    j = 0; changed = []
    for px in pixels:
        vals = list(px)
        for k in range(3):
            if j < len(bits):
                vals[k] = (vals[k] & 254) | int(bits[j]); j += 1
        changed.append(tuple(vals))
    im.putdata(changed)
    out = io.BytesIO(); im.save(out, format="PNG")
    return out.getvalue()

def image_screening(raw, ext):
    # Transparent, non-AI heuristic signals only. No model is bundled.
    if ext not in IMAGE_EXTS:
        return {"available": False, "note": "Image screening is unavailable for this file type."}
    try:
        im = Image.open(io.BytesIO(raw))
        width, height = im.size
        exif = bool(getattr(im, "_getexif", lambda: None)())
        fmt = im.format or ext.upper()
        return {"available": True, "type": "experimental metadata screening",
                "format": fmt, "dimensions": f"{width} × {height}",
                "metadata_present": exif,
                "signals": ["Metadata is present." if exif else "No readable EXIF metadata found.",
                            "Image dimensions and format recorded.",
                            "This does not determine whether an image is AI-generated or manipulated."],
                "verdict": "No AI verdict — heuristic only"}
    except Exception:
        return {"available": False, "note": "Could not inspect image metadata."}

def login_required(fn):
    @wraps(fn)
    def wrapper(*a, **kw):
        if not session.get("logged_in"): return jsonify(error="Please sign in first."), 401
        return fn(*a, **kw)
    return wrapper

@app.get("/")
def home():
    if not setting("password_hash"): return render_template("setup.html")
    if not session.get("logged_in"): return render_template("login.html")
    return render_template("index.html")

@app.post("/api/setup")
def setup():
    if setting("password_hash"): return jsonify(error="Setup is already complete."), 409
    password = request.json.get("password", "")
    if len(password) < 10: return jsonify(error="Use at least 10 characters."), 400
    with connect() as c: c.execute("INSERT INTO settings(k,v) VALUES('password_hash',?)",
                                    (generate_password_hash(password),))
    session["logged_in"] = True
    return jsonify(ok=True)

@app.post("/api/login")
def login():
    pw = request.json.get("password", "")
    stored = setting("password_hash")
    if stored and check_password_hash(stored, pw):
        session.clear(); session["logged_in"] = True
        return jsonify(ok=True)
    return jsonify(error="Incorrect password."), 401

@app.post("/api/logout")
def logout():
    session.clear()
    return jsonify(ok=True)

@app.get("/api/status")
def status():
    return jsonify(setup_required=not bool(setting("password_hash")), logged_in=bool(session.get("logged_in")))

@app.post("/api/protect")
@login_required
def protect():
    if "file" not in request.files: return jsonify(error="Choose a file."), 400
    f = request.files["file"]
    if not f.filename: return jsonify(error="Choose a file."), 400
    try: filename, ext = allowed_name(f.filename)
    except ValueError as e: return jsonify(error=str(e)), 400
    original = f.read(MAX_BYTES + 1)
    if not original: return jsonify(error="File is empty."), 400
    if len(original) > MAX_BYTES: return jsonify(error="Maximum file size is 15 MB."), 413

    token = uuid.uuid4().hex
    protected = original
    watermark = "not applicable"
    if ext in IMAGE_EXTS:
        try:
            protected = visible_watermark(original, token)
            protected = invisible_marker(protected, token)
            watermark = "visible token label + fragile LSB demo marker"
        except (UnidentifiedImageError, OSError):
            return jsonify(error="The selected image could not be decoded."), 400

    oh, ph = sha(original), sha(protected)
    on, ob = encrypt(original); pn, pb = encrypt(protected)
    signature = key_private().sign(signed_payload(token, filename, oh, ph))
    original_file, protected_file = token+"_original.enc", token+"_protected.enc"
    (VAULT/original_file).write_bytes(ob); (VAULT/protected_file).write_bytes(pb)
    with connect() as c:
        c.execute("""INSERT INTO assets VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
          (token, filename, ext, f.mimetype or "application/octet-stream", oh, ph,
           original_file, protected_file, base64.b64encode(on).decode(),
           base64.b64encode(pn).decode(), base64.b64encode(signature).decode(), utcnow()))
    log(token, "PROTECTED", "Encrypted originals; SHA-256 hashes and Ed25519 signature created.")
    return jsonify(token=token, filename=filename, original_sha256=oh,
                   protected_sha256=ph, signature=base64.b64encode(signature).decode(),
                   watermark=watermark, message="File protected and encrypted in local vault.")

@app.post("/api/verify")
@login_required
def verify():
    token = (request.form.get("token") or "").strip()
    if "file" not in request.files: return jsonify(error="Choose a file to verify."), 400
    candidate = request.files["file"].read(MAX_BYTES+1)
    if len(candidate) > MAX_BYTES: return jsonify(error="Maximum file size is 15 MB."), 413
    with connect() as c:
        asset = c.execute("SELECT * FROM assets WHERE token=?", (token,)).fetchone()
    if not asset:
        log(token, "VERIFY_UNKNOWN", "Unknown token.")
        return jsonify(status="unknown", message="No matching protection record."), 404
    try:
        key_public().verify(base64.b64decode(asset["signature"]),
          signed_payload(token, asset["filename"], asset["original_hash"], asset["protected_hash"]))
        signature_ok = True
    except Exception: signature_ok = False
    candidate_hash = sha(candidate)
    original_match = hmac.compare_digest(candidate_hash, asset["original_hash"])
    protected_match = hmac.compare_digest(candidate_hash, asset["protected_hash"])
    ok = signature_ok and (original_match or protected_match)
    status = "authentic" if ok else "changed"
    log(token, "VERIFY_MATCH" if ok else "VERIFY_CHANGED",
        "Exact protected/original byte match." if ok else "Hash mismatch or signature validation failed.")
    return jsonify(status=status, message=("Exact match with a registered original/protected file."
       if ok else "File differs from the registered original and protected output."),
       signature_valid=signature_ok, original_match=original_match,
       protected_match=protected_match, uploaded_sha256=candidate_hash,
       original_sha256=asset["original_hash"], protected_sha256=asset["protected_hash"])

@app.get("/api/download/<token>/<kind>")
@login_required
def download(token, kind):
    if kind not in {"original", "protected"}: return jsonify(error="Invalid download type."), 400
    with connect() as c: a = c.execute("SELECT * FROM assets WHERE token=?", (token,)).fetchone()
    if not a: return jsonify(error="Unknown token."), 404
    if kind == "original":
        blob = (VAULT/a["original_blob"]).read_bytes()
        nonce = base64.b64decode(a["original_nonce"])
    else:
        blob = (VAULT/a["protected_blob"]).read_bytes()
        nonce = base64.b64decode(a["protected_nonce"])
    try: raw = decrypt(nonce, blob)
    except Exception:
        log(token, "DECRYPT_ERROR", "Vault decryption failed.")
        return jsonify(error="Vault decryption failed. Check that data/master.key is intact."), 500
    log(token, "DOWNLOAD_"+kind.upper(), "File decrypted and downloaded by signed-in local user.")
    name = a["filename"] if kind == "original" else f"shieldpix_{a['filename'].rsplit('.',1)[0]}.png" if a["ext"] in IMAGE_EXTS else f"shieldpix_{a['filename']}"
    mime = "image/png" if kind == "protected" and a["ext"] in IMAGE_EXTS else a["mime"]
    return send_file(io.BytesIO(raw), mimetype=mime, as_attachment=True, download_name=name)

@app.post("/api/compare")
@login_required
def compare():
    token = (request.form.get("token") or "").strip()
    if "file" not in request.files: return jsonify(error="Choose a candidate image."), 400
    candidate = request.files["file"].read(MAX_BYTES+1)
    with connect() as c: a = c.execute("SELECT * FROM assets WHERE token=?", (token,)).fetchone()
    if not a: return jsonify(error="Unknown token."), 404
    if a["ext"] not in IMAGE_EXTS: return jsonify(error="Visual comparison supports image files only."), 400
    try:
        original = decrypt(base64.b64decode(a["original_nonce"]), (VAULT/a["original_blob"]).read_bytes())
        im1 = Image.open(io.BytesIO(original)).convert("RGB")
        im2 = Image.open(io.BytesIO(candidate)).convert("RGB")
        im2 = im2.resize(im1.size)
        diff = ImageChops.difference(im1, im2)
        stat = ImageStat.Stat(diff)
        mean = sum(stat.mean)/3
        # Amplified difference image for inspection; not forensic proof.
        diff = diff.point(lambda x: min(255, x*4))
        out = io.BytesIO(); diff.save(out, format="PNG")
        report_name = token+"_diff.png"; (REPORTS/report_name).write_bytes(out.getvalue())
        return jsonify(mean_pixel_difference=round(mean, 3), dimensions=f"{im1.width} × {im1.height}",
                       report_url="/api/report/"+token, note="Resizing is applied for visual comparison. This is an approximate visual aid, not proof of tampering.")
    except Exception as e:
        return jsonify(error="Could not compare these images: "+str(e)[:160]), 400

@app.get("/api/report/<token>")
@login_required
def report(token):
    p = REPORTS/(token+"_diff.png")
    if not p.exists(): return jsonify(error="No comparison report found."), 404
    return send_file(p, mimetype="image/png", as_attachment=True, download_name="shieldpix_difference.png")

@app.get("/api/audit")
@login_required
def audit():
    with connect() as c:
        rows = c.execute("SELECT token,event,detail,created_at FROM events ORDER BY id DESC LIMIT 80").fetchall()
    return jsonify(events=[dict(r) for r in rows])

@app.get("/api/public-key")
@login_required
def public_key():
    return jsonify(public_key=PUBLIC_KEY.read_text())

@app.errorhandler(413)
def too_large(_): return jsonify(error="Maximum file size is 15 MB."), 413

init()
if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)
