"""Remove specific words from a PDF page's text content stream, so the
underlying extractable/selectable/copyable text no longer contains them
(not merely painted over visually). Works by decoding each Tj/TJ operator
via the active font's ToUnicode CMap, concatenating the decoded text across
the whole page's operator stream, locating the target word(s), and blanking
out (emptying the string argument of) exactly the Tj/TJ operators that
contributed characters to each match. Non-text operators (positioning,
color, clipping, etc.) are left completely untouched, so layout and
everything else on the page is unaffected; the glyphs simply stop being
drawn (and are no longer present in the text layer at all).
"""
import re
from pypdf.generic import ContentStream, ByteStringObject, ArrayObject


def _parse_tounicode(data: bytes):
    """Return dict: code(int) -> decoded str, from a ToUnicode CMap stream."""
    text = data.decode("latin1", errors="replace")
    mapping = {}

    for m in re.finditer(r"beginbfchar(.*?)endbfchar", text, re.S):
        body = m.group(1)
        for pair in re.finditer(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", body):
            src, dst = pair.group(1), pair.group(2)
            code = int(src, 16)
            dst_bytes = bytes.fromhex(dst)
            try:
                ch = dst_bytes.decode("utf-16-be")
            except Exception:
                continue
            mapping[code] = ch

    for m in re.finditer(r"beginbfrange(.*?)endbfrange", text, re.S):
        body = m.group(1)
        for pair in re.finditer(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", body):
            lo, hi, dstlo = pair.group(1), pair.group(2), pair.group(3)
            lo_i, hi_i, dst_i = int(lo, 16), int(hi, 16), int(dstlo, 16)
            for code in range(lo_i, hi_i + 1):
                try:
                    ch = chr(dst_i + (code - lo_i))
                except Exception:
                    continue
                mapping[code] = ch
    return mapping


def _string_arg_bytes(s):
    if hasattr(s, "original_bytes"):
        return s.original_bytes
    if isinstance(s, bytes):
        return s
    return str(s).encode("latin1", errors="replace")


def _decode_bytes(raw, code_to_char, code_bytes=2):
    out = []
    n = len(raw) - (len(raw) % code_bytes)
    for i in range(0, n, code_bytes):
        code = int.from_bytes(raw[i : i + code_bytes], "big")
        out.append(code_to_char.get(code, ""))
    return "".join(out)


def strip_words_from_page(reader, page, target_words):
    """Mutates `page` in place: replaces its content stream with one where
    every Tj/TJ operator contributing a glyph to any of `target_words`
    (matched against the decoded running text of the whole page) has its
    string payload emptied. Returns the number of operators blanked.
    """
    cs = ContentStream(page["/Contents"], reader)
    ops = cs.operations

    res = page["/Resources"]
    font_dict = res["/Font"] if "/Font" in res else {}
    cmap_cache = {}

    def get_cmap_and_width(fname):
        if fname in cmap_cache:
            return cmap_cache[fname]
        m = {}
        code_bytes = 2
        try:
            fobj = font_dict[fname].get_object()
            tu = fobj["/ToUnicode"].get_object()
            m = _parse_tounicode(tu.get_data())
            subtype = str(fobj.get("/Subtype", ""))
            if subtype in ("/Type3", "/Type1", "/TrueType"):
                code_bytes = 1
        except Exception:
            pass
        cmap_cache[fname] = (m, code_bytes)
        return cmap_cache[fname]

    cur_font = None
    running = []  # list of (char, op_index)

    for idx, (args, op) in enumerate(ops):
        if op == b"Tf":
            cur_font = args[0]
        elif op == b"Tj":
            cmap, code_bytes = get_cmap_and_width(cur_font) if cur_font else ({}, 2)
            raw = _string_arg_bytes(args[0])
            decoded = _decode_bytes(raw, cmap, code_bytes)
            for ch in decoded:
                running.append((ch, idx))
        elif op == b"TJ":
            cmap, code_bytes = get_cmap_and_width(cur_font) if cur_font else ({}, 2)
            arr = args[0]
            for item in arr:
                if isinstance(item, (bytes,)) or hasattr(item, "original_bytes"):
                    raw = _string_arg_bytes(item)
                    decoded = _decode_bytes(raw, cmap, code_bytes)
                    for ch in decoded:
                        running.append((ch, idx))
                # numeric kerning adjustments contribute no characters

    full_text = "".join(c[0] for c in running)

    modified_ops = set()
    for word in target_words:
        start = 0
        while True:
            pos = full_text.find(word, start)
            if pos == -1:
                break
            for k in range(pos, pos + len(word)):
                if k < len(running):
                    modified_ops.add(running[k][1])
            start = pos + 1

    for idx in modified_ops:
        args, op = ops[idx]
        if op == b"Tj":
            ops[idx] = ([ByteStringObject(b"")], op)
        elif op == b"TJ":
            ops[idx] = ([ArrayObject([])], op)

    page.replace_contents(cs)
    return len(modified_ops)
