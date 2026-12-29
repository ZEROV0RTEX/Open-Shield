"""PhotoGuard-style encoder attack. Needs torch and diffusers; skipped without them."""
import importlib.util
import numpy as np
from PIL import Image

_vae = None

def available():
    return all(importlib.util.find_spec(m) for m in ("torch", "diffusers"))

def protect(img, eps=0.06, steps=40):
    if not available():
        return img, {"cloak": "unavailable"}
    import torch
    from diffusers import AutoencoderKL
    global _vae
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    if _vae is None:
        _vae = AutoencoderKL.from_pretrained("stabilityai/sd-vae-ft-mse").to(dev).eval().requires_grad_(False)
    small = np.array(img.resize((512, 512)), dtype=np.float32) / 127.5 - 1
    x = torch.from_numpy(small).permute(2, 0, 1)[None].to(dev)
    target = _vae.encode(torch.zeros_like(x)).latent_dist.mean  # a plain grey image
    delta = torch.zeros_like(x, requires_grad=True)
    for _ in range(steps):
        z = _vae.encode((x + delta).clamp(-1, 1)).latent_dist.mean
        grad, = torch.autograd.grad((z - target).pow(2).mean(), delta)
        with torch.no_grad():
            delta -= (eps / 10) * grad.sign()
            delta.clamp_(-eps, eps)
    d = torch.nn.functional.interpolate(delta.detach(), size=(img.height, img.width), mode="bilinear")
    out = np.array(img, dtype=np.float32) + d[0].permute(1, 2, 0).cpu().numpy() * 127.5
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8)), {"cloak": "on"}
