"""Read a bounded subset of Outlook MSG properties in a short-lived process."""

import codecs
from datetime import datetime, timedelta, timezone
import io
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
from threading import BoundedSemaphore

MSG_LIMIT = 2 * 1024 * 1024
MSG_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
PARSE_TIMEOUT = 8
WORKER_OUTPUT_LIMIT = 2 * 1024 * 1024
BODY_LIMIT = 512 * 1024
HEADER_LIMIT = 64 * 1024
METADATA_LIMIT = 24
PROPERTIES = "__properties_version1.0"
MSG_SLOTS = BoundedSemaphore(2)
RECIPIENT = re.compile(r"__recip_version1\.0_#[a-f0-9]{8}", re.IGNORECASE)
ATTACHMENT = re.compile(r"__attach_version1\.0_#[a-f0-9]{8}", re.IGNORECASE)


class MsgReadError(Exception):
    def __init__(self, key, status):
        super().__init__(key)
        self.key = key
        self.status = status


def read_msg(raw, include_metadata):
    """Send uploaded bytes to the reader via pipes, with no uploaded path or temp file."""
    if not raw.startswith(MSG_MAGIC) or len(raw) > MSG_LIMIT:
        raise MsgReadError("upload.invalid_msg", 422)
    if not MSG_SLOTS.acquire(blocking=False):
        raise MsgReadError("upload.msg_busy", 503)
    try:
        command = [sys.executable, "-I", "-B", str(Path(__file__).resolve())]
        if include_metadata:
            command.append("--metadata")
        # The parser does not need application keys or service configuration.
        environment = {key: value for key, value in os.environ.items()
                       if key.upper() in ("SYSTEMROOT", "WINDIR")}
        result = subprocess.run(
            command, input=raw, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            timeout=PARSE_TIMEOUT, env=environment,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        if result.returncode == 3:
            raise MsgReadError("upload.msg_unavailable", 503)
        if result.returncode != 0 or len(result.stdout) > WORKER_OUTPUT_LIMIT:
            raise MsgReadError("upload.invalid_msg", 422)
        return json.loads(result.stdout)
    except subprocess.TimeoutExpired:
        raise MsgReadError("upload.msg_timeout", 422) from None
    except OSError:
        raise MsgReadError("upload.msg_unavailable", 503) from None
    except (UnicodeError, ValueError):
        raise MsgReadError("upload.invalid_msg", 422) from None
    finally:
        MSG_SLOTS.release()


def _check_container(raw):
    if len(raw) < 512 or len(raw) > MSG_LIMIT or not raw.startswith(MSG_MAGIC):
        raise ValueError
    major, byte_order, shift, mini_shift = struct.unpack_from("<4H", raw, 26)
    if (major, shift) not in ((3, 9), (4, 12)) or byte_order != 0xFFFE or mini_shift != 6:
        raise ValueError
    sector_size = 1 << shift
    sectors = len(raw) // sector_size - 1
    if sectors < 2 or len(raw) % sector_size:
        raise ValueError
    directory_count, fat_count, directory_start = struct.unpack_from("<3I", raw, 40)
    cutoff, _, mini_count, _, difat_count = struct.unpack_from("<5I", raw, 56)
    if (cutoff != 4096 or directory_start >= sectors or not 1 <= fat_count <= sectors
            or max(directory_count, mini_count, difat_count) > sectors):
        raise ValueError


def _read_stream(ole, path, maximum):
    if not ole.exists(path):
        return b""
    if ole.get_size(path) > maximum:
        raise ValueError
    with ole.openstream(path) as stream:
        return stream.read(maximum + 1)


def _fixed_properties(ole, storage, header_size):
    data = _read_stream(ole, [*storage, PROPERTIES], HEADER_LIMIT)
    if len(data) < header_size or (len(data) - header_size) % 16:
        raise ValueError
    return {tag: value for tag, _, value in struct.iter_unpack("<II8s", data[header_size:])}


def _int_property(props, tag):
    data = props.get(tag)
    return int.from_bytes(data[:4], "little") if data else 0


def _codepage(number):
    try:
        return codecs.lookup(f"cp{number}").name if number else "cp1252"
    except LookupError:
        return "cp1252"


def _string(ole, storage, property_id, codepage, limit=8192):
    prefix = f"__substg1.0_{property_id:04X}"
    for suffix, codec in (("001F", "utf-16-le"), ("001E", codepage)):
        value = _read_stream(ole, [*storage, prefix + suffix], limit)
        if value:
            return value.decode(codec, "replace").rstrip("\0")
    return ""


def _html(ole, codepage):
    binary = _read_stream(ole, ["__substg1.0_10130102"], BODY_LIMIT)
    if binary.startswith((b"\xff\xfe", b"\xfe\xff")):
        return binary.decode("utf-16", "replace").rstrip("\0")
    if binary:
        try:
            return binary.decode("utf-8-sig").rstrip("\0")
        except UnicodeDecodeError:
            return binary.decode(codepage, "replace").rstrip("\0")
    return _string(ole, [], 0x1013, codepage, BODY_LIMIT)


def _sent_date(props):
    ticks = int.from_bytes(props.get(0x00390040, b""), "little")
    if not ticks:
        return ""
    try:
        sent = datetime(1601, 1, 1, tzinfo=timezone.utc) + timedelta(microseconds=ticks // 10)
    except OverflowError:
        return ""
    return sent.isoformat(timespec="seconds")


def _msg_metadata(ole, root, props, codepage):
    attachments = []
    recipients = []
    limited = False
    for name in root:
        if RECIPIENT.fullmatch(name):
            if len(recipients) >= METADATA_LIMIT:
                limited = True
                continue
            address = (_string(ole, [name], 0x39FE, codepage) or
                       _string(ole, [name], 0x3003, codepage) or
                       _string(ole, [name], 0x3001, codepage))
            recipients.append(address[:320])
        elif ATTACHMENT.fullmatch(name):
            if len(attachments) >= METADATA_LIMIT:
                limited = True
                continue
            attachments.append({
                "filename": (_string(ole, [name], 0x3707, codepage) or
                             _string(ole, [name], 0x3704, codepage))[:320],
                "content_type": _string(ole, [name], 0x370E, codepage)[:320],
            })
    return {
        "recipients": [value for value in recipients if value],
        "date": _sent_date(props),
        "message_id": _string(ole, [], 0x1035, codepage)[:320],
        "attachments": attachments,
        "limited": limited,
    }


def _parse(raw, include_metadata, olefile):
    _check_container(raw)
    with olefile.OleFileIO(io.BytesIO(raw), raise_defects=olefile.DEFECT_INCORRECT) as ole:
        paths = ole.listdir(streams=True, storages=True)
        if len(paths) > 512 or any(len(path) > 24 for path in paths):
            raise ValueError
        props = _fixed_properties(ole, [], 32)
        codepage = _codepage(_int_property(props, 0x3FFD0003) or _int_property(props, 0x3FDE0003))
        message_class = _string(ole, [], 0x001A, codepage).lower()
        if message_class != "ipm.note" and not message_class.startswith("ipm.note."):
            raise ValueError
        plain = _string(ole, [], 0x1000, codepage, BODY_LIMIT).strip()
        result = {
            "plain": plain,
            "html": "" if plain else _html(ole, codepage),
            "sender": [_string(ole, [], prop, codepage) for prop in (0x5D02, 0x0065, 0x5D01, 0x0C1F)],
            "subject": _string(ole, [], 0x0037, codepage),
            "headers": _string(ole, [], 0x007D, codepage, HEADER_LIMIT),
        }
        if include_metadata:
            root = [path[0] for path in paths if len(path) == 1 and ole.get_type(path) == olefile.STGTY_STORAGE]
            result["metadata"] = _msg_metadata(ole, root, props, codepage)
        return result


def _run_worker():
    try:
        import olefile
    except ImportError:
        return 3
    try:
        payload = _parse(sys.stdin.buffer.read(MSG_LIMIT + 1), "--metadata" in sys.argv, olefile)
        result = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        if len(result) > WORKER_OUTPUT_LIMIT:
            return 2
        sys.stdout.buffer.write(result)
        return 0
    except (OSError, ValueError, struct.error, IndexError, RecursionError, OverflowError):
        return 2


if __name__ == "__main__":
    sys.exit(_run_worker())
