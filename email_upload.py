"""Local, bounded extraction of untrusted email screenshots and messages."""

import io
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from email import policy
from email.errors import MessageError
from email.parser import BytesParser, Parser
from html.parser import HTMLParser
from pathlib import Path
from threading import BoundedSemaphore
from urllib.parse import urlsplit

from PIL import Image, ImageOps

from email_checker import is_valid_email_format
from outlook_msg import METADATA_LIMIT, MSG_LIMIT, MsgReadError, read_msg
from screenshot_layout import BIDI_MARKS, SENDER_CONFIDENCE, compact, find_message, has_ui, read_word_boxes
from url_checker import extract_urls

IMAGE_LIMIT = 4 * 1024 * 1024
EML_LIMIT = 2 * 1024 * 1024
IMAGE_PIXELS = 10_000_000
FIELD_LIMITS = {"sender": 254, "subject": 500, "body": 50000}
IMAGE_TYPES = {".png": ("PNG", "image/png"), ".jpg": ("JPEG", "image/jpeg"),
               ".jpeg": ("JPEG", "image/jpeg")}
EML_TYPES = {"", "application/octet-stream", "message/rfc822", "application/eml", "application/x-eml", "text/plain"}
MSG_TYPES = {"", "application/octet-stream", "application/vnd.ms-outlook", "application/x-msg",
             "application/x-ole-storage"}
METADATA_HEADERS = {"from": "From", "to": "To", "cc": "Cc", "subject": "Subject",
                    "date": "Date", "reply_to": "Reply-To", "message_id": "Message-ID",
                    "return_path": "Return-Path"}
OCR_SLOTS = BoundedSemaphore(2)
HEADER_NAME = re.compile(rb"[!-9;-~]+:")
MESSAGE_HEADERS = {b"from", b"to", b"subject", b"date", b"message-id", b"reply-to"}
OCR_HEADER = re.compile(r"^\s*(from|sender|subject|من|المرسل|الموضوع)\s*[:：]\s*(.+)$", re.I)
OCR_RTL_HEADER = re.compile(r"^\s*(.+?)\s+(من|المرسل|الموضوع)\s*[:：]\s*$")
OCR_SUBJECT = {"subject", "الموضوع"}


class UploadError(Exception):
    def __init__(self, key, status=422):
        super().__init__(key)
        self.key = key
        self.status = status


class EmailHTML(HTMLParser):
    """Render text and collect literal HTTP(S) anchor destinations without a browser."""

    IGNORED = {"script", "style", "head", "template", "iframe", "object", "svg", "noscript"}
    BLOCKS = {"address", "article", "blockquote", "br", "div", "h1", "h2", "h3", "li",
              "p", "pre", "section", "td", "th", "tr", "ul", "ol"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.ignored = []
        self.pieces = []
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag in self.IGNORED:
            self.ignored.append(tag)
        if self.ignored:
            return
        if tag in self.BLOCKS:
            self.pieces.append("\n")
        if tag == "a":
            for key, value in attrs:
                if key == "href" and value:
                    link = value.strip()
                    try:
                        parsed = urlsplit(link)
                        if (parsed.scheme in ("http", "https") and parsed.hostname
                                and not any(char.isspace() or ord(char) < 32 for char in link)):
                            self.links.append(link)
                    except ValueError:
                        continue

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if self.ignored:
            if tag == self.ignored[-1]:
                self.ignored.pop()
            return
        if tag in self.BLOCKS:
            self.pieces.append("\n")

    def handle_data(self, data):
        if not self.ignored:
            self.pieces.append(data)

    def plain_text(self):
        lines = (" ".join(line.split()) for line in "".join(self.pieces).splitlines())
        return "\n".join(line for line in lines if line)


def sender_address(message):
    if len(message.get_all("From", ())) != 1:
        return ""
    header = message["From"]
    if header is None or header.defects or len(header.addresses) != 1:
        return ""
    address = header.addresses[0].addr_spec
    return address if is_valid_email_format(address) else ""


def validate_eml_headers(raw):
    if b"\x00" in raw or raw.count(b"\n--") > 512:
        raise UploadError("upload.invalid_eml")
    separator = re.search(rb"\r?\n\r?\n", raw[:65540])
    if not separator or separator.start() > 65536:
        raise UploadError("upload.invalid_eml")
    names = set()
    for line in raw[:separator.start()].splitlines():
        if line[:1] in (b" ", b"\t") and names:
            continue
        match = HEADER_NAME.match(line)
        if not match:
            raise UploadError("upload.invalid_eml")
        names.add(match[0][:-1].lower())
    if not names.intersection(MESSAGE_HEADERS):
        raise UploadError("upload.invalid_eml")


@dataclass(frozen=True)
class MessageText:
    body: str = ""
    links: tuple[str, ...] = ()
    has_plain: bool = False


def extract_mime_text(message):
    """Choose one body per alternative group and keep independent inline parts."""
    visited = 0

    def visit(part, depth):
        nonlocal visited
        visited += 1
        if visited > 128 or depth > 20:
            raise UploadError("upload.invalid_eml")
        if part.is_attachment() or part.get_filename():
            return MessageText()
        if part.defects:
            raise UploadError("upload.invalid_eml")
        content_type = part.get_content_type()
        if content_type == "text/plain":
            body = decode_text(part).strip()
            return MessageText(body, has_plain=bool(body))
        if content_type == "text/html":
            parser = EmailHTML()
            parser.feed(decode_text(part))
            parser.close()
            body = parser.plain_text()
            return MessageText(body, tuple(parser.links) + tuple(extract_urls(body)))
        if part.get_content_maintype() != "multipart":
            return MessageText()

        children = list(part.iter_parts())
        if content_type == "multipart/related" and children:
            start = part.get_param("start")
            if not start:
                return visit(children[0], depth + 1)
            roots = [child for child in children if child["Content-ID"] == start]
            if len(roots) != 1:
                raise UploadError("upload.invalid_eml")
            return visit(roots[0], depth + 1)

        drafts = [visit(child, depth + 1) for child in children]
        links = tuple(link for draft in drafts for link in draft.links)
        has_plain = any(draft.has_plain for draft in drafts)
        if content_type == "multipart/alternative":
            usable = [draft for draft in drafts if draft.body]
            preferred = next((draft for draft in usable if draft.has_plain), usable[0] if usable else MessageText())
            # A link destination may appear only in a different representation.
            extra = tuple(url for draft in usable if draft is not preferred for url in extract_urls(draft.body))
            return MessageText(preferred.body, links + extra, preferred.has_plain)
        return MessageText("\n\n".join(draft.body for draft in drafts if draft.body), links, has_plain)

    return visit(message, 0)


def decode_text(part):
    payload = part.get_payload(decode=True)
    if part.defects or not isinstance(payload, bytes):
        raise UploadError("upload.invalid_eml")
    try:
        return payload.decode(part.get_content_charset() or "utf-8", "replace")
    except LookupError:
        return payload.decode("utf-8", "replace")


def _metadata_value(value):
    if not value:
        return ""
    text = " ".join(str(value).split())
    return "".join(char for char in text if char.isprintable())[:320]


def _metadata_headers(message):
    return {key: _metadata_value(message[header]) for key, header in METADATA_HEADERS.items()
            if len(message.get_all(header, ())) == 1}


def _eml_metadata(message):
    attachments = []
    parts = [message]
    visited = 0
    limited = False
    while parts:
        if visited >= 128:
            limited = True
            break
        visited += 1
        part = parts.pop()
        filename = part.get_filename()
        if filename or part.is_attachment():
            if len(attachments) >= METADATA_LIMIT:
                limited = True
                break
            attachments.append({"filename": _metadata_value(filename),
                                "content_type": _metadata_value(part.get("Content-Type", "").split(";", 1)[0])})
        elif part.get_content_maintype() == "multipart":
            parts.extend(reversed(list(part.iter_parts())))
    return {"headers": _metadata_headers(message), "attachments": attachments, "limited": limited}


def extract_eml(raw, metadata=None):
    validate_eml_headers(raw)
    try:
        message = BytesParser(policy=policy.default).parsebytes(raw)
        draft = extract_mime_text(message)
        body = draft.body
        visible = set(extract_urls(body))
        extra = [url for url in dict.fromkeys(draft.links) if url not in visible]
        if extra:
            body = "\n\n".join(filter(None, (body, "\n".join(extra))))
        if not body:
            raise UploadError("upload.eml_no_body")
        subject = str(message["Subject"] or "") if len(message.get_all("Subject", ())) == 1 else ""
        if metadata is not None:
            metadata.update(_eml_metadata(message))
        return {"sender": sender_address(message), "subject": subject, "body": body}
    except (MessageError, ValueError, TypeError, IndexError, RecursionError) as error:
        raise UploadError("upload.invalid_eml") from error


def extract_msg(raw, metadata=None):
    try:
        message = read_msg(raw, metadata is not None)
    except MsgReadError as error:
        raise UploadError(error.key, error.status) from None
    try:
        headers = Parser(policy=policy.default).parsestr(message["headers"], headersonly=True)
        sender = sender_address(headers) or next(
            (address for address in message["sender"] if is_valid_email_format(address)), ""
        )
        subject = message["subject"] or (str(headers["Subject"] or "") if len(headers.get_all("Subject", ())) == 1 else "")
        body = message["plain"]
        if not body and message["html"]:
            parser = EmailHTML()
            parser.feed(message["html"])
            parser.close()
            body = parser.plain_text()
            visible = set(extract_urls(body))
            extra = [value for value in dict.fromkeys(parser.links) if value not in visible]
            body = "\n\n".join(filter(None, (body, "\n".join(extra))))
        if not body:
            raise UploadError("upload.msg_no_body")
        if metadata is not None:
            file_metadata = message["metadata"]
            recorded = _metadata_headers(headers)
            for key, value in (("from", sender), ("subject", subject), ("date", file_metadata["date"]),
                               ("message_id", file_metadata["message_id"]),
                               ("recipients", "; ".join(file_metadata["recipients"]))):
                if not recorded.get(key):
                    recorded[key] = _metadata_value(value)
            metadata.update(
                headers=recorded,
                attachments=[{key: _metadata_value(entry[key]) for key in ("filename", "content_type")}
                             for entry in file_metadata["attachments"]],
                limited=file_metadata["limited"],
            )
        return {"sender": sender, "subject": subject, "body": body}
    except (MessageError, ValueError, TypeError, IndexError, KeyError, RecursionError) as error:
        raise UploadError("upload.invalid_msg") from error


def normalized_image(raw, expected_format):
    try:
        with Image.open(io.BytesIO(raw), formats=[expected_format]) as source:
            if source.width * source.height > IMAGE_PIXELS:
                raise UploadError("upload.image_dimensions", 413)
            if getattr(source, "n_frames", 1) != 1:
                raise UploadError("upload.invalid_image")
            source.verify()
        with Image.open(io.BytesIO(raw), formats=[expected_format]) as source:
            image = ImageOps.exif_transpose(source).convert("RGBA")
            # Remove metadata and composite transparency on white for OCR.
            white = Image.new("RGBA", image.size, "white")
            white.alpha_composite(image)
            output = io.BytesIO()
            white.convert("L").save(output, format="PNG")
            return output.getvalue()
    except Image.DecompressionBombError as error:
        raise UploadError("upload.image_dimensions", 413) from error
    except (OSError, ValueError, SyntaxError) as error:
        raise UploadError("upload.invalid_image") from error


def configured_path(name):
    value = os.environ.get(name, "").strip().strip('"')
    return os.path.expandvars(os.path.expanduser(value)) if value else None


def ocr_executable():
    configured = configured_path("PHISHGUARD_TESSERACT")
    if configured:
        return configured

    local_data = configured_path("LOCALAPPDATA") if os.name == "nt" else None
    if local_data:
        private_executable = Path(local_data) / "PhishGuard" / "OCR" / "bin" / "tesseract.exe"
        if private_executable.is_file():
            return str(private_executable)

    executable = shutil.which("tesseract")
    if executable or os.name != "nt":
        return executable

    roots = [configured_path("ProgramFiles"), configured_path("ProgramFiles(x86)")]
    if local_data:
        roots.extend((local_data, str(Path(local_data) / "Programs")))
    for root in filter(None, roots):
        candidate = Path(root) / "Tesseract-OCR" / "tesseract.exe"
        if candidate.is_file():
            return str(candidate)
    return None


def ocr_tessdata_directory(executable):
    configured = configured_path("PHISHGUARD_TESSDATA")
    if configured:
        return configured

    folder = Path(shutil.which(executable) or executable).resolve().parent
    prefix = configured_path("TESSDATA_PREFIX")
    candidates = [
        folder / "tessdata",
        folder.parent / "tessdata",
        folder.parent / "share" / "tessdata",
        folder.parent.parent / "share" / "tessdata",
    ]
    if prefix:
        candidates[:0] = [Path(prefix), Path(prefix) / "tessdata"]
    for candidate in candidates:
        if any((candidate / f"{lang}.traineddata").is_file() for lang in ("eng", "ara")):
            return str(candidate)
    # Let the executable try its own default search when no local data was found.
    return None


def run_ocr(raw, expected_format, locale):
    executable = ocr_executable()
    if not executable:
        raise UploadError("upload.ocr_unavailable", 503)
    if not OCR_SLOTS.acquire(blocking=False):
        raise UploadError("upload.ocr_busy", 503)
    try:
        image = normalized_image(raw, expected_format)
        options = {
            "stdout": subprocess.PIPE, "stderr": subprocess.DEVNULL, "check": True,
            "env": {**os.environ, "OMP_THREAD_LIMIT": "1"},
        }
        tessdata = ocr_tessdata_directory(executable)
        data_option = ["--tessdata-dir", tessdata] if tessdata else []
        try:
            listing = subprocess.run(
                [executable, "--list-langs", *data_option], timeout=4, **options,
            ).stdout
        except (OSError, subprocess.SubprocessError) as error:
            raise UploadError("upload.ocr_unavailable", 503) from error
        available = {line.strip() for line in listing.decode("utf-8", "replace").splitlines()}
        preferred = ("ara", "eng") if locale == "ar" else ("eng", "ara")
        languages = [lang for lang in preferred if lang in available]
        if not languages:
            raise UploadError("upload.ocr_unavailable", 503)
        try:
            result = subprocess.run(
                [executable, "stdin", "stdout", *data_option, "-l", "+".join(languages),
                 "--psm", "11", "-c", "tessedit_create_tsv=1"],
                input=image, timeout=15, **options,
            )
        except subprocess.TimeoutExpired as error:
            raise UploadError("upload.ocr_timeout", 503) from error
        except (OSError, subprocess.CalledProcessError) as error:
            raise UploadError("upload.ocr_failed") from error
        return result.stdout.decode("utf-8", "replace").strip(), languages
    finally:
        OCR_SLOTS.release()


def extract_ocr_fields(text):
    fields = {"sender": "", "subject": "", "body": ""}
    candidates = {"sender": [], "subject": []}
    body = []
    # Tesseract adds bidi formatting around mixed Arabic and Latin text.
    reading_headers = True
    for index, line in enumerate(BIDI_MARKS.sub("", text).splitlines()):
        allowed = reading_headers and index < 15
        match = OCR_HEADER.fullmatch(line) if allowed else None
        rtl_match = OCR_RTL_HEADER.fullmatch(line) if allowed and match is None else None
        if match:
            label, value = match.groups()
        elif rtl_match:
            # Sparse OCR sometimes emits the Latin address before its Arabic label.
            value, label = rtl_match.groups()
        else:
            if line.strip():
                reading_headers = False
            body.append(line)
            continue
        if label.lower() in OCR_SUBJECT:
            candidates["subject"].append(value.strip())
        else:
            address = ""
            if len(value) <= 1024:
                try:
                    header = Parser(policy=policy.default).parsestr("From: " + value + "\n\n")
                    address = sender_address(header)
                except (MessageError, ValueError, IndexError, RecursionError):
                    pass
            candidates["sender"].append(address)
    for key, values in candidates.items():
        if len(values) == 1:
            fields[key] = values[0]
    fields["body"] = "\n".join(body).strip()
    return fields


def screenshot_draft(output, locale):
    layout = read_word_boxes(output)
    if layout is None:
        transcript = BIDI_MARKS.sub("", output).strip()
        fields = extract_ocr_fields(transcript)
        uncertain = ["body"] if fields["body"] and not (fields["sender"] or fields["subject"]) else []
        return fields, uncertain, transcript, False
    lines, width, height = layout
    if not lines:
        raise UploadError("upload.ocr_empty")
    transcript = "\n".join(line.text for line in lines)
    chrome = has_ui(lines, height)
    # A Gmail wordmark at the top edge is stronger direction evidence than the
    # language of the PhishGuard UI, which can differ from the screenshot.
    brand = next((word for line in lines if line.y < height * .15
                  for word in line.words if compact(word.text) == "gmail"), None)
    rtl = brand.left > width / 2 if brand else locale == "ar"
    focused = find_message(lines, width, height, rtl, chrome)
    if not focused and not brand:
        focused = find_message(lines, width, height, not rtl, chrome)
    if focused:
        fields, uncertain = focused
        return fields, uncertain, transcript, True
    if chrome:
        # Without a reliable header, don't assign a quoted sender or subject
        # from a conversation fragment to the visible message.
        return {"sender": "", "subject": "", "body": transcript}, ["body"], transcript, False
    fields = extract_ocr_fields(transcript)
    uncertain = []
    header_rows = []
    for line in lines[:15]:
        if not (OCR_HEADER.fullmatch(line.text) or OCR_RTL_HEADER.fullmatch(line.text)):
            break
        header_rows.append(line)
    sender = fields["sender"]
    if sender and any(
        word.confidence < SENDER_CONFIDENCE and sender in word.text
        for line in header_rows for word in line.words
    ):
        fields["sender"] = ""
        uncertain.append("sender")
    if fields["subject"] and any(
        word.confidence < 60 and word.text in fields["subject"]
        for line in header_rows for word in line.words
    ):
        uncertain.append("subject")
    if not fields["sender"] and not fields["subject"] and fields["body"]:
        uncertain.append("body")
    return fields, uncertain, transcript, False


def extract_upload(upload, method, locale, *, include_metadata=False):
    filename = upload.filename or ""
    extension = Path(filename).suffix.lower()
    mime = upload.mimetype or ""
    if method == "screenshot" and extension in IMAGE_TYPES:
        expected_format, expected_type = IMAGE_TYPES[extension]
        if mime not in ("", "application/octet-stream", expected_type):
            raise UploadError("upload.file_type", 415)
        limit = IMAGE_LIMIT
    elif method == "eml" and extension == ".eml" and mime in EML_TYPES:
        limit = EML_LIMIT
    elif method == "msg" and extension == ".msg" and mime in MSG_TYPES:
        limit = MSG_LIMIT
    else:
        raise UploadError("upload.file_type", 415)
    raw = upload.stream.read(limit + 1)
    if len(raw) > limit:
        raise UploadError("upload.too_large", 413)
    if not raw:
        raise UploadError("upload.empty")

    languages = []
    review = {}
    if method == "screenshot":
        if not raw.startswith(b"\x89PNG\r\n\x1a\n" if expected_format == "PNG" else b"\xff\xd8\xff"):
            raise UploadError("upload.invalid_image")
        text, languages = run_ocr(raw, expected_format, locale)
        if not text:
            raise UploadError("upload.ocr_empty")
        fields, uncertain, transcript, focused = screenshot_draft(text, locale)
        review = {
            "uncertain": uncertain,
            "ocr_focused": focused,
            "ocr_transcript": transcript[:FIELD_LIMITS["body"]],
            "ocr_transcript_truncated": len(transcript) > FIELD_LIMITS["body"],
        }
    else:
        metadata = {} if include_metadata else None
        fields = (extract_msg if method == "msg" else extract_eml)(raw, metadata)
        if include_metadata:
            review["metadata"] = metadata

    truncated = [key for key, limit in FIELD_LIMITS.items() if len(fields[key]) > limit]
    fields = {key: value[:FIELD_LIMITS[key]] for key, value in fields.items()}
    return {"fields": fields, "truncated": truncated, "ocr_languages": languages, **review}
