"""The desktop copy of the server's screenshot preview format."""
from io import BytesIO

from PIL import Image, ImageOps


EDGE = 960
MAX_PIXELS = 32_000_000
MAX_BYTES = 2 * 1024 * 1024


def compressed(image):
    if image.width * image.height > MAX_PIXELS or getattr(image, "is_animated", False):
        raise ValueError("截图尺寸过大或为动画。")
    reduced = ImageOps.exif_transpose(image)
    reduced.thumbnail((EDGE, EDGE), Image.Resampling.LANCZOS)
    output = BytesIO()
    reduced.convert("RGB").save(output, "WEBP", quality=82, method=4)
    return output.getvalue()


def as_webp(source):
    """Keep already-compressed bytes intact, including when the user downloads."""
    with Image.open(source, formats=("PNG", "JPEG", "WEBP")) as image:
        if image.format == "WEBP" and max(image.size) <= EDGE and not image.is_animated:
            image.load()
            source.seek(0)
            data = source.read(MAX_BYTES + 1)
            if len(data) <= MAX_BYTES:
                return data
        return compressed(image)
