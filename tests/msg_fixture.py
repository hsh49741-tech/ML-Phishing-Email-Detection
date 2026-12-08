"""Construct small MSG fixtures from the CFB and MSG record layouts."""

import struct

FREE = 0xFFFFFFFF
END = 0xFFFFFFFE
FAT = 0xFFFFFFFD
SECTOR = 512
MINI = 64


def _pad(data, width):
    return data + bytes(-len(data) % width)


def _compound_file(streams):
    # Use regular sectors for tables and the root stream, mini-sectors for properties.
    entries = [{"name": "Root Entry", "kind": 5, "children": []}]
    parents = {(): 0}
    mini_links = []
    mini_data = bytearray()

    def add(parent, name, kind, **values):
        index = len(entries)
        entries.append({"name": name, "kind": kind, "children": [], **values})
        entries[parent]["children"].append(index)
        return index

    for path, data in streams.items():
        for size in range(1, len(path)):
            group = path[:size]
            if group not in parents:
                parents[group] = add(parents[group[:-1]], group[-1], 1)
        assert 0 < len(data) < 4096
        start = len(mini_links)
        blocks = (len(data) + MINI - 1) // MINI
        mini_links.extend(range(start + 1, start + blocks))
        mini_links.append(END)
        mini_data.extend(_pad(data, MINI))
        add(parents[path[:-1]], path[-1], 2, start=start, size=len(data))

    def tree(nodes, depth=0, deepest=0):
        if not nodes:
            return FREE
        pivot = len(nodes) // 2
        index = nodes[pivot]
        record = entries[index]
        record["color"] = int(depth < deepest or depth == 0)
        record["left"] = tree(nodes[:pivot], depth + 1, deepest)
        record["right"] = tree(nodes[pivot + 1:], depth + 1, deepest)
        return index

    for entry in entries:
        children = sorted(entry["children"], key=lambda i: (len(entries[i]["name"]), entries[i]["name"].upper()))
        entry["child"] = tree(children, deepest=max(0, len(children).bit_length() - 1))

    dir_count = (len(entries) * 128 + SECTOR - 1) // SECTOR
    mini_table = _pad(struct.pack(f"<{len(mini_links)}I", *mini_links), SECTOR)
    mini_table_count = len(mini_table) // SECTOR
    mini_sector = 1 + dir_count
    root_sector = mini_sector + mini_table_count
    root_data = _pad(mini_data, SECTOR)
    entries[0].update(start=root_sector, size=len(mini_data))
    directory = bytearray()
    for entry in entries:
        name = (entry["name"] + "\0").encode("utf-16-le")
        directory.extend(struct.pack(
            "<64sHBBIII16sIQQIQ", name, len(name), entry["kind"], entry.get("color", 1),
            entry.get("left", FREE), entry.get("right", FREE), entry["child"],
            bytes(16), 0, 0, 0, entry.get("start", END), entry.get("size", 0),
        ))

    links = [FAT]
    for start, count in ((1, dir_count), (mini_sector, mini_table_count),
                         (root_sector, len(root_data) // SECTOR)):
        links.extend(range(start + 1, start + count))
        links.append(END)
    assert len(links) <= 128
    header = bytearray(SECTOR)
    header[:8] = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
    struct.pack_into("<5H", header, 24, 0x003E, 3, 0xFFFE, 9, 6)
    struct.pack_into("<9I", header, 40, 0, 1, 1, 0, 4096, mini_sector, mini_table_count, END, 0)
    struct.pack_into("<109I", header, 76, 0, *([FREE] * 108))
    regular_fat = struct.pack("<128I", *(links + [FREE] * (128 - len(links))))
    return bytes(header) + regular_fat + _pad(directory, SECTOR) + mini_table + root_data


def message(*, sender="support@cloud-storage.example", subject="Your Storage Plan Needs Attention",
            plain="Review your storage settings at https://cloud-storage.example/settings.",
            html="", include_metadata=True, recipient_only=False, message_class="IPM.Note"):
    streams = {}
    top = {}
    child_props = {}

    def put(tag, data, storage=None):
        path = (storage,) if storage else ()
        streams[(*path, f"__substg1.0_{tag:08X}")] = data
        props = top if storage is None else child_props.setdefault(storage, {})
        props[tag] = struct.pack("<II", len(data), 0)

    def text(tag, value, storage=None):
        if value:
            put(tag, (value + "\0").encode("utf-16-le"), storage)

    text(0x001A001F, message_class)
    text(0x5D01001F, sender)
    text(0x0037001F, subject)
    text(0x1000001F, plain)
    if html:
        put(0x10130102, html.encode("utf-8"))
    if include_metadata:
        lines = ([f"From: Storage Support <{sender}>"] if sender else [])
        if not recipient_only:
            lines.extend(["To: Student <student@example.test>", "Cc: Archive <archive@example.test>"])
        lines.extend(["Reply-To: help@example.test", "Date: Thu, 26 Nov 2026 10:00:00 +0000",
                      "Message-ID: <synthetic-outlook@example.test>", "Return-Path: bounce@example.test"])
        text(0x007D001F, "\r\n".join(lines) + "\r\n\r\n")
        recipient = "__recip_version1.0_#00000000"
        text(0x39FE001F, "student@example.test", recipient)
        child_props[recipient][0x0C150003] = struct.pack("<II", 1, 0)
        attachment = "__attach_version1.0_#00000000"
        text(0x3707001F, "storage-guide.pdf", attachment)
        text(0x370E001F, "application/pdf", attachment)
        child_props[attachment][0x37050003] = struct.pack("<II", 1, 0)
        put(0x37010102, b"synthetic attachment content excluded from analysis", attachment)

    def property_entries(values):
        return b"".join(struct.pack("<II8s", tag, 2, data) for tag, data in sorted(values.items()))

    streams[("__properties_version1.0",)] = struct.pack(
        "<8xIIII8x", int(include_metadata), int(include_metadata),
        int(include_metadata), int(include_metadata),
    ) + property_entries(top)
    for storage, props in child_props.items():
        streams[(storage, "__properties_version1.0")] = bytes(8) + property_entries(props)
    return _compound_file(streams)

