"""Decode only files-backend SHA-1 object structures required by the reader."""

import re

from rootcause.application.repository import AvailabilityReason as A
from rootcause.application.repository import RepositoryFailureReason as F

from .registration import Budget, Stop


def require(ok: bool) -> None:
    if not ok:
        raise Stop(F.INVALID_RESPONSE)


def oid(raw: bytes) -> str:
    require(bool(re.fullmatch(b"[a-f0-9]{40}", raw)) and bool(raw.strip(b"0")))
    return raw.decode("ascii")


def headers(raw: bytes, b: Budget) -> list[bytes]:
    head, sep, _ = raw.partition(b"\n\n")
    require(bool(sep) and b"\0" not in head)
    lines = head.split(b"\n")
    b.check()
    return lines


def person(line: bytes, key: bytes) -> None:
    require(
        line.startswith(key)
        and bool(
            re.fullmatch(rb"[^<>]* <[^<>]*> [0-9]+ [+-][0-9]{4}", line[len(key) :])
        )
    )


def commit(raw: bytes, b: Budget) -> tuple[str, list[str]]:
    lines = headers(raw, b)
    require(lines[0].startswith(b"tree "))
    root = oid(lines[0][5:])
    parents = []
    i = 1
    while i < len(lines) and lines[i].startswith(b"parent "):
        b.charge("entries")
        parents.append(oid(lines[i][7:]))
        i += 1
    require(len(set(parents)) == len(parents) and len(lines) >= i + 2)
    for key in (b"author ", b"committer "):
        person(lines[i], key)
        i += 1
    for line in lines[i:]:
        b.check()
        name, sep, value = line.partition(b" ")
        require(
            bool(sep)
            and name not in (b"tree", b"parent", b"author", b"committer")
            and (not name or bool(re.fullmatch(rb"[a-zA-Z0-9-]+", name)))
        )
    return root, parents


def tag(raw: bytes, b: Budget) -> tuple[str, str]:
    lines = headers(raw, b)
    require(
        len(lines) in (3, 4)
        and lines[0].startswith(b"object ")
        and lines[1] in (b"type commit", b"type tree", b"type blob", b"type tag")
        and lines[2].startswith(b"tag ")
        and bool(lines[2][4:].strip())
    )
    if len(lines) == 4:
        person(lines[3], b"tagger ")
    return oid(lines[0][7:]), lines[1][5:].decode()


def tree(raw: bytes, b: Budget) -> dict[bytes, tuple[bytes, str]]:
    entries: dict[bytes, tuple[bytes, str]] = {}
    i = 0
    previous = b""
    while i < len(raw):
        b.charge("entries")
        end = raw.find(b"\0", i)
        require(end >= 0 and end + 21 <= len(raw))
        mode, sep, name = raw[i:end].partition(b" ")
        require(
            bool(sep and name)
            and b"/" not in name
            and name not in entries
            and bool(re.fullmatch(rb"[1-7][0-7]{4,5}", mode))
        )
        if mode not in (b"40000", b"100644", b"100755", b"120000", b"160000"):
            raise Stop(A.UNSUPPORTED)
        key = name + b"/" if mode == b"40000" else name
        require(key > previous)
        previous = key
        identity = raw[end + 1 : end + 21]
        require(any(identity))
        entries[name] = (mode, identity.hex())
        i = end + 21
    return entries
