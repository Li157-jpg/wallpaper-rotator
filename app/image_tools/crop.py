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


def constrain_box(box, size, ratio=None, by_height=False):
    image_width, image_height = size
    width = max(1, min(image_width, box.width))
    height = max(1, min(image_height, box.height))
    if ratio:
        requested = height * ratio if by_height else width
        exact_width = min(image_width, image_height * ratio, requested)
        width = max(1, round(exact_width))
        height = max(1, min(image_height, round(exact_width / ratio)))
    x = max(0, min(image_width - width, box.x))
    y = max(0, min(image_height - height, box.y))
    return CropBox(x, y, width, height)


def crop_image(path, box):
    image = open_image(path)
    if constrain_box(box, image.size) != box:
        raise ValueError("裁剪框必须完整位于原图内")
    crop = image.crop((box.x, box.y, box.x + box.width, box.y + box.height))
    result = Image.new("RGBA", crop.size, "white")
    result.alpha_composite(crop)
    return result.convert("RGB")
