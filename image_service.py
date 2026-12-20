import uuid
import warnings
from collections import Counter
from pathlib import Path

from PIL import Image, UnidentifiedImageError
from werkzeug.utils import secure_filename


class InvalidRoomImage(ValueError):
    pass


def save_room_image(file_storage, upload_folder, allowed_extensions):
    original_name = secure_filename(file_storage.filename or "")
    extension = Path(original_name).suffix.lower().lstrip(".")
    if extension not in allowed_extensions:
        raise InvalidRoomImage("Choose a JPG, JPEG, or PNG image.")

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            image = Image.open(file_storage.stream)
            image.verify()
            file_storage.stream.seek(0)
            image = Image.open(file_storage.stream)
            if image.format not in {"JPEG", "PNG"}:
                raise InvalidRoomImage("The image contents must be a valid JPG or PNG.")
            image.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, Image.DecompressionBombWarning) as error:
        raise InvalidRoomImage("That file could not be read as a valid image.") from error

    if image.width < 100 or image.height < 100:
        raise InvalidRoomImage("Use an image at least 100 pixels wide and tall.")

    destination = Path(upload_folder)
    destination.mkdir(parents=True, exist_ok=True)
    safe_extension = "jpg" if image.format == "JPEG" else "png"
    filename = "{}.{}".format(uuid.uuid4().hex, safe_extension)
    image.convert("RGB").save(destination / filename, format="JPEG", quality=88) if safe_extension == "jpg" else image.save(destination / filename, format="PNG", optimize=True)
    return {
        "filename": filename,
        "original_name": original_name,
        "mime_type": "image/jpeg" if safe_extension == "jpg" else "image/png",
        "width": image.width,
        "height": image.height,
    }


def extract_dominant_colors(image_path, count=6):
    with Image.open(image_path) as image:
        image = image.convert("RGB")
        image.thumbnail((180, 180))
        resized = image.resize((90, 90))
        get_data = getattr(resized, "get_flattened_data", None)
        pixels = list(get_data()) if get_data else list(resized.getdata())
    quantized = [(r // 32 * 32, g // 32 * 32, b // 32 * 32) for r, g, b in pixels]
    colors = []
    for (r, g, b), frequency in Counter(quantized).most_common(count * 3):
        hex_code = "#{:02X}{:02X}{:02X}".format(r, g, b)
        if hex_code not in [item["hex"] for item in colors]:
            colors.append({"name": "Room color", "hex": hex_code, "rgb": "rgb({}, {}, {})".format(r, g, b), "frequency": frequency})
        if len(colors) == count:
            break
    return colors
