import io
import numpy as np
from PIL import Image, ImageChops

def ela(img):
    """Error level analysis: how much the image changes when re-saved as JPEG."""
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=90)
    diff = np.array(ImageChops.difference(img, Image.open(buf).convert("RGB")))
    return round(float(diff.mean()), 3), int(diff.max())
