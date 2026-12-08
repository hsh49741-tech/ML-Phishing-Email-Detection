"""Use Tesseract's word boxes to draft a message from a mail screenshot."""

import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from functools import cached_property
from statistics import median

BIDI_MARKS = re.compile(r"[\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]")
LOCAL_ATOM = r"[A-Za-z0-9!#$%&'*+/=?^_{}|~-]+"
DOMAIN_LABEL = r"[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?"
ADDRESS = rf"{LOCAL_ATOM}(?:\.{LOCAL_ATOM})*@{DOMAIN_LABEL}(?:\.{DOMAIN_LABEL})+"
BRACKETED_ADDRESS = re.compile(rf"<({ADDRESS})>")
BARE_ADDRESS = re.compile(ADDRESS)
CLOCK = re.compile(r"\b\d{1,2}:\d{2}\b")
WEB_URL = re.compile(rf"^https?://{DOMAIN_LABEL}(?:\.{DOMAIN_LABEL})+", re.I)
SENDER_CONFIDENCE = 70
TOOLBAR_ACTIONS = {"archive", "reportspam", "delete"}
INBOX_BADGE = re.compile(r"(?P<separator>[_|]\s*)?(?:inbox|البريد\s+الوارد)\s*[x×✕✖]", re.I)


@dataclass(frozen=True)
class Word:
    text: str
    left: int
    top: int
    width: int
    height: int
    confidence: float

    @property
    def right(self):
        return self.left + self.width


@dataclass(frozen=True)
class Line:
    words: tuple[Word, ...]

    @cached_property
    def text(self):
        return " ".join(word.text for word in self.words)

    @cached_property
    def font(self):
        letters = [word.height for word in self.words
                   if word.confidence >= 55 and any(char.isalpha() for char in word.text)]
        return median(letters or [word.height for word in self.words])

    @cached_property
    def y(self):
        return median(word.top + word.height / 2 for word in self.words)

    def edge(self, rtl):
        return max(word.right for word in self.words) if rtl else min(word.left for word in self.words)


def read_word_boxes(tsv):
    """Read the TSV without interpreting quotation marks inside recognized text."""
    rows = tsv.splitlines()
    if not rows or rows[0].split("\t")[0] != "level":
        return None
    grouped = defaultdict(list)
    width = height = 0
    for row in rows[1:]:
        parts = row.split("\t", 11)
        if len(parts) != 12:
            continue
        level = parts[0]
        if level == "1":
            width, height = int(parts[8]), int(parts[9])
        elif level == "5":
            text = BIDI_MARKS.sub("", parts[11]).strip()
            left, top, word_width, word_height = map(int, parts[6:10])
            if text and word_width > 0 and word_height > 0:
                grouped[tuple(parts[1:5])].append(Word(
                    text, left, top, word_width, word_height, float(parts[10]),
                ))
    lines = [Line(tuple(words)) for words in grouped.values()]
    lines.sort(key=lambda line: (line.y, line.edge(False)))
    return lines, width, height


def compact(text):
    return "".join(char for char in unicodedata.normalize("NFKD", text.casefold()) if char.isalnum())


def is_recipient(line):
    value = compact(line.text)
    if value in {"tome", "إلى", "إلي", "الى", "الي", "ال", "الىانا"}:
        return True
    if value == "tomev" and len(line.words) > 1:
        label_end, caret = line.words[-2:]
        # OCR can read Gmail's small recipient dropdown caret as a Latin v.
        if (caret.text.casefold() == "v" and caret.height <= label_end.height * .7
                and abs(caret.left - label_end.right) <= label_end.height):
            return True
    label = r"(?:to|إلى|الى|إلي|الي)"
    address = rf"(?:<{ADDRESS}>|{ADDRESS})"
    text = line.text.strip(" \t▾»›")
    return bool(re.fullmatch(rf"(?:{label}\s*:?\s+{address}|{address}\s+{label}:?)", text, re.I))


def has_ui(lines, height):
    actions = {}
    for line in lines:
        if line.y > height * .30:
            break
        value = compact(line.text)
        if (value in {"gmail", "بحثفيالبريد"} or "searchmail" in value
                or ("archive" in value and ("reportspam" in value or "delete" in value))):
            return True
        if value in TOOLBAR_ACTIONS:
            actions[value] = line.y
            if len(actions) == len(TOOLBAR_ACTIONS) and line.y - min(actions.values()) <= 12:
                return True
    return False


def is_name(text):
    return (
        len(text) <= 75 and not CLOCK.search(text)
        and not any(marker in text for marker in ("@", "://", ":"))
        and compact(text) not in {"gmail", "inbox", "archive", "delete", "tome"}
        and any(len(word) >= 2 and word.isalpha() for word in text.split())
    )


def addresses(line, allow_bare=False):
    found = []
    for word in line.words:
        found.extend((match, word.confidence) for match in BRACKETED_ADDRESS.findall(word.text))
        if allow_bare and BARE_ADDRESS.fullmatch(word.text):
            found.append((word.text, word.confidence))
    return found


def inbox_badge_start(line):
    words = line.words
    for index in range(max(1, len(words) - 4), len(words)):
        tail = words[index:]
        badge = INBOX_BADGE.fullmatch(" ".join(word.text for word in tail))
        if badge and (badge["separator"] or max(word.height for word in tail) <= Line(words[:index]).font * .75):
            return index
    return None


def has_adjacent_inbox_badge(title, badges, rtl):
    # Sparse OCR may return the small badge as an independent line beside the title.
    for badge in badges:
        gap = title.edge(False) - badge.edge(True) if rtl else badge.edge(False) - title.edge(True)
        if (0 <= gap <= title.font * 2 and abs(title.y - badge.y) <= title.font * .5
                and max(word.height for word in badge.words) <= title.font * .75):
            return True
    return False


def subject_words(line, chrome):
    badge = inbox_badge_start(line) if chrome else None
    if badge is not None:
        return line.words[:badge]
    words = list(line.words)
    # Gmail often appends a smaller Inbox badge to the heading on the same OCR line.
    # Require a size change and either a recognized badge or weak OCR evidence.
    while len(words) > 1:
        tail = words[-1]
        if (tail.height < line.font * .73 and
                (tail.confidence < 60 or compact(tail.text) in {"inbox", "البريدالوارد"})):
            words.pop()
        elif not any(char.isalnum() for char in tail.text) and tail.confidence < 30:
            words.pop()
        else:
            break
    return words


def standalone_address(row):
    words = row.words
    if len(words) > 3:
        return None
    address = "".join(word.text for word in words)
    if not BARE_ADDRESS.fullmatch(address):
        return None
    # Join adjacent OCR boxes right at a visible @ only. Never supply a
    # missing character or drop the confidence of either contributing box.
    if any(
        not (left.text.endswith("@") or right.text.startswith("@"))
        or abs(right.left - left.right) > min(left.height, right.height) * .4
        for left, right in zip(words, words[1:])
    ):
        return None
    return address, min(word.confidence for word in words)


def standalone_header(row, address, upper, titles, rtl, scale, recipient):
    """Use an explicit Gmail badge plus nearby header evidence for a bare address."""
    # Small toolbar artifacts can dominate the page-wide font estimate.
    scale = max(scale, row.font)
    title = next((
        line for line in reversed(titles)
        if scale * 1.5 <= row.y - line.y <= scale * 6.5
        and abs(row.edge(rtl) - line.edge(rtl)) <= scale * 4.3
    ), None)
    if title is None:
        return None

    nearby = [line for line in upper if abs(row.y - line.y) <= scale * 3.5
              and abs(row.edge(rtl) - line.edge(rtl)) <= scale * 4]
    # Sparse OCR can return the recipient control as two independent rows.
    if recipient is None:
        to_rows = [line for line in nearby if line.y > row.y and compact(line.text) == "to"]
        recipient = next((
            line for line in nearby if line.y > row.y and compact(line.text) == "me"
            and any(abs(line.y - marker.y) <= scale and
                    abs(line.edge(rtl) - marker.edge(rtl)) <= scale * 2.5 for marker in to_rows)
        ), None)
    display = next((
        line for line in reversed(nearby)
        if title.y < line.y < row.y and is_name(line.text)
        and not line.text.endswith((",", ".", "!", "?", "،", "؟"))
    ), None)
    indent = title.edge(rtl) - row.edge(rtl) if rtl else row.edge(rtl) - title.edge(rtl)
    if recipient or (display and indent >= scale * .8):
        return (display or row).y, row, [address], recipient, [title]
    return None


def title_above(lines, display, rtl, scale, width, confirmed_header):
    offset = max(scale * 3.5, width * .10 if width < scale * 75 else 0)
    # A recipient row anchors compact mail headers where the display name and
    # subject are rendered in nearly the same size.
    min_font = display.font * (.98 if confirmed_header else 1.17)
    titles = [
        line for line in lines
        if scale * .7 <= display.y - line.y <= scale * 8
        and abs(line.edge(rtl) - display.edge(rtl)) <= offset
        and line.font >= min_font
        and "@" not in line.text and "://" not in line.text
        and not CLOCK.search(line.text) and not is_recipient(line)
        and not any(chrome in compact(line.text) for chrome in ("reportspamdelete", "searchmail"))
        and compact(line.text) not in {
            "gmail", "inbox", "البريدالوارد", "calendar", "keep", "tasks",
            "back", "archive", "reportspam", "delete", "compose",
        }
        and any(word.text.isalpha() and len(word.text) >= 2 for word in line.words)
    ]
    if not titles:
        return []
    wrapped = [titles[-1]]
    for line in reversed(titles[:-1]):
        next_line = wrapped[0]
        if (next_line.y - line.y > scale * 2.8
                or abs(line.edge(rtl) - next_line.edge(rtl)) > scale):
            break
        wrapped.insert(0, line)
    return wrapped


def without_reply_controls(lines, scale):
    pair = {"replyforward", "forwardreply", "رداعادةتوجيه", "اعادةتوجيهرد"}
    for size in (3, 2, 1):
        if len(lines) <= size:
            continue
        controls = lines[-size:]
        if (controls[-1].y - controls[0].y > scale * 1.4
                or controls[0].y - lines[-size - 1].y < scale * 2.5):
            continue
        words = [word for line in controls for word in line.words]
        labels = {compact(word.text) for word in words if word.confidence >= 65}
        arabic_actions = (
            size > 1 and {"رد", "اعادة"} <= {compact(word.text) for word in words}
            and labels <= {"رد", "اعادة", "توجيه"}
        )
        if compact(" ".join(line.text for line in controls)) in pair or arabic_actions:
            return lines[:-size]
    return lines


def body_text(lines):
    result = []
    for line in lines:
        tokens = []
        for index, word in enumerate(line.words):
            previous = line.words[index - 1] if index else None
            if (previous and tokens[-1].lower() in ("http", "https", "http:", "https:", "http://", "https://")
                    and WEB_URL.match(tokens[-1] + word.text)
                    and abs(word.left - previous.right) <= line.font * .45):
                tokens[-1] += word.text
            else:
                tokens.append(word.text)
        result.append(" ".join(tokens))
    return "\n".join(result)


def line_in_message(line, start, end, rtl, scale):
    inside, outside = [], []
    for word in line.words:
        edge = word.right if rtl else word.left
        (inside if start <= edge <= end else outside).append(word)
    if not inside:
        return None
    if not outside:
        return line
    # Sparse OCR can assign two columns to one row. Only split off words
    # across a column-sized gap, so indented or mixed-direction text survives.
    left = min(word.left for word in inside)
    right = max(word.right for word in inside)
    if all(max(left - word.right, word.left - right) >= scale * 2 for word in outside):
        return Line(tuple(inside))
    return line if start <= line.edge(rtl) <= end else None


def find_message(lines, width, height, rtl, chrome):
    if not lines or not width or not height:
        return None
    scale = max(8, median(line.font for line in lines))
    upper = [line for line in lines if line.y <= height * .55]
    if len(upper) > 250:
        return None
    badge_titles = []
    if chrome:
        badge_rows = [line for line in upper if INBOX_BADGE.fullmatch(line.text)]
        for line in upper:
            badge = inbox_badge_start(line)
            if badge is not None or has_adjacent_inbox_badge(line, badge_rows, rtl):
                title = " ".join(word.text for word in line.words[:badge])
                if "@" not in title and "://" not in title and any(char.isalpha() for char in title):
                    badge_titles.append(line)
    headers = []
    standalone_headers = []
    for row in upper:
        recipient_row = is_recipient(row)
        recipient = row if recipient_row else next((
            line for line in upper if 0 < line.y - row.y <= scale * 3.5
            and abs(line.edge(rtl) - row.edge(rtl)) <= scale * 4 and is_recipient(line)
        ), None)
        if not recipient_row and badge_titles:
            address = standalone_address(row)
            if address:
                standalone = standalone_header(row, address, upper, badge_titles, rtl, scale, recipient)
                if standalone:
                    standalone_headers.append(standalone)
        matches = [] if recipient_row else addresses(
            row, allow_bare=bool(recipient and (chrome or BARE_ADDRESS.fullmatch(row.text))),
        )
        if not matches and not (chrome and recipient_row):
            continue
        nearby = [line for line in upper if 0 < row.y - line.y <= scale * 3.3
                  and abs(row.edge(rtl) - line.edge(rtl)) <= scale * 4.3]
        metadata = BRACKETED_ADDRESS.sub("", row.text)
        for address, _ in matches:
            metadata = metadata.replace(address, "")
        metadata = re.sub(r"\s*\d{1,2}:\d{2}(?:\s*[AP]M)?\s*$", "", metadata, flags=re.I)
        if matches and is_name(metadata.strip()):
            display = row
        else:
            display = next((line for line in reversed(nearby)
                            if not is_recipient(line) and is_name(line.text)), None)
        if not display:
            continue
        confirmed_header = recipient is not None and (chrome or bool(matches))
        wrapped = title_above(lines, display, rtl, scale, width, confirmed_header)
        if not wrapped:
            continue
        if not recipient:
            has_nearby_timestamp = any(
                abs(line.y - display.y) <= scale * .8 and CLOCK.search(line.text) for line in upper
            )
            if not (chrome and row.y <= height * .34 and has_nearby_timestamp
                    and BRACKETED_ADDRESS.search(row.text)):
                continue
        headers.append((display.y, row, matches, recipient, wrapped))

    headers.extend(standalone_headers)
    for display_y, row, matches, recipient, wrapped in sorted(
        headers, key=lambda header: (header[0], not header[2])
    ):
        leading = wrapped[0].edge(rtl)
        lower = (recipient or row).y + scale * .8
        if not recipient:
            lower += scale * .6
        # Wide mail views separate the message from the navigation pane. A narrow
        # view keeps the whole width so indented and mixed-direction lines survive.
        wide = width > height * 1.05
        rail = any(compact(line.text) in {"calendar", "keep", "tasks", "contacts"}
                   and ((line.edge(True) < width * .09) if rtl else (line.edge(False) > width * .91))
                   for line in lines)
        edge = width * .09 if rail else 0
        start = edge if rtl else leading - scale * 2
        end = leading + scale * 2 if rtl else width - edge
        content = []
        for line in lines:
            if line.y <= lower:
                continue
            selected = line_in_message(line, start, end, rtl, scale) if wide else line
            if selected:
                content.append(selected)
        content = without_reply_controls(content, scale)
        if not any(any(char.isalpha() for char in line.text) for line in content):
            continue

        uncertain = []
        sender = ""
        if matches:
            distinct = {address for address, _ in matches}
            distinct.update(
                address
                for other_y, _, candidates, other_recipient, other_titles in headers
                if abs(other_y - display_y) <= scale * 2.5
                and ((recipient is not None and other_recipient is recipient)
                     or (other_titles[-1] is wrapped[-1] and other_recipient is recipient))
                for address, _ in candidates
            )
            if len(distinct) == 1:
                address, confidence = max(matches, key=lambda candidate: candidate[1])
                if confidence >= SENDER_CONFIDENCE:
                    sender = address
                else:
                    uncertain.append("sender")
            else:
                uncertain.append("sender")
        title_tokens = [word for line in wrapped for word in subject_words(line, chrome)]
        if any(word.confidence < 75 for word in title_tokens):
            uncertain.append("subject")
        if not recipient or any(word.confidence < 55 and any(char.isalnum() for char in word.text)
                                for line in content for word in line.words):
            uncertain.append("body")
        return {
            "sender": sender,
            "subject": " ".join(word.text for word in title_tokens),
            "body": body_text(content),
        }, uncertain
    return None
