import base64, io, os, random
from flask import Flask, jsonify, request, send_from_directory
from PIL import Image, UnidentifiedImageError
from zv import cloak, forensics, hashing, watermark
from shieldpix import bp as vault_bp
from detector import detect_bp

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024 * 1024
MAX_SIDE = 2048
app.register_blueprint(vault_bp)
app.register_blueprint(detect_bp)

@app.errorhandler(413)
def too_large(_):
    return jsonify(error="File is too large. Maximum is 15 MB."), 413

def load(file):
    try:
        img = Image.open(file.stream)
        img.load()
    except (UnidentifiedImageError, OSError):
        return None
    if img.format not in ("PNG", "JPEG", "WEBP"):
        return None
    img = img.convert("RGB")
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    return img

@app.get("/")
def index():
    return send_from_directory(app.root_path, "index.html")

@app.get("/<any('sample3.css', 'script.js', 'vault.js'):name>")
def asset(name):
    return send_from_directory(app.root_path, name)
@app.get("/api/health")
def health():
    return jsonify(status="ok", cloak_available=cloak.available())

@app.post("/api/analyze")
def analyze():
    f = request.files.get("photo")
    img = load(f) if f else None
    if img is None:
        return jsonify(error="Please upload a PNG, JPG or WEBP photo."), 400
    wm_id, conf = watermark.extract(img)
    mean, mx = forensics.ela(img)
    return jsonify(watermark_found=bool(conf > 0.5 and hashing.by_wm(wm_id)), ela_mean=mean, ela_max=mx,
                   note="Hints only. This is not a deepfake detector and cannot prove an image is real or fake.")

@app.post("/api/protect")
def protect():
    f = request.files.get("photo")
    img = load(f) if f else None
    if img is None:
        return jsonify(error="Please upload a PNG, JPG or WEBP photo."), 400
    original = io.BytesIO(); img.save(original, "PNG")    
    out, info = (img, {"cloak": "off"}) if request.form.get("cloak") == "off" else cloak.protect(img, eps=request.form.get("strength", 8, type=int) / 127.5)
    wm_id = random.getrandbits(31)
    out = watermark.embed(out, wm_id)
    buf = io.BytesIO(); out.save(buf, "PNG")
    h = hashing.sha256(buf.getvalue())
    hashing.register(h, hashing.sha256(original.getvalue()), wm_id)
    info.update(sha256=h, image="data:image/png;base64," + base64.b64encode(buf.getvalue()).decode())
    return jsonify(info)

@app.post("/api/verify")
def verify():
    f = request.files.get("photo")
    raw = f.read() if f else b""
    f.stream.seek(0) if f else None
    img = load(f) if f else None
    if img is None:
        return jsonify(error="Please upload a PNG, JPG or WEBP photo."), 400
    h = hashing.sha256(raw)
    if hashing.by_hash(h):
        return jsonify(verdict="original", message="Exact protected file issued by ZeroVortex. Not changed by even one pixel.")
    wm_id, conf = watermark.extract(img)
    if conf > 0.5 and hashing.by_wm(wm_id):
        return jsonify(verdict="modified", confidence=round(conf, 2),
                       message="Derived from a ZeroVortex-protected photo but the file was changed (edited, resized or recompressed).")
    return jsonify(verdict="unknown", message="No ZeroVortex proof found. This does not prove the image is fake, only that it is not one of ours.")

if __name__ == "__main__":
    app.run(debug=False)
