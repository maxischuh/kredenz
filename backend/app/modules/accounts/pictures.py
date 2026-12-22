"""Turn an uploaded photo into a small square JPEG without its metadata."""
from io import BytesIO
import warnings

from PIL import Image, ImageOps

from app.core.errors import fail

SIZE = 256


def avatar_picture(data: bytes, maximum_pixels: int) -> bytes:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', Image.DecompressionBombWarning)
            with Image.open(BytesIO(data), formats=['JPEG', 'PNG', 'WEBP', 'GIF']) as original:
                if original.width * original.height > maximum_pixels:
                    raise ValueError('Too many pixels')
                pixels = ImageOps.exif_transpose(original).convert('RGBA')
    except (ValueError, OSError, SyntaxError, Image.DecompressionBombError):
        fail(422, 'INVALID_PICTURE', 'This picture cannot be read.', 'picture')
    square = ImageOps.fit(pixels, (SIZE, SIZE))
    # JPEG has no transparency; a new image also carries no EXIF data such as the location.
    clean = Image.new('RGB', square.size, 'white')
    clean.paste(square, mask=square.getchannel('A'))
    output = BytesIO()
    clean.save(output, format='JPEG', quality=88)
    return output.getvalue()
