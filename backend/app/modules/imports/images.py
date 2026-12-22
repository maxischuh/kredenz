"""Validate raster images without network requests; strip display metadata."""
import base64
import binascii
from io import BytesIO
import warnings

from PIL import Image, ImageOps, UnidentifiedImageError
from app.modules.imports.parser import ImportFailure, ParsedRecipe, limit


def _image_data(raw: object, maximum_pixels: int, verify_pixels: bool = False):
    if not isinstance(raw, str):
        raise ValueError('Invalid image value')
    data = base64.b64decode(raw, validate=True)
    with warnings.catch_warnings():
        warnings.simplefilter('ignore', Image.DecompressionBombWarning)
        try:
            with Image.open(BytesIO(data)) as image:
                if image.format not in {'JPEG','PNG','WEBP','GIF'} or image.width <= 0 or image.height <= 0:
                    raise ValueError('Unsupported raster image')
                if image.width * image.height > maximum_pixels:
                    limit('image_pixels', maximum_pixels)
                image.verify()
        except Image.DecompressionBombError:
            limit('image_pixels', maximum_pixels)
    if verify_pixels:
        with Image.open(BytesIO(data)) as decoded:
            decoded.load()
    return data


def validate_images(parsed: ParsedRecipe, maximum_pixels: int) -> list[str]:
    images = parsed.raw.get('images', [])
    if not isinstance(images, list):
        return ['INVALID_IMAGE']
    result = []
    for value in images:
        try:
            _image_data(value, maximum_pixels, verify_pixels=True)
        except ImportFailure:
            raise
        except (ValueError, binascii.Error, OSError, UnidentifiedImageError, SyntaxError):
            result.append('INVALID_IMAGE')
    return result


def display_images(parsed: ParsedRecipe, maximum_pixels: int):
    images = parsed.raw.get('images', [])
    if not isinstance(images, list):
        return
    for position, value in enumerate(images):
        try:
            data = _image_data(value, maximum_pixels)
            with Image.open(BytesIO(data)) as original:
                oriented = ImageOps.exif_transpose(original)
                mode = 'RGBA' if 'A' in oriented.getbands() or 'transparency' in oriented.info else 'RGB'
                pixels = oriented.convert(mode)
                clean = Image.frombytes(mode, pixels.size, pixels.tobytes())
                format_name, suffix, mime = ('PNG','png','image/png') if mode == 'RGBA' else ('JPEG','jpg','image/jpeg')
                full = BytesIO(); clean.save(full, format=format_name, **({'quality':90} if format_name == 'JPEG' else {}))
                thumbnail = clean.copy(); thumbnail.thumbnail((480,480))
                small = BytesIO(); thumbnail.save(small, format=format_name, **({'quality':85} if format_name == 'JPEG' else {}))
                yield position, suffix, mime, full.getvalue(), small.getvalue()
        except ImportFailure:
            raise
        except (ValueError, binascii.Error, OSError, UnidentifiedImageError, SyntaxError):
            continue
