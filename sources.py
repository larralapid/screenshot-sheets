"""Image inputs and capture metadata for the screenshot archive."""
import os
import plistlib
import shutil
import struct
import subprocess
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path, PurePosixPath
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

EXTENSIONS = {".png", ".jpg", ".jpeg", ".heic", ".heif", ".tif", ".tiff", ".webp", ".bmp"}
PREFIX = "com.apple.assetsd."


def apple_fields(blob):
    # AppleDouble entry offsets are relative to the beginning of the entire file.
    start = blob.find(b"ATTR")
    if start < 0 or start + 36 > len(blob):
        return {}
    count = int.from_bytes(blob[start+34:start+36], "big")
    pos = start + 36
    result = {}
    for _ in range(count):
        if pos + 11 > len(blob):
            return {}
        offset, length, _, size = struct.unpack_from(">IIHB", blob, pos)
        if pos + 11 + size > len(blob) or offset + length > len(blob) or not size:
            return {}
        key = blob[pos+11:pos+11+size].rstrip(b"\0").decode("ascii", "replace")
        if key.startswith(PREFIX):
            result[key[len(PREFIX):]] = blob[offset:offset+length]
        pos = (pos + 11 + size + 3) & ~3
    return result


def apple_date(fields):
    if "customCreationDate" not in fields:
        return None
    try:
        value = plistlib.loads(fields["customCreationDate"])
        if not isinstance(value, datetime):
            return None
        zone = fields.get("timeZoneName", b"").rstrip(b"\0").decode()
        try:
            local = ZoneInfo(zone) if zone else None
        except (ValueError, ZoneInfoNotFoundError):
            local = None
        if local is None:
            offset = fields.get("timeZoneOffset")
            if not offset:
                return None
            local = timezone(timedelta(seconds=int.from_bytes(offset, "little", signed=True)))
        return value.replace(tzinfo=timezone.utc).astimezone(local).replace(tzinfo=None)
    except (ValueError, TypeError, OverflowError, plistlib.InvalidFileException):
        return None


def read_xattr(path, name):
    if hasattr(os, "getxattr"):
        try:
            return os.getxattr(path, name)
        except OSError:
            return b""
    command = "/usr/bin/xattr"
    if not Path(command).exists():
        return b""
    result = subprocess.run(
        [command, "-px", name, str(path.resolve())],
        capture_output=True,
        check=False,
    )
    return bytes.fromhex(result.stdout.decode("ascii")) if result.returncode == 0 else b""


def native_date(path):
    value = read_xattr(path, PREFIX + "customCreationDate")
    if not value:
        return None
    fields = {"customCreationDate": value}
    for name in ("timeZoneName", "timeZoneOffset"):
        fields[name] = read_xattr(path, PREFIX + name)
    return apple_date(fields)


def visible(path):
    return all(part != "__MACOSX" and not part.startswith(".") for part in path.parts)


def archive_images(path, temp):
    # Input names are never used as extraction destinations.
    with zipfile.ZipFile(path) as archive:
        for n, entry in enumerate(archive.infolist()):
            member = PurePosixPath(entry.filename)
            if entry.is_dir() or not visible(member) or member.suffix.lower() not in EXTENSIONS:
                continue
            side = PurePosixPath("__MACOSX") / member.parent / ("._" + member.name)
            try:
                info = archive.getinfo(str(side))
            except KeyError:
                info = None
            date = None
            if info is not None and info.file_size < 4 * 1024 * 1024:
                date = apple_date(apple_fields(archive.read(info)))
            dest = temp / f"{n}{member.suffix.lower()}"
            with archive.open(entry) as source, dest.open("xb") as target:
                shutil.copyfileobj(source, target)
            yield dest, member.name, date


def inputs(paths, temp, photos_batch, skipped_photos):
    archive_number = 0
    for p in paths:
        if photos_batch:
            if not p.is_dir():
                raise ValueError("Missing Photos export folder.")
            for index in sorted(p.iterdir()):
                if not index.is_dir() or index.name.startswith("."):
                    continue
                group = [
                    f for f in index.iterdir()
                    if f.is_file() and visible(Path(f.name)) and f.suffix.lower() in EXTENSIONS and f.stat().st_size
                ]
                if len(group) != 1:
                    skipped_photos.append(index.name.partition("-")[0])
                    continue
                yield group[0], group[0].name, index.name.partition("-")[2]
            continue
        if p.is_dir():
            entries = (f for f in sorted(p.rglob("*")) if visible(f.relative_to(p)) and f.is_file()
                       and f.suffix.lower() in EXTENSIONS | {".zip"})
        else:
            entries = [p]
        for f in entries:
            if f.suffix.lower() == ".zip":
                archive_number += 1
                work = temp / str(archive_number)
                work.mkdir()
                yield from archive_images(f, work)
            elif f.is_file() and f.suffix.lower() in EXTENSIONS:
                yield f, f.name, native_date(f)
            else:
                raise ValueError(f"Choose an image, folder, or ZIP. Unsupported input: {f.name}")
