"""Read bounded CSV/XLSX text and write formula-free Excel workbooks."""

import csv
import io
import re
import zipfile
from pathlib import PurePosixPath
from xml.etree import ElementTree as ET

SHEET_LIMIT = 1024 * 1024
EXPANDED_LIMIT = 4 * 1024 * 1024
MAX_TABLE_CHARACTERS = 500_000
ROW_LIMIT = 20
COLUMN_LIMIT = 32
NAMESPACE = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
RELATIONSHIPS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PACKAGE = "http://schemas.openxmlformats.org/package/2006/relationships"
MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
CELL = re.compile(r"([A-Z]{1,2})[1-9][0-9]{0,6}")
INVALID_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")


def tag(name):
    return "{" + NAMESPACE + "}" + name


def read_xml(archive, name):
    source = archive.read(name).decode("utf-8-sig")
    if re.search(r"<!\s*(?:DOCTYPE|ENTITY)", source, re.IGNORECASE):
        raise ValueError("Unsupported XML declaration")
    return ET.fromstring(source)


def text(parts):
    return "".join(item.text or "" for item in parts.iter(tag("t")))


def read_xlsx(source):
    with zipfile.ZipFile(io.BytesIO(source)) as archive:
        members = archive.infolist()
        names = {item.filename for item in members}
        if (len(members) > 64 or len(members) != len(names)
                or sum(item.file_size for item in members) > EXPANDED_LIMIT
                or any(item.flag_bits & 1 or item.compress_type not in (0, 8)
                       or "vba" in item.filename.lower() for item in members)):
            raise ValueError("Unsupported workbook package")
        book = read_xml(archive, "xl/workbook.xml")
        sheet = book.find(f"{tag('sheets')}/{tag('sheet')}")
        if sheet is None:
            raise ValueError("Missing worksheet")
        relation_id = sheet.get("{" + RELATIONSHIPS + "}id")
        relations = read_xml(archive, "xl/_rels/workbook.xml.rels")
        relation = next((child for child in relations if child.get("Id") == relation_id), None)
        if relation is None or relation.get("TargetMode") == "External":
            raise ValueError("Invalid worksheet relationship")
        path = relation.get("Target", "").removeprefix("/xl/")
        if not re.fullmatch(r"worksheets/[a-zA-Z0-9_-]{1,60}\.xml", path):
            raise ValueError("Invalid worksheet path")
        strings = []
        if "xl/sharedStrings.xml" in names:
            strings = [text(item) for item in read_xml(archive, "xl/sharedStrings.xml").iter(tag("si"))]
            if len(strings) > 4096:
                raise ValueError("Too many shared strings")
        worksheet = read_xml(archive, "xl/" + path)
        for row in worksheet.findall(f"{tag('sheetData')}/{tag('row')}"):
            values = []
            blocked = False
            for cell in row.findall(tag("c")):
                match = CELL.fullmatch(cell.get("r", ""))
                if match is None:
                    raise ValueError("Invalid cell reference")
                index = 0
                for letter in match[1]:
                    index = index * 26 + ord(letter) - 64
                if index > COLUMN_LIMIT or index <= len(values):
                    raise ValueError("Invalid column")
                values.extend([""] * (index - len(values)))
                if cell.find(tag("f")) is not None or cell.get("t") == "e":
                    blocked = True
                    continue
                value = cell.findtext(tag("v"), default="")
                if cell.get("t") == "s":
                    position = int(value)
                    if not 0 <= position < len(strings):
                        raise ValueError("Invalid string reference")
                    value = strings[position]
                elif cell.get("t") == "inlineStr":
                    value = text(cell)
                values[-1] = value
            yield values, blocked


def read_csv(source):
    reader = csv.reader(io.StringIO(source.decode("utf-8-sig"), newline=""), strict=True)
    for row in reader:
        yield row, False


def read_table(filename, source):
    if not source or len(source) > SHEET_LIMIT:
        raise ValueError("File size does not meet the spreadsheet limit")
    extension = PurePosixPath(filename).suffix.lower()
    reader = {".csv": read_csv, ".xlsx": read_xlsx}.get(extension)
    if reader is None:
        raise ValueError("Unsupported spreadsheet type")
    header = None
    records = []
    remaining = MAX_TABLE_CHARACTERS
    for row, blocked in reader(source):
        remaining -= sum(map(len, row))
        if remaining < 0:
            raise ValueError("Spreadsheet text limit exceeded")
        if len(row) > COLUMN_LIMIT or any(len(value) > 50_000 for value in row):
            raise ValueError("Spreadsheet cell or column limit exceeded")
        if not blocked and not any(value.strip() for value in row):
            continue
        if header is None:
            if blocked or any(len(value) > 120 for value in row):
                raise ValueError("Invalid spreadsheet header")
            header = row
            continue
        if len(records) >= ROW_LIMIT or len(row) > len(header):
            raise ValueError("Spreadsheet row limit or column layout exceeded")
        records.append({"cells": row + [""] * (len(header) - len(row)), "blocked": blocked})
    if not header or not records:
        raise ValueError("Spreadsheet needs a header and data rows")
    return header, records


def make_workbook(rows, language="en"):
    sheet = ET.Element("worksheet", {"xmlns": NAMESPACE})
    ET.SubElement(ET.SubElement(sheet, "sheetViews"), "sheetView",
                  workbookViewId="0", rightToLeft="1" if language == "ar" else "0")
    data = ET.SubElement(sheet, "sheetData")
    for line, row in enumerate(rows, 1):
        element = ET.SubElement(data, "row", r=str(line))
        for col, value in enumerate(row, 1):
            letters = chr(64 + col) if col <= 26 else "A" + chr(64 + col - 26)
            coordinate = letters + str(line)
            if type(value) is int:
                ET.SubElement(ET.SubElement(element, "c", r=coordinate), "v").text = str(value)
            else:
                cell = ET.SubElement(element, "c", r=coordinate, t="inlineStr")
                node = ET.SubElement(ET.SubElement(cell, "is"), "t", {"xml:space":"preserve"})
                node.text = INVALID_XML.sub("", str(value))[:32767]
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>')
        archive.writestr("_rels/.rels", f'<Relationships xmlns="{PACKAGE}"><Relationship Id="rId1" Type="{RELATIONSHIPS}/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        archive.writestr("xl/workbook.xml", f'<workbook xmlns="{NAMESPACE}" xmlns:r="{RELATIONSHIPS}"><sheets><sheet name="PhishGuard" sheetId="1" r:id="rId1"/></sheets></workbook>')
        archive.writestr("xl/_rels/workbook.xml.rels", f'<Relationships xmlns="{PACKAGE}"><Relationship Id="rId1" Type="{RELATIONSHIPS}/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
        archive.writestr("xl/worksheets/sheet1.xml", ET.tostring(sheet, encoding="utf-8", xml_declaration=True))
    buffer.seek(0)
    return buffer
