import os
from datetime import date
from pathlib import Path
from tempfile import NamedTemporaryFile


class VersionLimitError(ValueError):
    def __init__(self):
        super().__init__("当前壁纸版本已达上限，请先删除当前壁纸历史版本！")


def save_versioned(image, original_name, directory, day=None):
    directory = Path(directory)
    original = Path(original_name)
    suffix = original.suffix.lower()
    formats = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG", ".webp": "WEBP",
               ".bmp": "BMP", ".tif": "TIFF", ".tiff": "TIFF"}
    if suffix not in formats:
        suffix = ".png"
    prefix = f"{original.stem}_{(day or date.today()):%Y%m%d}"
    with NamedTemporaryFile(dir=directory, suffix=".tmp", delete=False) as stream:
        temporary = Path(stream.name)
    try:
        image.save(temporary, format=formats[suffix])
        for sequence in range(1, 1000):
            output = directory / f"{prefix}{sequence:03d}{suffix}"
            try:
                if os.name == "nt":
                    temporary.rename(output)
                else:
                    os.link(temporary, output)
                return output
            except FileExistsError:
                continue
        raise VersionLimitError()
    finally:
        temporary.unlink(missing_ok=True)
