"""Checks photos and voice recordings before anything else looks at them."""
import base64
import binascii

MAX_PHOTO = 4_000_000
MAX_AUDIO = 1_000_000  # about a minute; longer costs more than a message may


def _decode(value, limit: int) -> bytes:
    if not isinstance(value, str) or len(value) > limit * 4 // 3 + 200:
        raise ValueError("attachment is not base64 text or is too large")
    if value.startswith("data:"):
        value = value.partition(",")[2]
    try:
        data = base64.b64decode(value, validate=True)
    except binascii.Error as e:
        raise ValueError("attachment is not valid base64") from e
    if not 0 < len(data) <= limit:
        raise ValueError("attachment is empty or too large")
    return data


def photo(value) -> tuple[bytes, str]:
    """Return (bytes, mime type), judged by the content and not by any label."""
    data = _decode(value, MAX_PHOTO)
    if data.startswith(b"\xff\xd8\xff"):
        return data, "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return data, "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return data, "image/webp"
    raise ValueError("photo must be JPEG, PNG or WebP")


def audio(value) -> tuple[bytes, str]:
    """Return (bytes, file extension)."""
    data = _decode(value, MAX_AUDIO)
    for start, extension in ((b"OggS", "ogg"), (b"ID3", "mp3"), (b"\xff\xfb", "mp3"),
                             (b"\xff\xf3", "mp3"), (b"fLaC", "flac"),
                             (b"\x1a\x45\xdf\xa3", "webm")):
        if data.startswith(start):
            return data, extension
    if data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return data, "wav"
    if data[4:8] == b"ftyp":
        return data, "m4a"
    raise ValueError("audio must be OGG, MP3, M4A, WAV, WebM or FLAC")
