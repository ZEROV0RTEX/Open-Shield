"""31-bit ID hidden in one DCT coefficient of each 8x8 brightness block."""
import numpy as np
from PIL import Image

N, BITS, STEP = 8, 31, 28.0
k = np.arange(N)
D = np.sqrt(2 / N) * np.cos(np.pi * (2 * k[None, :] + 1) * k[:, None] / (2 * N))
D[0] /= np.sqrt(2)
B = np.outer(D[3], D[2])  # basis pattern of the chosen coefficient

def _blocks(y):
    h, w = (s // N * N for s in y.shape)
    return y[:h, :w].reshape(h // N, N, w // N, N).swapaxes(1, 2)

def embed(img, wm_id):
    ycc = np.array(img.convert("YCbCr"), dtype=float)
    blocks = _blocks(ycc[..., 0])  # a view: edits change ycc
    rows, cols = blocks.shape[:2]
    bits = (wm_id >> (np.arange(rows * cols) % BITS)) & 1
    c = (blocks * B).sum((2, 3))
    offset = bits.reshape(rows, cols) * STEP / 2
    target = np.round((c - offset) / STEP) * STEP + offset
    blocks += (target - c)[..., None, None] * B
    out = np.clip(ycc.round(), 0, 255).astype(np.uint8)
    return Image.fromarray(out, "YCbCr").convert("RGB")

def extract(img):
    y = np.array(img.convert("YCbCr"), dtype=float)[..., 0]
    c = (_blocks(y) * B).sum((2, 3)).ravel()
    if c.size < BITS * 3:
        return 0, 0.0
    bits = (np.round(c / (STEP / 2)).astype(int) % 2)
    share = np.array([bits[i::BITS].mean() for i in range(BITS)])
    wm_id = sum(1 << i for i in range(BITS) if share[i] > 0.5)
    return wm_id, float(np.mean(np.abs(share - 0.5)) * 2)
