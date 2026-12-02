from dataclasses import dataclass

from PIL import Image, ImageOps


@dataclass(frozen=True)
class CropBox:
    x: int
    y: int
    width: int
    height: int


def open_image(path):
    with Image.open(path) as source:
        return ImageOps.exif_transpose(source).convert("RGBA")


def canvas_bounds(size):
    width, height = size
    limit = max(size)
    return -((limit - width) // 2), -((limit - height) // 2), limit, limit


def constrain_box(box, size, ratio=None, by_height=False):
    """Clamp to the centered square while allowing white padding outside the image."""
    left, top, limit, _ = canvas_bounds(size)
    width = max(1, min(limit, box.width))
    height = max(1, min(limit, box.height))
    if ratio:
        width = height * ratio if by_height else width
        width = max(1, round(min(limit, limit * ratio, width)))
        height = max(1, min(limit, round(width / ratio)))
    x = max(left, min(left + limit - width, box.x))
    y = max(top, min(top + limit - height, box.y))
    return CropBox(x, y, width, height)


def crop_image(path, box):
    image = open_image(path)
    if min(box.width, box.height) < 1 or max(box.width, box.height) > max(image.size):
        raise ValueError("裁剪框的宽和高必须在原图最长边范围内")
    result = Image.new("RGBA", (box.width, box.height), "white")
    area = (max(0, box.x), max(0, box.y),
            min(image.width, box.x + box.width), min(image.height, box.y + box.height))
    if area[0] < area[2] and area[1] < area[3]:
        result.alpha_composite(image.crop(area), (area[0] - box.x, area[1] - box.y))
    return result.convert("RGB")
