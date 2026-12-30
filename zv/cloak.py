"""Tiny pixel changes that try to mislead a Stable Diffusion image encoder."""
"""Encoder attack based on MIT's PhotoGuard (github.com/MadryLab/photoguard)."""
import importlib.util
import numpy as np
from PIL import Image

_vae = None

def available():
    return all(importlib.util.find_spec(m) for m in ("torch", "diffusers"))

def protect(img, eps=0.06, steps=None):
    if not available():
        return img, {"cloak": "unavailable"}
    import torch
    import torch.nn.functional as F
    from diffusers import AutoencoderKL
    global _vae
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    steps = steps or (1000 if dev == "cuda" else 100)
    if _vae is None:
        _vae = AutoencoderKL.from_pretrained("stabilityai/sd-vae-ft-mse").to(dev).eval().requires_grad_(False)

    def resize(t, size):
        return F.interpolate(t, size=size, mode="bilinear", align_corners=False)

    arr = np.array(img, dtype=np.float32) / 127.5 - 1
    x = resize(torch.from_numpy(arr).permute(2, 0, 1)[None].to(dev), (512, 512))
    target = _vae.encode(torch.zeros_like(x)).latent_dist.mean   # plain grey image
    delta = (torch.rand_like(x) * 2 - 1) * eps

    for i in range(steps):
        delta.requires_grad_(True)
        z = _vae.encode((x + delta).clamp(-1, 1)).latent_dist.mean
        grad, = torch.autograd.grad((z - target).norm(), delta)
        step = 0.02 - (0.02 - 0.0002) * i / steps                # shrinks over time
        delta = (delta.detach() - step * grad.sign()).clamp(-eps, eps)

    d = resize(delta, (img.height, img.width))[0].permute(1, 2, 0).cpu().numpy()
    out = np.array(img, dtype=np.float32) + d * 127.5
    return Image.fromarray(np.clip(out, 0, 255).round().astype(np.uint8)), {"cloak": "on"}
