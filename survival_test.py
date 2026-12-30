"""OpenShield survival test: does the shield still hold after a photo is shared?
The protection idea builds on MIT's PhotoGuard research."""
import io
import gradio as gr
import torch
from PIL import Image, ImageOps
from diffusers import StableDiffusionImg2ImgPipeline
from zv import cloak

if not torch.cuda.is_available():
    raise SystemExit("This needs an NVIDIA GPU (or Google Colab with a GPU).")

pipe = StableDiffusionImg2ImgPipeline.from_pretrained(
    "stable-diffusion-v1-5/stable-diffusion-v1-5", torch_dtype=torch.float16).to("cuda")


def jpeg(img):
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=75)
    return Image.open(buf).convert("RGB")


def resized(img):
    return img.resize((384, 384)).resize((512, 512))


def run(photo, prompt):
    if photo is None:
        raise gr.Error("Upload a photo first.")
    original = ImageOps.fit(photo.convert("RGB"), (512, 512))
    shielded, _ = cloak.protect(original)
    cases = [("No shield", original), ("Shielded", shielded),
             ("Shielded, then JPEG", jpeg(shielded)),
             ("Shielded, then resized", resized(shielded))]
    results = []
    for name, source in cases:
        out = pipe(prompt, image=source, strength=0.5,
                   generator=torch.Generator("cuda").manual_seed(1)).images[0]
        results.append((out, name))
    return results


gr.Interface(
    fn=run,
    inputs=[gr.Image(type="pil", label="Your photo"),
            gr.Textbox(label="Edit prompt", value="man in a metro station")],
    outputs=gr.Gallery(label="AI edits", columns=4),
    title="OpenShield Survival Test by Zero Vortex",
    description="See whether the shield still works after a photo is compressed or resized.",
).launch()
