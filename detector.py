import os, requests
from flask import Blueprint, request, jsonify

detect_bp = Blueprint("detector", __name__)

@detect_bp.post("/api/aicheck")
def aicheck():
    f = request.files.get("photo")
    user, secret = os.environ.get("SE_USER"), os.environ.get("SE_SECRET")
    if not f:
        return jsonify(error="Choose a photo first."), 400
    if not user or not secret:
        return jsonify(error="Detector keys are not set."), 500
    try:
        r = requests.post("https://api.sightengine.com/1.0/check.json",
            files={"media": (f.filename, f.stream, f.mimetype)},
            data={"models": "genai", "api_user": user, "api_secret": secret},
            timeout=30).json()
        score = r["type"]["ai_generated"]
    except Exception:
        return jsonify(error="The detector could not check this photo."), 502
    return jsonify(ai=round(score * 100), real=round(100 - score * 100))
