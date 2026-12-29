"""Locate supplied excerpts in a local DOCX. Never edits, uploads or estimates a score."""
import argparse
from bisect import bisect_right
import json
from pathlib import Path
import re
import sys
import unicodedata

from audit import read_doc


def normalize(s):
    # Keep decimal points, minus signs, superscripts and word boundaries.
    s = unicodedata.normalize("NFC", s).translate(str.maketrans("，：；（）％", ",:;()%"))
    return re.sub(r"\s+", " ", s).strip()


def locate(paragraphs, entries):
    if not isinstance(entries, list) or not entries:
        raise ValueError("需要非空片段数组")
    ids, starts, parts = [], [], []
    offset = 0
    for i, paragraph in paragraphs.items():
        part = normalize(paragraph)
        if not part:
            continue
        ids.append(i)
        starts.append(offset)
        parts.append(part)
        offset += len(part)
    text = "".join(parts)
    results = []
    for n, entry in enumerate(entries, 1):
        if not isinstance(entry, dict) or not isinstance(entry.get("excerpt"), str):
            raise ValueError(f"第 {n} 项缺少 excerpt 字符串")
        needle = normalize(entry["excerpt"])
        if not needle:
            raise ValueError(f"第 {n} 项片段为空")
        hits, pos = [], 0
        while (pos := text.find(needle, pos)) >= 0:
            left = bisect_right(starts, pos) - 1
            right = bisect_right(starts, pos + len(needle) - 1) - 1
            hits.append({"paragraphs": ids[left:right + 1], "start": pos - starts[left] + 1})
            pos += 1
        status = "not_found" if not hits else "ambiguous" if len(hits) > 1 else "candidate"
        results.append({"id": n, "source": entry.get("source"), "page": entry.get("page"),
                        "status": status, "hits": hits})
    return results


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("docx", type=Path)
    ap.add_argument("matches", type=Path)
    ap.add_argument("--sha256", help="Expected hash of the submitted DOCX")
    args = ap.parse_args()
    info, paragraphs, _ = read_doc(args.docx, None, None)
    if args.sha256 and args.sha256.lower() != info["sha256"]:
        raise ValueError("送检稿与当前 DOCX 的哈希不一致")
    entries = json.loads(args.matches.read_text(encoding="utf-8-sig"))
    print(json.dumps({"sha256": info["sha256"], "hashChecked": bool(args.sha256),
                      "tables": info["tables"], "trackedChanges": info["trackedChanges"],
                      "matches": locate(paragraphs, entries)}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError) as exc:
        sys.exit(str(exc))
