import unittest

from email_upload import UploadError, screenshot_draft
from url_checker import extract_urls


GMAIL_TRANSCRIPT_EXCERPT = """Q_ Search mail
حم
MM _ Gmail
see
© ©
3-
ا
7
ا © لا
<

>

=
اسح اس 1"""

VERIFICATION_SENDER = "security@account-check.example"
VERIFICATION_SUBJECT = "Urgent: Verify Your Account"
VERIFICATION_URL = "https://account-check.example/verify"
VERIFICATION_BODY = (
    "Dear Customer,\n"
    "Your account will be suspended within 24 hours unless you verify your information.\n"
    f"Please visit: {VERIFICATION_URL}\n"
    "Thank you,\n"
    "Account Security Team"
)


def word(text, left, width, height, confidence=95):
    return (text, left, width, height, confidence)


def tsv(width, height, rows):
    """Fixture rows are positioned like word groups in a Tesseract TSV."""
    lines = ["level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"]
    lines.append(f"1\t1\t0\t0\t0\t0\t0\t0\t{width}\t{height}\t-1\t")
    for index, (top, words) in enumerate(rows, 1):
        for number, (text, left, word_width, word_height, score) in enumerate(words, 1):
            lines.append(
                f"5\t1\t{index}\t1\t1\t{number}\t{left}\t{top}\t{word_width}\t{word_height}\t{score}\t{text}"
            )
    return "\n".join(lines)


def desktop_rows(sender="<notice@example.test>"):
    return [
        (24, [word("Gmail", 20, 64, 18)]),
        (28, [word("Search", 135, 44, 11), word("mail", 185, 24, 11)]),
        (83, [word("Archive", 251, 42, 13), word("Report", 300, 39, 13), word("spam", 344, 29, 13)]),
        (146, [word("Project", 301, 69, 22), word("review", 376, 64, 22),
               word("_", 443, 6, 32, 0), word("inicx", 466, 27, 9, 42)]),
        (153, [word("Inbox", 21, 40, 13)]),
        (190, [word("Academic", 300, 67, 12), word("Office", 373, 41, 12), word(sender, 421, 122, 12)]),
        (190, [word("9:42 AM", 1200, 62, 12)]),
        (213, [word("tome»", 300, 42, 9, 55)]),
        (225, [word("Tasks", 1365, 39, 13)]),
        (255, [word("Hello students,", 301, 103, 16)]),
        (292, [word("The Inbox stays open.", 301, 190, 16)]),
        (307, [word("Drafts", 21, 41, 13)]),
        (330, [word("https:", 301, 35, 17, 48), word("//example.test/path?a=1", 339, 188, 15, 52)]),
        (406, [word("Questions: team@example.test.", 301, 296, 16)]),
        (467, [word("Reply", 320, 37, 16)]),
        (468, [word("Forward", 404, 55, 13)]),
    ]


def synthetic_verification_rows(sender_confidence=95, show_header=True):
    # The pasted transcript stops at the toolbar. Everything after that
    # excerpt, including the coordinates, is a synthetic reproduction.
    rows = [(12 + index * 8, [word(text, 14, 90, 10)])
            for index, text in enumerate(GMAIL_TRANSCRIPT_EXCERPT.splitlines()) if text]
    rows.extend([
        (148, [word("Urgent:", 286, 78, 22), word("Verify", 376, 62, 22),
               word("Your", 450, 49, 22), word("Account", 510, 90, 22),
               word("_", 611, 8, 22), word("inbox", 628, 45, 22), word("x", 682, 15, 22)]),
        (200, [word("Inbox", 20, 41, 14)]),
    ])
    if show_header:
        rows.extend([
            (188, [word("Account Security Team", 330, 173, 15)]),
            (213, [word(VERIFICATION_SENDER, 330, 220, 15, sender_confidence)]),
            (237, [word("to", 330, 13, 12)]),
            (238, [word("me", 350, 16, 12)]),
        ])
    for index, text in enumerate(VERIFICATION_BODY.splitlines()):
        content = [word(text, 286, 580, 16)]
        if index == 0:
            content.insert(0, word("Starred", 20, 63, 14))
        rows.append((278 + index * 33, content))
    return rows


class ScreenshotLayoutTests(unittest.TestCase):
    def test_pasted_transcript_excerpt_does_not_invent_unseen_fields(self):
        fields, flags, transcript, focused = screenshot_draft(GMAIL_TRANSCRIPT_EXCERPT, "en")
        self.assertFalse(focused)
        self.assertEqual(transcript, GMAIL_TRANSCRIPT_EXCERPT)
        self.assertEqual(fields, {"sender": "", "subject": "", "body": GMAIL_TRANSCRIPT_EXCERPT})
        self.assertEqual(flags, ["body"])

    def test_gmail_address_without_display_name_uses_aligned_recipient_caret(self):
        # Layout measured from the failing PNG. The standalone sender has
        # no display name between it and the badged subject.
        rows = [
            (34, [word("fh", 97, 18, 29), word("Gmail", 167, 94, 29)]),
            (38, [word("©", 393, 20, 19), word("Search", 421, 72, 19), word("mail", 509, 62, 19)]),
            (226, [word("Urgent:", 457, 129, 37), word("Verify", 599, 103, 39),
                   word("Your", 714, 80, 29), word("Account", 806, 149, 29),
                   word("_", 957, 12, 48), word("inbox", 987, 52, 17), word("x", 1051, 11, 12)]),
            (243, [word("Inbox", 108, 65, 21)]),
            (296, [word("Starred", 107, 80, 19)]),
            (310, [word(VERIFICATION_SENDER, 482, 417, 25)]),
            (314, [word("Tue, Nov 25, 10:24AM علو &", 1137, 355, 17)]),
            (348, [word("tome", 482, 57, 15), word("v", 552, 12, 7)]),
            (348, [word("Snoozed", 107, 94, 19)]),
            (450, [word("Drafts", 108, 66, 20)]),
            (792, [word("@", 676, 20, 19), word("Forward", 711, 100, 19)]),
            (792, [word("©", 476, 20, 24), word("Reply", 509, 72, 24)]),
        ]
        rows.extend((top, [word(text, 480, 725, 19)])
                    for top, text in zip((420, 482, 542, 624, 665), VERIFICATION_BODY.splitlines()))
        fields, flags, transcript, focused = screenshot_draft(tsv(1672, 941, rows), "en")
        self.assertTrue(focused)
        self.assertEqual(flags, [])
        self.assertEqual(fields, {
            "sender": VERIFICATION_SENDER, "subject": VERIFICATION_SUBJECT, "body": VERIFICATION_BODY,
        })
        self.assertEqual(extract_urls(fields["body"]), [VERIFICATION_URL])
        self.assertIn("tome v", transcript)
        self.assertIn("@ Forward", transcript)
        rows[7] = (348, [word("tome", 482, 57, 15), word("v", 552, 12, 15)])
        ambiguous, _, _, _ = screenshot_draft(tsv(1672, 941, rows), "en")
        self.assertEqual(ambiguous["sender"], "")

    def test_gmail_badge_and_split_header_preserve_verification_fields(self):
        fields, flags, transcript, focused = screenshot_draft(tsv(1280, 760, synthetic_verification_rows()), "en")
        self.assertTrue(focused)
        self.assertEqual(flags, [])
        self.assertEqual(fields, {
            "sender": VERIFICATION_SENDER, "subject": VERIFICATION_SUBJECT, "body": VERIFICATION_BODY,
        })
        self.assertEqual(extract_urls(fields["body"]), [VERIFICATION_URL])
        for original in ("Q_ Search mail", "اسح اس 1", "_ inbox x", "Starred"):
            self.assertIn(original, transcript)

    def test_gmail_small_inbox_badge_with_standalone_sender(self):
        # Geometry based on the Gmail captures where OCR omitted the separator
        # or emitted the Inbox badge in a separate word-box row.
        title = [word("Storage", 454, 126, 27), word("notice", 594, 100, 27)]
        small_badge = [word("Inbox", 723, 46, 15), word("x", 780, 11, 11)]
        sender = "support@example.test"
        body = "Review your settings at https://example.test/settings."
        rows = [
            (34, [word("Gmail", 166, 87, 26)]),
            (245, [word("Inbox", 103, 57, 17)]),
            (292, [word(sender, 458, 244, 24)]),
            (297, [word("Mon, Nov 24, 10:15 AM", 1212, 204, 17)]),
            (331, [word("tome", 457, 50, 13), word("v", 520, 11, 6)]),
            (396, [word("Sent", 103, 42, 17)]),
            (396, [word(body, 458, 680, 20)]),
        ]
        for badge_rows in ([(213, title + small_badge)], [(213, title), (224, small_badge)]):
            with self.subTest(badge_rows=badge_rows):
                fields, flags, transcript, focused = screenshot_draft(tsv(1819, 865, rows + badge_rows), "en")
                self.assertTrue(focused)
                self.assertEqual(flags, [])
                self.assertEqual(fields, {"sender": sender, "subject": "Storage notice", "body": body})
                self.assertIn("Inbox x", transcript)
                self.assertIn("Sent", transcript)

        # Full-size text or a disconnected sidebar badge is insufficient to
        # promote a bare address to the sender field.
        for badge_rows in (
            [(213, title + [word("Inbox", 723, 72, 27), word("x", 805, 14, 20)])],
            [(213, title), (224, [word("Inbox", 103, 46, 15), word("x", 160, 11, 11)])],
        ):
            with self.subTest(badge_rows=badge_rows):
                fields, _, _, focused = screenshot_draft(tsv(1819, 865, rows + badge_rows), "en")
                self.assertFalse(focused)
                self.assertEqual(fields["sender"], "")
                self.assertEqual(fields["subject"], "")

    def test_gmail_badge_does_not_promote_a_standalone_address_in_the_body(self):
        rows = synthetic_verification_rows(show_header=False)
        rows.append((193, [word("Contact the support team", 286, 210, 16)]))
        rows.append((215, [word(VERIFICATION_SENDER, 286, 220, 15)]))
        rows.append((310, [word(VERIFICATION_SENDER, 286, 220, 15)]))
        fields, _, transcript, _ = screenshot_draft(tsv(1280, 760, rows), "en")
        self.assertEqual(fields["sender"], "")
        self.assertIn(VERIFICATION_SENDER, transcript)

    def test_low_confidence_standalone_header_keeps_sender_blank(self):
        fields, flags, _, focused = screenshot_draft(tsv(1280, 760, synthetic_verification_rows(59)), "en")
        self.assertTrue(focused)
        self.assertEqual(fields["sender"], "")
        self.assertEqual(fields["subject"], VERIFICATION_SUBJECT)
        self.assertEqual(fields["body"], VERIFICATION_BODY)
        self.assertIn("sender", flags)

    def test_standalone_sender_can_use_aligned_display_name_without_recipient_text(self):
        rows = [row for row in synthetic_verification_rows() if row[0] not in (237, 238)]
        fields, flags, _, focused = screenshot_draft(tsv(1280, 760, rows), "en")
        self.assertTrue(focused)
        self.assertEqual(fields["sender"], VERIFICATION_SENDER)
        self.assertEqual(fields["subject"], VERIFICATION_SUBJECT)
        self.assertEqual(fields["body"], VERIFICATION_BODY)
        self.assertEqual(flags, ["body"])

    def test_competing_standalone_addresses_in_same_header_stay_blank(self):
        rows = synthetic_verification_rows()
        rows.append((223, [word("other@example.test", 330, 147, 15)]))
        fields, flags, _, focused = screenshot_draft(tsv(1280, 760, rows), "en")
        self.assertTrue(focused)
        self.assertEqual(fields["sender"], "")
        self.assertEqual(fields["subject"], VERIFICATION_SUBJECT)
        self.assertEqual(fields["body"], VERIFICATION_BODY)
        self.assertIn("sender", flags)

    def test_sender_split_at_visible_at_sign_requires_geometry_and_confidence(self):
        for left, confidence, expected in (
            (388, 93, VERIFICATION_SENDER), (388, 12, ""), (420, 93, ""),
        ):
            with self.subTest(left=left, confidence=confidence):
                rows = synthetic_verification_rows()
                sender_index = next(index for index, (top, _) in enumerate(rows) if top == 213)
                rows[sender_index] = (213, [
                    word("security", 330, 60, 16, 95), word("@account-check.example", left, 168, 16, confidence),
                ])
                fields, flags, _, focused = screenshot_draft(tsv(1280, 760, rows), "en")
                self.assertEqual(fields["sender"], expected)
                if left == 388:
                    self.assertTrue(focused)
                    self.assertEqual(fields["subject"], VERIFICATION_SUBJECT)
                    self.assertEqual(fields["body"], VERIFICATION_BODY)
                    self.assertEqual("sender" in flags, confidence < 70)

    def test_desktop_extracts_header_and_body_and_keeps_full_transcript(self):
        fields, uncertain, transcript, focused = screenshot_draft(tsv(1440, 900, desktop_rows()), "en")
        self.assertTrue(focused)
        self.assertEqual(fields, {
            "sender": "notice@example.test", "subject": "Project review",
            "body": "Hello students,\nThe Inbox stays open.\nhttps://example.test/path?a=1\nQuestions: team@example.test.",
        })
        self.assertEqual(uncertain, ["body"])
        for original in ("Gmail", "Search mail", "inicx", "Drafts", "Reply", "Forward"):
            self.assertIn(original, transcript)

    def test_mobile_detects_wrapped_subject_and_does_not_adopt_body_address(self):
        rows = [
            (17, [word("Archive Report spam Delete", 16, 210, 13)]),
            (68, [word("Schedule", 20, 90, 23), word("update", 118, 77, 23)]),
            (99, [word("for", 20, 26, 17), word("the", 52, 29, 17), word("project", 88, 78, 17),
                  word("tbo", 187, 28, 8, 22)]),
            (144, [word("Academic", 56, 63, 12), word("Office", 126, 45, 12)]),
            (169, [word("to me", 56, 42, 9)]),
            (211, [word("Hello team", 20, 100, 15)]),
            (250, [word("Contact <team@example.test> for questions", 20, 320, 15)]),
        ]
        fields, _, transcript, focused = screenshot_draft(tsv(390, 680, rows), "en")
        self.assertTrue(focused)
        self.assertEqual(fields["sender"], "")
        self.assertEqual(fields["subject"], "Schedule update for the project")
        self.assertIn("Contact <team@example.test> for questions", fields["body"])
        self.assertIn("tbo", transcript)

    def test_rtl_geometry_is_selected_even_with_an_english_interface(self):
        rows = [
            (24, [word("Gmail", 1354, 64, 18)]),
            (28, [word("Search mail", 1234, 71, 11)]),
            (145, [word("تحديث", 1078, 61, 22), word("المشروع", 965, 101, 22),
                   word("silat", 904, 49, 9, 29)]),
            (187, [word("الأكاديمية", 1045, 94, 16), word("<notice@example.test>\u200f", 850, 128, 12)]),
            (214, [word("إلى ▾", 1111, 28, 10, 50)]),
            (255, [word("يرجى مراجعة الجدول.", 963, 176, 15)]),
            (274, [word("Contacts", 16, 60, 13)]),
            (291, [word("https://example.test/schedule", 930, 208, 15)]),
            (330, [word("Starred", 1367, 51, 13)]),
            (335, [word("للاستفسارات راسلوا team@example.test", 858, 281, 16)]),
        ]
        fields, uncertain, _, focused = screenshot_draft(tsv(1440, 900, rows), "en")
        self.assertTrue(focused)
        self.assertEqual(fields["sender"], "notice@example.test")
        self.assertEqual(fields["subject"], "تحديث المشروع")
        self.assertIn("يرجى مراجعة الجدول.", fields["body"])
        self.assertIn("https://example.test/schedule", fields["body"])
        self.assertNotIn("sender", uncertain)
        self.assertNotIn("Starred", fields["body"])
        self.assertNotIn("Contacts", fields["body"])

    def test_bare_inline_address_and_compact_title_keep_body_and_skip_recipient(self):
        rows = [
            (82, [word("Archive", 270, 51, 12)]),
            (84, [word("Report", 342, 48, 12), word("spam", 396, 42, 12)]),
            (84, [word("Delete", 460, 46, 12)]),
            (144, [word("New", 260, 38, 18), word("login", 308, 47, 18),
                   word("notification", 365, 117, 18)]),
            (183, [word("Bank Security", 307, 115, 18),
                   word("alerts@bank.example", 432, 158, 16), word("9:42 AM", 1110, 62, 12)]),
            (211, [word("to", 307, 14, 12), word("owner@example.com", 326, 138, 12)]),
            (244, [word("Starred", 24, 53, 15), word("A login was detected.", 260, 165, 16)]),
            (279, [word("Inbox notifications stay on.", 260, 223, 16)]),
        ]
        fields, _, transcript, focused = screenshot_draft(tsv(1280, 760, rows), "en")
        self.assertTrue(focused)
        self.assertEqual(fields, {
            "sender": "alerts@bank.example", "subject": "New login notification",
            "body": "A login was detected.\nInbox notifications stay on.",
        })
        self.assertIn("Starred", transcript)
        self.assertIn("owner@example.com", transcript)

    def test_low_confidence_address_stays_in_transcript_and_out_of_sender(self):
        rows = desktop_rows()
        top, header = rows[5]
        rows[5] = (top, header[:-1] + [word("<notice@example.test>", 421, 122, 12, 44)])
        fields, uncertain, transcript, focused = screenshot_draft(tsv(1440, 900, rows), "en")
        self.assertTrue(focused)
        self.assertEqual(fields["sender"], "")
        self.assertIn("sender", uncertain)
        self.assertIn("notice@example.test", transcript)

    def test_explicit_header_with_low_confidence_sender_stays_blank(self):
        rows = [
            (25, [word("From:", 30, 40, 18), word("notice@example.test", 76, 160, 18, 59)]),
            (52, [word("Subject:", 30, 62, 18), word("Schedule", 99, 80, 18)]),
            (96, [word("Please review the schedule.", 30, 240, 18)]),
        ]
        fields, uncertain, _, _ = screenshot_draft(tsv(680, 340, rows), "en")
        self.assertEqual(fields, {
            "sender": "", "subject": "Schedule", "body": "Please review the schedule.",
        })
        self.assertEqual(uncertain, ["sender"])

    def test_multiple_header_addresses_are_uncertain_and_left_blank(self):
        fields, uncertain, transcript, focused = screenshot_draft(
            tsv(1440, 900, desktop_rows("<first@example.test><second@example.test>")), "en",
        )
        self.assertTrue(focused)
        self.assertEqual(fields["sender"], "")
        self.assertIn("sender", uncertain)
        self.assertIn("second@example.test", transcript)

    def test_ambiguous_gmail_view_keeps_message_and_does_not_extract_a_quoted_sender(self):
        rows = [
            (24, [word("Gmail", 20, 64, 18)]),
            (138, [word("Here is a forwarded note.", 250, 190, 15)]),
            (184, [word("From: visitor@example.test", 250, 240, 15)]),
            (208, [word("Subject: Quoted subject", 250, 230, 15)]),
        ]
        fields, uncertain, transcript, focused = screenshot_draft(tsv(1440, 900, rows), "en")
        self.assertFalse(focused)
        self.assertEqual(fields["sender"], "")
        self.assertEqual(fields["subject"], "")
        self.assertEqual(fields["body"], transcript)
        self.assertEqual(uncertain, ["body"])

    def test_cropped_explicit_header_preserves_forwarded_headers_inside_body(self):
        text = (
            "From: notice@example.test\nSubject: Original subject\n\n"
            "Here is the reply.\nFrom: quoted@example.test\nSubject: Quoted subject"
        )
        fields, uncertain, transcript, focused = screenshot_draft(text, "en")
        self.assertEqual(fields["sender"], "notice@example.test")
        self.assertEqual(fields["subject"], "Original subject")
        self.assertIn("From: quoted@example.test", fields["body"])
        self.assertIn("Subject: Quoted subject", fields["body"])
        self.assertEqual(uncertain, [])
        self.assertEqual(transcript, text)
        self.assertFalse(focused)

    def test_no_words_return_the_localized_empty_ocr_error(self):
        with self.assertRaisesRegex(UploadError, "upload.ocr_empty"):
            screenshot_draft(tsv(1440, 900, []), "en")

    def test_cropped_arabic_header_accepts_explicit_label_after_latin_address(self):
        rows = [
            (40, [word("office@example.test", 650, 156, 24),
                  word("المرسل:", 819, 64, 25)]),
            (100, [word("الموضوع:", 799, 84, 25), word("اجتماع المشروع", 599, 180, 24)]),
            (160, [word("يرجى مراجعة جدول الاجتماع", 555, 328, 24)]),
        ]
        fields, uncertain, _, focused = screenshot_draft(tsv(1000, 320, rows), "ar")
        self.assertEqual(fields, {
            "sender": "office@example.test", "subject": "اجتماع المشروع", "body": "يرجى مراجعة جدول الاجتماع",
        })
        self.assertEqual(uncertain, [])
        self.assertFalse(focused)
