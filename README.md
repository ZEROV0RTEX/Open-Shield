# PixProof
**Your photo, your proof.** PixProof keeps a signed, encrypted record of your original pictures, lets you check whether a file has changed, and includes handy photo editing tools and an AI detection estimate. Built by Team Zero Vortex.
# PixProof
Protect, prove and check your photos.

## Features
- Evidence vault: encrypted, signed copies of your photos, with verify and compare
- Remove camera stamp, upscale, watermark and change file size
- AI detection estimate (uses Sightengine)

## Limits
PixProof does not stop AI editing. AI detection results are estimates, not proof.
It is built to run on your own computer; the vault has no password.

## Run
    pip install -r requirements.txt
    python app.py

Open http://127.0.0.1:5000.
For AI detection, set SE_USER and SE_SECRET to your Sightengine keys first.

Team Zero Vortex
