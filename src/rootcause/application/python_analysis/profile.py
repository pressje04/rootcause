"""V1 byte and coordinate admission shared with reconstruction."""

import re
from enum import Enum


class UnavailableReason(Enum):
    SYNTAX = "syntax"
    ENCODING = "encoding"
    COORDINATES = "coordinates"
    NUL = "nul"


_COOKIE = re.compile(rb"^[ \t\f]*#.*?coding[:=][ \t]*([-_.a-zA-Z0-9]+)")


class Unsupported(Exception):
    def __init__(self, reason: UnavailableReason):
        self.reason = reason
        super().__init__(reason.value)


def decode(data: bytes) -> str:
    if b"\r" in data.replace(b"\r\n", b""):
        raise Unsupported(UnavailableReason.COORDINATES)
    if b"\0" in data:
        raise Unsupported(UnavailableReason.NUL)
    data = data.removeprefix(b"\xef\xbb\xbf")
    first, _, rest = data.partition(b"\n")
    cookie = _COOKIE.match(first)
    if not cookie and re.match(rb"^[ \t\f]*(?:#|\r?$)", first):
        cookie = _COOKIE.match(rest.partition(b"\n")[0])
    if cookie and cookie[1].lower() not in (b"utf8", b"utf-8", b"utf_8"):
        raise Unsupported(UnavailableReason.ENCODING)
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        raise Unsupported(UnavailableReason.ENCODING) from None
