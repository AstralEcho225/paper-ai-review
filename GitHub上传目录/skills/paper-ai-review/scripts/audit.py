"""Offline DOCX inventory and optional Qianbi PDF/manifest checks. Never uploads or edits."""
import argparse
import collections
import difflib
import hashlib
import json
import re
import sys
import unicodedata
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn
from lxml import etree


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def norm(text):
    return unicodedata.normalize("NFKC", text)


def clean(text):
    return re.sub(r"[\W_]", "", norm(text))


def read_doc(path, start, end):
    d = Document(path)
    pars = [(i, p, "".join(t.text or "" for t in p._p.iter(qn("w:t"))).strip())
            for i, p in enumerate(d.paragraphs, 1)]
    def locate(label, after):
        matches = [i for i, _, s in pars if i > after and norm(s) == norm(label)]
        if len(matches) != 1:
            raise ValueError(f"正文边界须唯一，未找到或有重复：{label}")
        return matches[0]
    lo = locate(start, 0) if start else 0
    hi = locate(end, lo) if end else len(pars) + 1
    body, ids = [], []
    for i, p, s in pars:
        if not (lo < i < hi and s):
            continue
        if p.style.name.lower().startswith(("heading", "标题", "title")):
            continue
        if re.match(r"^(?:\d+(?:\.\d+)*\s+\S|第[一二三四五六七八九十\d]+[章节])", s) and len(s) < 55:
            continue
        if p._p.xpath(".//m:oMath") and re.fullmatch(r"\(?[\d.-]+\)?", norm(s)):
            continue
        ids.append(i)
        body.append(s)
    text = "\n".join(body)
    math = d.element.xpath(".//m:oMath")
    fingerprint = hashlib.sha256(b"".join(etree.tostring(m, method="c14n", exclusive=True) for m in math)).hexdigest()
    info = dict(sha256=digest(path), bodyHan=len(re.findall(r"[\u3400-\u4dbf\u4e00-\u9fff]", text)),
                bodyNonspace=len(re.sub(r"\s", "", text)), bodyParagraphs=len(ids), paragraphIds=ids,
                equations=len(math), equationHash=fingerprint, tables=len(d.tables),
                images=len(d.inline_shapes), sections=len(d.sections),
                trackedChanges=bool(d.element.xpath(".//w:ins|.//w:del")))
    if end:
        info["tailHash"] = hashlib.sha256("\n".join(s for i, _, s in pars if i >= hi).encode()).hexdigest()
    return info, {i: s for i, _, s in pars if s}, norm(text)


def compare_paragraphs(old, new):
    before, after = list(old), list(new)
    matcher = difflib.SequenceMatcher(None, list(old.values()), list(new.values()), autojunk=False)
    return [dict(action=op, before={i: old[i][:18] for i in before[a:b]},
                 after={i: new[i][:18] for i in after[c:d]})
            for op, a, b, c, d in matcher.get_opcodes() if op != "equal"]


def segments(chars):
    """Split at colour boundaries, including unmarked text, before removing punctuation."""
    import itertools
    def colour(c):
        rgb = c.get("non_stroking_color")
        if isinstance(rgb, (list, tuple)) and len(rgb) == 3:
            for name, sample in (("red", (.902, .004, .067)), ("amber", (.820, .659, .443))):
                if all(abs(x-y) < .012 for x,y in zip(rgb,sample)):
                    return name
        return "other"
    for kind, group in itertools.groupby(chars, colour):
        if kind != "other":
            text = clean("".join(c["text"] for c in group))
            if text:
                yield kind, text


def display_anchor(source, start, width):
    # Match using cleaned text, but quote the source with decimal points, signs and units intact.
    plain = norm(source)
    positions = [m.start() for m in re.finditer(r"[^\W_]", plain)]
    left = positions[start]
    right = positions[start+width-1]+1
    while left and plain[left-1] in "+-−±.0123456789":
        left -= 1
    while right < len(plain) and plain[right] in ".0123456789%":
        right += 1
    return " ".join(plain[left:right].split())


def locate_segments(paragraphs, rows, width=14):
    # Only unambiguous anchors. Never concatenate across PDF pages or unrelated passages.
    index = {}
    texts = {i:clean(s) for i,s in paragraphs.items()}
    for i,s in texts.items():
        for k in range(len(s)-width+1):
            key=s[k:k+width]
            index[key] = (i,k) if key not in index else None
    hits = collections.defaultdict(lambda:collections.defaultdict(set))
    missed = collections.Counter()
    for page,kind,text in rows:
        found=False
        for k in range(len(text)-width+1):
            item=index.get(text[k:k+width])
            if item is None:
                continue
            i,offset=item
            found=True
            hits[(kind,i)][page].update(range(offset,offset+width))
        if not found and len(text)>=width:
            missed[kind]+=1
    result={}
    for (kind,i),pages in hits.items():
        ids=set().union(*pages.values())
        result.setdefault(kind,{})[i]=dict(pages=sorted(pages), matched=len(ids),
            anchor=display_anchor(paragraphs[i],min(ids),width))
    return result,dict(missed)


def regions(first,flagged,total):
    # In the PDF stream the final count can be joined to chart axis labels 0 and total.
    s=re.sub(r"\s","",norm(first))
    pattern=r"AI特征值:(\d+(?:\.\d+)?)%AI特征字符数:(\d+)"
    labels=("前部20%","中部60%","后部20%")
    m=re.search("".join(re.escape(label)+pattern for label in labels),s)
    if not m:
        return None
    end=m[6]
    if end.endswith("0"+str(total)) and len(end)>len(str(total))+1:
        end=end[:-len(str(total))-1]
    counts=[int(m[2]),int(m[4]),int(end)]
    rates=[float(m[x]) for x in (1,3,5)]
    if sum(counts)!=flagged or any(not 0<=v<=100 for v in rates):
        return None
    if any(abs(100*n/(total*f)-r)>max(.2,250/total/f) for n,r,f in zip(counts,rates,(.2,.6,.2))):
        return None
    return [dict(region=name,rate=r,flagged=n) for name,r,n in zip(labels,rates,counts)]



def report(path, paragraphs):
    import pdfplumber
    with pdfplumber.open(path) as pdf:
        first = re.sub(r"\s", "", norm(pdf.pages[0].extract_text() or ""))
        if "千笔模拟知网" not in first:
            raise ValueError("无法识别千笔模拟知网报告，请人工核实平台和版式")
        match = re.search(r"AI特征值:(\d+(?:\.\d+)?)%.*?AI特征字符数:(\d+)总字符数:(\d+)", first)
        if not match:
            raise ValueError("未提取到全文指标，请人工查看首页")
        score, flagged, total = float(match[1]), int(match[2]), int(match[3])
        if not 0 <= flagged <= total or not total or abs(score-flagged*100/total) > .011:
            raise ValueError("首页分数与字符数不符")
        stream = "".join(c["text"] for c in pdf.pages[0].chars)
        rows=[]
        for p in pdf.pages[1:]:
            rows.extend((p.page_number,kind,text) for kind,text in segments(p.chars))
            p.close()
    found,missed=locate_segments(paragraphs,rows)
    return dict(score=score,flagged=flagged,total=total,
                redPages=sorted({p for p,k,s in rows if k=="red"}),
                possibleParagraphs={i:v["pages"] for i,v in found.get("red",{}).items()},
                colourMatches=found,unlocatedRuns=missed,regions=regions(stream,flagged,total),
                legendMatched=all(k in first for k in ("AI特征显著(计入AI特征字符数)","AI特征疑似(未计入AI特征字符数)")),
                reportSha256=digest(path))



def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("docx", type=Path)
    for k in ("base", "report", "run"):
        parser.add_argument("--"+k, type=Path)
    parser.add_argument("--start", help="正文前的精确标题，标题本身不计入")
    parser.add_argument("--end", help="正文后的精确标题，标题本身不计入")
    a = parser.parse_args()
    info, paragraphs, body = read_doc(a.docx, a.start, a.end)
    result = {"document": info, "range": [a.start, a.end]}
    if a.base:
        before, old_pars, old = read_doc(a.base, a.start, a.end)
        result["paragraphChanges"] = compare_paragraphs(old_pars, paragraphs)
        diff = {k: [before[k], v] for k, v in info.items() if before[k] != v and k != "sha256"}
        for label, pattern in [("numbers",r"[+−-]?\d+(?:[ ,]\d{3}(?!\d))*(?:\.\d+)?%?"), ("citations",r"\[\d+(?:[\s,，、–-]+\d+)*\]")]:
            x, y = (collections.Counter(re.findall(pattern, s)) for s in (old, body))
            if x != y:
                diff[label] = {"removed": x-y, "added": y-x}
        result.update(baseSha256=before["sha256"], changes=diff)
    if a.report:
        result["report"] = report(a.report, paragraphs)
        if a.base:
            changed = {i for op in result["paragraphChanges"] for i in op["after"]}
            result["changedAndFlagged"] = sorted(changed.intersection(result["report"]["possibleParagraphs"]))
        result["pairing"] = "unverified"
    if a.run:
        run = json.loads(a.run.read_text(encoding="utf-8-sig"))
        if run["sha256"].lower() != info["sha256"]:
            raise ValueError("送检稿与当前 DOCX 不匹配")
        if a.report:
            r = result["report"]
            if run.get("reportSha256") != r["reportSha256"] or run.get("score") != r["score"]:
                raise ValueError("报告与送检记录或页面分值不匹配")
            result["pairing"] = "matched"
        result["stage"] = run["stage"]
        result["pageScore"] = run.get("score")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, OSError) as exc:
        sys.exit(str(exc))
