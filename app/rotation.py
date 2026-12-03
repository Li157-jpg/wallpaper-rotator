"""Static wallpaper rotation for one Windows display."""
import ctypes
import json
import os
import random
import re
import shutil
import time
from contextlib import contextmanager
from ctypes import wintypes
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
from threading import Lock

from PIL import Image, ImageFilter, ImageOps, UnidentifiedImageError

VERSION = "V0.29"
DATA = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "WallpaperRotator"
SETTINGS = DATA / "settings.json"
STATE = DATA / "state.json"
LIBRARY = DATA / "library"
_CACHE_MIGRATION = Lock()
CACHE = Path(__file__).resolve().parents[1] / "cache"
BUNDLED_SAMPLE = CACHE.parent / "assets" / "sample.jpg"
# Bump this when the rendered pixels change, including changes to the blur algorithm.
CACHE_FORMAT_VERSION = 3
FORMATS = {".jpeg", ".jpg", ".png", ".bmp", ".webp", ".tif", ".tiff", ".avif"}
MODES = ("顺序", "随机", "随机不重复")
DISPLAYS = ("完整显示 + 边缘渐变", "完整显示 + 边缘模糊")
VARIANTS = dict(zip(DISPLAYS, ("A", "B")))
DEFAULTS = dict(import_folder="", mode=MODES[0], display=DISPLAYS[0], minutes=15,
                running=False, collapsed=False, online_enabled=False, close_to_tray=True)
MAX_PIXELS = 50_000_000
IMAGE_ERRORS = (UnidentifiedImageError, Image.DecompressionBombError, OSError,
                ValueError, SyntaxError, EOFError)


def load_json(path, default):
    try:
        with path.open(encoding="utf-8") as stream:
            return json.load(stream)
    except FileNotFoundError:
        return default


def save_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                            delete=False) as stream:
        temporary = Path(stream.name)
        try:
            json.dump(value, stream, ensure_ascii=False)
        except BaseException:
            stream.close()
            temporary.unlink(missing_ok=True)
            raise
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def natural_key(path):
    parts = re.split(r"(\d+)", path.name.casefold())
    return tuple(int(part) if index % 2 else part
                 for index, part in enumerate(parts)), path.name


def scan_images(folder):
    return sorted((path for path in Path(folder).iterdir()
                   if path.suffix.lower() in FORMATS and path.is_file()),
                  key=natural_key)


def scan_library():
    try:
        return scan_images(LIBRARY)
    except FileNotFoundError:
        return []


def source_key(path):
    path = Path(path).resolve()
    if path == BUNDLED_SAMPLE.resolve():
        return "builtin:sample.jpg"
    return os.path.normcase(str(path))


def recorded_copy(records, source):
    name = records.get(source_key(source), "")
    if name and Path(name).name == name:
        path = LIBRARY / name
        if path.is_file() and not path.is_symlink():
            return path
    return None


def marked_sources(paths):
    records = load_json(LIBRARY / ".sources.json", {})
    return {path for path in paths if recorded_copy(records, path) is not None}


def library_origin(path):
    records = load_json(LIBRARY / ".sources.json", {})
    for key, name in records.items():
        source = Path(key)
        if name == path.name and source.is_absolute() and source.parent.is_dir():
            return source
    return None


def scan_import_folder(folder):
    folder = Path(folder).resolve()
    if folder == LIBRARY.resolve():
        raise ValueError("请选择壁纸库以外的来源文件夹")
    paths = scan_images(folder)
    return paths, marked_sources(paths)


def import_images(folder, selected):
    folder = Path(folder).resolve()
    LIBRARY.mkdir(parents=True, exist_ok=True)
    if folder == LIBRARY.resolve():
        raise ValueError("请选择壁纸库以外的来源文件夹")
    index = LIBRARY / ".sources.json"
    records = load_json(index, {})
    imported, skipped = [], []
    with TemporaryDirectory(prefix=".import-", dir=LIBRARY) as staging:
        for source in dict.fromkeys(map(Path, selected)):
            try:
                if source.resolve().parent != folder or source.suffix.lower() not in FORMATS:
                    raise ValueError("请选择来源文件夹中受支持的图片")
                existing = recorded_copy(records, source)
                if existing:
                    imported.append(existing)
                    continue
                temporary = Path(staging) / source.name
                shutil.copyfile(source, temporary)
                with open_frame(temporary):
                    pass
                destination = LIBRARY / source.name
                suffix = 2
                while True:
                    try:
                        temporary.rename(destination)
                        break
                    except FileExistsError:
                        destination = LIBRARY / f"{source.stem} ({suffix}){source.suffix}"
                        suffix += 1
                updated = records | {source_key(source): destination.name}
                try:
                    save_json(index, updated)
                except OSError:
                    destination.unlink(missing_ok=True)
                    raise
                records = updated
                imported.append(destination)
            except IMAGE_ERRORS as error:
                skipped.append(f"{source.name}: {error}")
    return imported, skipped


def install_bundled_sample():
    records = load_json(LIBRARY / ".sources.json", {})
    existing = recorded_copy(records, BUNDLED_SAMPLE)
    if existing:
        return existing
    imported, skipped = import_images(BUNDLED_SAMPLE.parent, [BUNDLED_SAMPLE])
    if not imported:
        raise ValueError("\n".join(skipped) or "找不到内置示例壁纸")
    return imported[0]


def remove_imported_image(source):
    destination = recorded_copy(load_json(LIBRARY / ".sources.json", {}), source)
    if destination is not None:
        remove_library_image(destination)


def stage_removal(source, destination):
    for attempt in range(6):
        try:
            source.rename(destination)
            return
        except OSError as error:
            if getattr(error, "winerror", None) != 32 or attempt == 5:
                raise
            time.sleep(0.05)


def remove_library_image(destination):
    group = cache_group(destination)
    index = LIBRARY / ".sources.json"
    records = load_json(index, {})
    bundled = recorded_copy(records, BUNDLED_SAMPLE)
    if bundled is not None and bundled.resolve() == destination.resolve():
        raise ValueError("内置示例壁纸不能移除")
    updated = {key: value for key, value in records.items() if value != destination.name}
    CACHE.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".remove-", dir=LIBRARY) as staging, (
        TemporaryDirectory(prefix=".remove-", dir=CACHE)
    ) as cache_staging:
        staged = Path(staging) / destination.name
        staged_group = Path(cache_staging) / group.name
        stage_removal(destination, staged)
        try:
            if group.exists():
                stage_removal(group, staged_group)
            save_json(index, updated)
        except BaseException:
            staged.rename(destination)
            if staged_group.exists():
                staged_group.rename(group)
            raise


def remove_selection(originals, variants):
    originals = set(originals)
    removed, errors = 0, []
    operations = [(path, None) for path in sorted(originals)]
    operations.extend((path, mode) for path, mode in sorted(set(variants)) if path not in originals)
    for path, mode in operations:
        try:
            if mode is None:
                remove_library_image(path)
            else:
                delete_variant(path, mode)
            removed += 1
        except (OSError, ValueError) as error:
            errors.append(f"{path.name}: {error}")
    return removed, errors


def change_imports(folder, selected, visible_paths, remove=False):
    unprepared = []
    if remove:
        remove_imported_image(selected[0])
        changed, skipped = 1, []
    else:
        imported, skipped = import_images(folder, selected)
        changed = len(imported)
        if imported:
            size = screen_size()
            for path in imported:
                for display in available_displays(path):
                    try:
                        prepare_bitmap(path, display, size)
                    except (OSError, ValueError) as error:
                        unprepared.append(f"{path.name}-{VARIANTS[display]}: {error}")
    return changed, skipped, marked_sources(visible_paths), unprepared


def open_frame(path, max_size=None):
    if path.suffix.lower() not in FORMATS:
        raise ValueError("不支持的图片格式")
    with Image.open(path) as source:
        if source.format == "GIF" or source.width * source.height > MAX_PIXELS:
            raise ValueError("不支持的图片格式或图片过大")
        source.seek(0)
        if max_size:
            source.thumbnail(max_size, Image.Resampling.LANCZOS)
        frame = ImageOps.exif_transpose(source).convert("RGBA")
        if not frame.getchannel("A").getbbox():
            raise ValueError("图片完全透明")
        return frame


def edge_background(frame, size, position):
    """Interpolate visible colors sampled along the four edges."""
    sample = frame.copy()
    sample.thumbnail((96, 96), Image.Resampling.BOX)
    width, height = sample.size
    pixels = sample.load()
    alpha_box = sample.getchannel("A").getbbox()
    if not alpha_box:
        return Image.new("RGBA", size, "black")
    first = next(pixel[:3] for pixel in sample.getdata() if pixel[3])
    left, top, right, bottom = alpha_box

    def sample_line(points):
        visible = [pixels[x, y] for x, y in points if pixels[x, y][3] >= 16]
        if not visible:
            return first
        return tuple(sum(pixel[channel] for pixel in visible) // len(visible)
                     for channel in range(3))

    depth_x = max(1, round((right - left) * .05))
    depth_y = max(1, round((bottom - top) * .05))
    sides = [
        [sample_line((x, y) for x in range(left, left + depth_x)) for y in range(height)],
        [sample_line((x, y) for x in range(right - depth_x, right)) for y in range(height)],
        [sample_line((x, y) for y in range(top, top + depth_y)) for x in range(width)],
        [sample_line((x, y) for y in range(bottom - depth_y, bottom)) for x in range(width)],
    ]
    canvas_width, canvas_height = size
    grid_width = max(1, round(canvas_width * 128 / max(size)))
    grid_height = max(1, round(canvas_height * 128 / max(size)))
    x0, y0 = position
    colors = []
    for row in range(grid_height):
        y = (row + .5) * canvas_height / grid_height
        v = (y - y0) / frame.height
        sy = min(height - 1, max(0, int(v * height)))
        for column in range(grid_width):
            x = (column + .5) * canvas_width / grid_width
            u = (x - x0) / frame.width
            sx = min(width - 1, max(0, int(u * width)))
            distances = (abs(u), abs(1 - u), abs(v), abs(1 - v))
            weights = [1 / (.08 + distance) ** 3 for distance in distances]
            samples = (sides[0][sy], sides[1][sy], sides[2][sx], sides[3][sx])
            total = sum(weights)
            shade = 1 - min(.18, max(0, -u, u - 1, -v, v - 1) * .16)
            colors.append(tuple(round(shade * sum(color[channel] * weight
                                                  for color, weight in zip(samples, weights))
                                      / total) for channel in range(3)))
    background = Image.new("RGB", (grid_width, grid_height))
    background.putdata(colors)
    return background.filter(ImageFilter.GaussianBlur(2)).resize(
        size, Image.Resampling.BICUBIC).convert("RGBA")


def blurred_edges(frame, size, position):
    """Fill each gap with its source edge strip in the original orientation."""
    average = frame.resize((1, 1), Image.Resampling.BOX).getpixel((0, 0))
    base = Image.new("RGBA", size, average[:3] + (255,))
    # The background also shows through transparent pixels in the foreground.
    base.alpha_composite(ImageOps.fit(frame, size, Image.Resampling.BILINEAR))
    x, y = position
    width, height = frame.size
    right, bottom = x + width, y + height
    for gap, horizontal, before in (
        (x, True, True), (size[0] - right, True, False),
        (y, False, True), (size[1] - bottom, False, False),
    ):
        if gap <= 0:
            continue
        if horizontal:
            depth = min(gap, width)
            start = 0 if before else width - depth
            strip = frame.crop((start, 0, start + depth, height))
            area = (gap, height)
            offset = (0 if before else right, y)
        else:
            depth = min(gap, height)
            start = 0 if before else height - depth
            strip = frame.crop((0, start, width, start + depth))
            area = (width, gap)
            offset = (x, 0 if before else bottom)
        if strip.size != area:
            strip = strip.resize(area, Image.Resampling.BILINEAR)
        base.alpha_composite(strip, offset)
    # Blur a smaller canvas, with a radius proportional to screen size.
    base.thumbnail((640, 640), Image.Resampling.LANCZOS)
    return base.filter(ImageFilter.GaussianBlur(max(base.size) * .025)).resize(
        size, Image.Resampling.BICUBIC
    )


def render(frame, display, size):
    scale = min(size[0] / frame.width, size[1] / frame.height)
    frame = frame.resize((max(1, round(frame.width * scale)),
                          max(1, round(frame.height * scale))),
                         Image.Resampling.LANCZOS)
    position = ((size[0] - frame.width) // 2, (size[1] - frame.height) // 2)
    if display == DISPLAYS[0]:
        base = edge_background(frame, size, position)
    else:
        base = blurred_edges(frame, size, position)
    base.alpha_composite(frame, position)
    return base.convert("RGB")


def cache_group_paths(source):
    if source.is_symlink() or source.resolve().parent != LIBRARY.resolve():
        raise ValueError("所选文件不在壁纸库中")
    digest = sha256(os.path.normcase(str(source.resolve())).encode("utf-8")).hexdigest()
    name = source.name
    if len(name.encode("utf-16-le")) > 160:
        # The full digest disambiguates names whose readable prefix must be shortened.
        stem = source.stem.encode("utf-16-le")[:120].decode("utf-16-le", errors="ignore")
        name = stem + source.suffix[:12]
        identifier = digest
    else:
        identifier = digest[:8]
    return CACHE / f"{name}__{identifier}", CACHE / digest


def cache_group(source):
    group, legacy = cache_group_paths(source)
    for path in (group, legacy):
        if path.resolve().parent != CACHE.resolve() or path.is_symlink():
            raise ValueError("成品目录无效")
    with _CACHE_MIGRATION:
        if legacy.is_dir() and not group.exists():
            # Keep the directory, bitmap names and removal markers together.
            stage_removal(legacy, group)
    return group


def locate_current_bitmap(source, bitmap):
    if bitmap.is_file():
        return bitmap
    match = next((parent for parent in bitmap.parents if parent.name == "cache"), None)
    relative = bitmap.relative_to(match) if match else Path(bitmap.name)
    moved = CACHE / relative
    if moved.is_file():
        return moved
    try:
        group, legacy = cache_group_paths(source)
    except ValueError:
        return bitmap
    if relative.parts[0] == legacy.name:
        return group.joinpath(*relative.parts[1:])
    return bitmap


def variant_path(source, display):
    group = cache_group(source)
    variant = group / VARIANTS[display]
    if variant.resolve().parent != group.resolve() or variant.is_symlink():
        raise ValueError("成品目录无效")
    return variant


def available_displays(source):
    group = cache_group(source)
    return [display for display, suffix in VARIANTS.items()
            if not (group / f".removed-{suffix}").is_file()]


def delete_variant(source, display):
    variant = variant_path(source, display)
    variant.parent.mkdir(parents=True, exist_ok=True)
    marker = variant.parent / f".removed-{VARIANTS[display]}"
    if marker.is_file():
        return
    with TemporaryDirectory(prefix=".remove-", dir=variant.parent) as staging:
        staged = Path(staging) / variant.name
        if variant.exists():
            stage_removal(variant, staged)
        try:
            marker.touch(exist_ok=False)
        except OSError:
            if staged.exists():
                staged.rename(variant)
            raise


def cache_path(source, file_info, display, size):
    key = (
        CACHE_FORMAT_VERSION, os.path.normcase(str(source)),
        file_info.st_size, file_info.st_mtime_ns, file_info.st_ctime_ns,
        display, size,
    )
    digest = sha256(json.dumps(key).encode("utf-8")).hexdigest()
    return variant_path(source, display) / digest / f"{source.stem}-{VARIANTS[display]}.bmp"


def save_bitmap(image, output):
    output.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=output.parent, suffix=".tmp", delete=False) as stream:
        temporary = Path(stream.name)
        try:
            image.save(stream, format="BMP")
        except BaseException:
            stream.close()
            temporary.unlink(missing_ok=True)
            raise
    try:
        temporary.replace(output)
    finally:
        temporary.unlink(missing_ok=True)


class SourceImageError(ValueError):
    """The input image is unavailable or cannot be decoded."""


class PreviewChangedError(ValueError):
    """The rendered image has changed since it was previewed."""


def cached_bitmap(source, display, size):
    if display not in available_displays(source):
        return None
    path = cache_path(source, source.stat(), display, size)
    return path if path.is_file() else None


def regenerate_variant(source, display, size):
    bitmap = prepare_bitmap(source, display, size, restore=True)
    (cache_group(source) / f".removed-{VARIANTS[display]}").unlink(missing_ok=True)
    return bitmap


def prepare_bitmap(source, display, size, *, restore=False):
    display = normalize_display(display)
    try:
        if not restore and display not in available_displays(source):
            raise ValueError("该版本已删除")
        output = cache_path(source, source.stat(), display, size)
        if output.is_file():
            return output
        frame = open_frame(source)
        if cache_path(source, source.stat(), display, size) != output:
            raise ValueError("图片在读取时发生变化")
    except IMAGE_ERRORS as error:
        raise SourceImageError(str(error)) from error
    save_bitmap(render(frame, display, size), output)
    return output


def configure_dpi():
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except AttributeError:
        ctypes.windll.user32.SetProcessDPIAware()


def screen_size():
    user = ctypes.windll.user32
    return user.GetSystemMetrics(0), user.GetSystemMetrics(1)


def set_wallpaper(path):
    user = ctypes.WinDLL("user32", use_last_error=True)
    setter = user.SystemParametersInfoW
    setter.argtypes = [wintypes.UINT, wintypes.UINT, wintypes.LPCWSTR, wintypes.UINT]
    setter.restype = wintypes.BOOL
    if not setter(20, 0, str(path), 3):
        raise ctypes.WinError(ctypes.get_last_error())


@contextmanager
def rotation_lock():
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
    kernel.CreateMutexW.restype = wintypes.HANDLE
    kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel.WaitForSingleObject.restype = wintypes.DWORD
    kernel.ReleaseMutex.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel.CreateMutexW(None, False, r"Local\WallpaperRotator.V01")
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        status = kernel.WaitForSingleObject(handle, 0)
        if status == 258:
            raise RuntimeError("正在更换壁纸")
        if status not in (0, 128):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            yield
        finally:
            kernel.ReleaseMutex(handle)
    finally:
        kernel.CloseHandle(handle)


def candidate_order(names, mode, record):
    last = record.get("last")
    if mode == MODES[0]:
        start = (names.index(last) + 1) % len(names) if last in names else 0
        return names[start:] + names[:start], []
    if mode == MODES[2] and record.get("mode") == mode:
        pending = [name for name in record.get("pending", []) if name in names]
        if pending:
            fallback = [name for name in names if name not in pending]
            random.shuffle(fallback)
            if last in fallback:
                fallback.remove(last)
                fallback.append(last)
            return pending + fallback, pending
    shuffled = [name for name in names if name != last]
    random.shuffle(shuffled)
    if last in names:
        shuffled.append(last)
    if mode == MODES[2] and len(shuffled) > 2 and last in names:
        index = random.randrange(1, len(shuffled))
        shuffled[index], shuffled[-1] = shuffled[-1], shuffled[index]
    return shuffled, shuffled if mode == MODES[2] else []


def rotate_once(settings, selected=None, preview_bitmap=None):
    folder = LIBRARY.resolve()
    mode = settings["mode"]
    with rotation_lock():
        state = load_json(STATE, {"folders": {}})
        key = os.path.normcase(str(folder))
        record = state["folders"].get(key, {})
        paths = {path.name: path for path in scan_library()}
        if not paths:
            raise ValueError("壁纸库为空，请先导入图片")
        if selected and (selected.parent.resolve() != folder or selected.name not in paths):
            raise ValueError("所选图片已经不在当前图片库中")
        order, pending = candidate_order(list(paths), mode, record)
        if selected:
            order = [selected.name]
        skipped = []
        preferred = normalize_display(settings["display"])
        size = screen_size()
        for name in order:
            path = paths[name]
            try:
                available = available_displays(path)
                if not available:
                    raise SourceImageError("该图片的成品都已删除")
                display = preferred if selected or preferred in available else available[0]
                output = prepare_bitmap(path, display, size)
            except (SourceImageError, ValueError) as error:
                skipped.append(f"{name}: {error}")
                continue
            if preview_bitmap is not None and output != preview_bitmap:
                raise PreviewChangedError("壁纸效果已更新，请查看新预览后再应用。")
            set_wallpaper(output)

            remaining = [item for item in pending if item != name
                         and item not in order[:order.index(name)]]
            state["folders"][key] = dict(last=name, mode=mode, pending=remaining)
            state["current"] = dict(original=str(path), bitmap=str(output), display=display)
            warning = ""
            try:
                save_json(STATE, state)
            except OSError as error:
                warning = f"壁纸已更换，轮换进度未保存：{error}"
            return state["current"], skipped, warning
        raise ValueError("没有可解码的图片\n" + "\n".join(skipped[:5]))


def normalize_display(display):
    return display if display in DISPLAYS else DISPLAYS[0]

