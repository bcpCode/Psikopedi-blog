"""Turning an uploaded file into safe, web-sized images.

Uploads are untrusted. They are identified by their first bytes (never by the
file name or the browser's Content-Type), opened only with the decoder for
that format, size-checked before any pixel is decoded, and re-encoded from
pixels. Nothing of the original file is kept: no EXIF (camera, GPS
position), no embedded profiles, no trailing bytes, so a polyglot or a
crafted file does not survive.

Outputs per image:
    WebP at 480, 960 and 1600 px wide (never upscaled), for srcset;
    one JPEG (or PNG, if transparent) for clients without WebP;
    a 1200x630 JPEG for social previews, cropped around the focal point.
Avatars instead get one 256x256 square (WebP and JPEG).
"""

import io
import warnings
from dataclasses import dataclass, field

from PIL import Image, ImageCms, ImageOps

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
# 40 megapixels (a 7300x5500 photo) is far beyond any page; 12000 px per side.
MAX_PIXELS = 40_000_000
MAX_SIDE = 12_000
WIDTHS = (480, 960, 1600)
OG_SIZE = (1200, 630)
AVATAR_SIZE = 256
WEBP_QUALITY = 82
JPEG_QUALITY = 85

# Formats by their magic bytes. SVG is not among them: it is a document that
# can carry scripts, not a picture.
_SIGNATURES = (
    (b"\xff\xd8\xff", "JPEG"),
    (b"\x89PNG\r\n\x1a\n", "PNG"),
    (b"GIF87a", "GIF"),
    (b"GIF89a", "GIF"),
)

# Pillow refuses images above this outright, before decoding pixels.
Image.MAX_IMAGE_PIXELS = MAX_PIXELS


class ImageRejected(ValueError):
    """The file is not an image the site accepts. The message is shown to the user."""


@dataclass
class Variant:
    name: str  # e.g. "960.webp", "og.jpg"
    data: bytes
    width: int
    height: int
    content_type: str


@dataclass
class Processed:
    width: int  # of the largest web variant
    height: int
    has_alpha: bool
    variants: list[Variant] = field(default_factory=list)


def sniff(data: bytes) -> str | None:
    for magic, fmt in _SIGNATURES:
        if data.startswith(magic):
            return fmt
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "WEBP"
    return None


def _open(data: bytes) -> Image.Image:
    if len(data) > MAX_UPLOAD_BYTES:
        raise ImageRejected(f"Dosya en fazla {MAX_UPLOAD_BYTES // (1024 * 1024)} MB olabilir.")
    fmt = sniff(data)
    if fmt is None:
        raise ImageRejected("Yalnızca JPEG, PNG, WebP ve GIF görseller yüklenebilir.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            # `formats` limits Pillow to the one decoder the magic bytes named.
            image = Image.open(io.BytesIO(data), formats=[fmt])
            width, height = image.size
            if width < 1 or height < 1 or max(width, height) > MAX_SIDE or width * height > MAX_PIXELS:
                raise ImageRejected(f"Görsel en fazla {MAX_SIDE} piksel genişlikte ve 40 megapiksel olabilir.")
            if getattr(image, "is_animated", False):
                image.seek(0)  # animations become their first frame
            image.load()
    except ImageRejected:
        raise
    except (Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise ImageRejected("Görsel çok büyük.") from None
    except Exception:  # truncated, corrupt or lying about its format
        raise ImageRejected("Görsel okunamadı; dosya bozuk olabilir.") from None
    return image


_SRGB = ImageCms.createProfile("sRGB")


def _normalize(image: Image.Image) -> tuple[Image.Image, bool]:
    """Apply the camera's rotation, convert colors to sRGB, settle on RGB or RGBA."""
    rotated = ImageOps.exif_transpose(image)
    image = rotated if rotated is not None else image
    icc = image.info.get("icc_profile")
    has_alpha = image.mode in ("RGBA", "LA", "PA") or (image.mode == "P" and "transparency" in image.info)
    target = "RGBA" if has_alpha else "RGB"
    if icc and image.mode in ("RGB", "RGBA", "CMYK"):
        try:
            source = ImageCms.ImageCmsProfile(io.BytesIO(icc))
            converted = ImageCms.profileToProfile(image, source, _SRGB, outputMode=target)
            image = converted if converted is not None else image
        except (ImageCms.PyCMSError, OSError):
            pass  # a broken profile: keep the pixels as they are
    if image.mode != target:
        image = image.convert(target)
    alpha_range = image.getchannel("A").getextrema() if has_alpha else None
    if alpha_range is not None and alpha_range[0] == 255:
        image, has_alpha = image.convert("RGB"), False  # alpha channel, but nothing transparent
    return image, has_alpha


def _encode(image: Image.Image, fmt: str) -> bytes:
    out = io.BytesIO()
    if fmt == "WEBP":
        image.save(out, "WEBP", quality=WEBP_QUALITY, method=4)
    elif fmt == "JPEG":
        image.convert("RGB").save(out, "JPEG", quality=JPEG_QUALITY, optimize=True, progressive=True)
    else:
        image.save(out, "PNG", optimize=True)
    return out.getvalue()


def _resize(image: Image.Image, width: int) -> Image.Image:
    if image.width <= width:
        return image
    height = max(1, round(image.height * width / image.width))
    return image.resize((width, height), Image.Resampling.LANCZOS)


def _crop(image: Image.Image, size: tuple[int, int], focal: tuple[float, float]) -> Image.Image:
    """Fill `size` exactly, keeping the focal point (0..1 on each axis) in view."""
    return ImageOps.fit(image, size, Image.Resampling.LANCZOS, centering=focal)


def process_image(data: bytes, focal: tuple[float, float] = (0.5, 0.5)) -> Processed:
    image, has_alpha = _normalize(_open(data))
    widths = sorted({min(w, image.width) for w in WIDTHS})
    variants = []
    for width in widths:
        resized = _resize(image, width)
        variants.append(Variant(f"{width}.webp", _encode(resized, "WEBP"), resized.width, resized.height, "image/webp"))
    largest = _resize(image, widths[-1])
    fallback = ("png", "PNG", "image/png") if has_alpha else ("jpg", "JPEG", "image/jpeg")
    variants.append(
        Variant(
            f"{largest.width}.{fallback[0]}", _encode(largest, fallback[1]), largest.width, largest.height, fallback[2]
        )
    )
    og = _crop(image.convert("RGB"), OG_SIZE, focal)
    variants.append(Variant("og.jpg", _encode(og, "JPEG"), *OG_SIZE, "image/jpeg"))
    return Processed(largest.width, largest.height, has_alpha, variants)


def social_crop(webp_master: bytes, focal: tuple[float, float]) -> Variant:
    """Redo the social preview after the focal point moves, from the stored largest WebP."""
    with Image.open(io.BytesIO(webp_master), formats=["WEBP"]) as image:
        og = _crop(image.convert("RGB"), OG_SIZE, focal)
    return Variant("og.jpg", _encode(og, "JPEG"), *OG_SIZE, "image/jpeg")


def process_avatar(data: bytes) -> Processed:
    image, _ = _normalize(_open(data))
    square = _crop(image.convert("RGB"), (AVATAR_SIZE, AVATAR_SIZE), (0.5, 0.4))  # faces sit a bit high
    return Processed(
        AVATAR_SIZE,
        AVATAR_SIZE,
        False,
        [
            Variant(f"{AVATAR_SIZE}.webp", _encode(square, "WEBP"), AVATAR_SIZE, AVATAR_SIZE, "image/webp"),
            Variant(f"{AVATAR_SIZE}.jpg", _encode(square, "JPEG"), AVATAR_SIZE, AVATAR_SIZE, "image/jpeg"),
        ],
    )
