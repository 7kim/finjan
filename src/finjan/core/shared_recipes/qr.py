"""Read the share link in a picture of a QR code (#45).

The iPhone turns its photo into one grey level per pixel (luminance, 0 to 255,
row by row) and sends only that, so the hub needs no image library: zxing-cpp
reads the code straight from the bytes. When the picture holds more than one
code, the first that holds an xBloom share link wins.
"""

import zxingcpp

from finjan.core.errors import QrCodeUnreadableError
from finjan.driver.shared import BadShareLinkError, share_id_from_text

MAX_SIDE = 2000
"""The widest and tallest picture the hub reads, in pixels. The iPhone scales its
photo down to fit, so a picture is at most 4 MB."""

_QR = zxingcpp.BarcodeFormats(zxingcpp.BarcodeFormat.QRCode)


def _is_share_link(text: str) -> bool:
    try:
        share_id_from_text(text)
    except BadShareLinkError:
        return False
    return True


def read_qr_code(pixels: bytes, width: int, height: int) -> str:
    """The text in the picture's QR code.

    Raises :class:`~finjan.core.errors.QrCodeUnreadableError` when the picture
    has no code Finjan can read, or its size doesn't match its pixels.
    """
    if not (1 <= width <= MAX_SIDE and 1 <= height <= MAX_SIDE):
        raise QrCodeUnreadableError(f"The picture must be 1 to {MAX_SIDE} pixels on each side.")
    if len(pixels) != width * height:
        msg = f"The picture is {width} by {height} pixels, but {len(pixels)} were sent."
        raise QrCodeUnreadableError(msg)
    image = memoryview(pixels).cast("B", (height, width))
    texts = [code.text for code in zxingcpp.read_barcodes(image, formats=_QR) if code.text]
    if not texts:
        raise QrCodeUnreadableError()
    return next((text for text in texts if _is_share_link(text)), texts[0])
