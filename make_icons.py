"""Original app icon: a price tag with a heart."""
from PIL import Image, ImageDraw

def icon(size):
    s = 1024
    im = Image.new("RGB", (s, s), "#0a3f86")
    d = ImageDraw.Draw(im)
    d.polygon([(210, 420), (512, 190), (814, 420), (814, 820), (210, 820)], fill="white")
    d.ellipse([472, 300, 552, 380], fill="#0a3f86")
    d.ellipse([350, 470, 522, 642], fill="#c4122f")
    d.ellipse([502, 470, 674, 642], fill="#c4122f")
    d.polygon([(360, 592), (664, 592), (512, 750)], fill="#c4122f")
    im.resize((size, size), Image.LANCZOS).save(f"site/icon-{size}.png")

for n in (180, 192, 512):
    icon(n)
