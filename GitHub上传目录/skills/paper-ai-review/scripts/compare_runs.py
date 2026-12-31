"""Compare two verified Qianbi full-report runs locally. Does not edit or upload."""
import argparse
import re
import json
import sys
from pathlib import Path
from collections import Counter
from difflib import SequenceMatcher
from decimal import Decimal
from docx import Document
from audit import read_doc, report
from ai_target import threshold


def load(doc, folder):
    info, paras, _ = read_doc(doc, None, None)
    run = json.loads((folder/'run.json').read_text(encoding='utf-8-sig'))
    if (run.get('platform')!='千笔模拟知网' or run.get('stage')!='report_saved'
        or run.get('sha256','').lower()!=info['sha256']):
        raise ValueError('平台、稿件或报告状态不符')
    r=report(folder/'report.pdf',paras)
    if r['reportSha256']!=run.get('reportSha256') or r['score']!=run.get('score'):
        raise ValueError('报告文件或分数与记录不符')
    if not r['legendMatched'] or (r['flagged'] and not r['colourMatches'].get('red')):
        raise ValueError('图例或显著片段无法自动核实，请人工查看 PDF')
    layout=[p.style.name for p in Document(doc).paragraphs]
    if not paras:
        raise ValueError('无法读取段落，需人工核对稿件')
    return dict(r, docHash=info['sha256'], paragraphs=paras, layout=layout,
                time=run.get('siteTime'), equationHash=info['equationHash'])


def align(a,b):
    old,new=a['paragraphs'],b['paragraphs']
    left,right=list(old),list(new)
    co,cn=Counter(old.values()),Counter(new.values())
    mapping={}
    for kind,x,y,u,v in SequenceMatcher(None,list(old.values()),list(new.values()),autojunk=False).get_opcodes():
        if kind=='equal':
            for i,j in zip(left[x:y],right[u:v]):
                if co[old[i]]==cn[new[j]]==1:
                    mapping[j]=(i,'原文相同')
        elif kind=='replace' and y-x==v-u:
            # Use local context so a change in the bibliography cannot disable
            # paragraph review in an otherwise stable section.
            def anchor(i, j):
                if not (0 <= i < len(left) and 0 <= j < len(right)):
                    return False
                text=old[left[i]]
                return (text==new[right[j]] and co[text]==cn[text]==1
                        and a['layout'][left[i]-1]==b['layout'][right[j]-1])
            stable=(left==right and a['layout']==b['layout'])
            if not stable and not (anchor(x-1,u-1) and anchor(y,v)):
                continue
            old_ids,new_ids=left[x:y],right[u:v]
            if any(i-old_ids[0]!=j-new_ids[0] or a['layout'][i-1]!=b['layout'][j-1]
                   for i,j in zip(old_ids,new_ids)):
                continue
            # No inference of semantic equivalence. Require manual review of positional pairs.
            for i,j in zip(left[x:y],right[u:v]):
                if co[old[i]]==cn[new[j]]==1 and old[i] not in cn and new[j] not in co:
                    mapping[j]=(i,'同位置候选' if stable else '前后段匹配候选')
    return mapping


def summary(a,b,limit):
    if limit is not None:
        threshold(limit, strict=True)
    if a['paragraphs'] and b['paragraphs']:
        head1=next(iter(a['paragraphs'].values()))
        head2=next(iter(b['paragraphs'].values()))
        same=set(a['paragraphs'].values()) & set(b['paragraphs'].values())
        if head1!=head2 and not any(len(s)>=30 for s in same):
            raise ValueError('两稿开头不一致且没有共同长段，请人工确认稿件关系')
    mapping=align(a,b)
    before,after=a['colourMatches'].get('red',{}),b['colourMatches'].get('red',{})
    amber=b['colourMatches'].get('amber',{})
    rows=[]
    cleared=[]
    for j,hit in after.items():
        i,confidence=mapping.get(j,(None,'未对齐'))
        label=('待人工对齐' if i is None else '两轮均有红标' if i in before else '本轮首次定位红标')
        s=b['paragraphs'][j]
        style=b['layout'][j-1].lower()
        keep=style.startswith(('heading','title','label','caption','sources','formula','bibliography','标题','题注','参考文献')) or s.startswith(('关键词','关键字','Keywords')) or bool(re.match(r'^\s*(?:\[\d+\]|[^。！？]{1,32}[=＝])',s))
        rows.append(dict(current=j,previous=i,alignment=confidence,status=label,keep=keep,**hit))
    for j,(i,c) in mapping.items():
        if i in before and j not in after:
            cleared.append(dict(previous=i,current=j,alignment=c,amber=j in amber))
    rows.sort(key=lambda t:(t['keep'],-t['matched'],t['current']))
    def stats(d):
        return {k:d[k] for k in ['score','total','flagged','regions','docHash','reportSha256','time','unlocatedRuns']}
    delta=Decimal(str(b['score']))-Decimal(str(a['score']))
    warnings=[]
    if a['docHash']!=b['docHash'] and a['reportSha256']==b['reportSha256']:
        raise ValueError('不同稿件使用了相同报告，停止比较')
    if a['docHash']==b['docHash']:warnings.append('同一文件，不能归因于修改')
    if a['equationHash']!=b['equationHash']:warnings.append('公式指纹变化，需核验')
    if a['time'] and b['time'] and a['time']>=b['time']:warnings.append('时间顺序待核')
    if not a['regions'] or not b['regions']:warnings.append('分区数据未核实，仅看全文')
    if any(x['unlocatedRuns'].get('red') for x in [a,b]):warnings.append('有显著片段未定位，需查原报告')
    if delta<0 and b['flagged']>=a['flagged']:warnings.append('比例下降但显著字符数未降，检查分母')
    if any(c.endswith('候选') for _,c in mapping.values()):
        warnings.append('位置候选需人工核对段意后再判断标记是否延续。')
    return dict(deltaFlagged=b['flagged']-a['flagged'],deltaTotal=b['total']-a['total'],before=stats(a),after=stats(b),deltaPP=float(delta),targetBelow=limit,
                met=None if limit is None else b['score']<limit,review=rows,notRedNow=cleared,amberOnly=sorted(set(amber)-set(after)),
                previousUnpaired=sorted(set(before)-{i for i,_ in mapping.values()}),warnings=warnings)


def markdown(out):
    a,b=out['before'],out['after']
    lines=['# 千笔模拟知网两稿复核','',f"全文 {a['score']:.2f}% → {b['score']:.2f}%，变化 {out['deltaPP']:+.2f} 个百分点。" + ('' if out['targetBelow'] is None else f"目标低于 {out['targetBelow']:g}%，本次"+('已达到。' if out['met'] else '未达到。')),
           f"显著字符 / 总字符为 {a['flagged']} / {a['total']} → {b['flagged']} / {b['total']}。",'']
    lines.append(f"显著字符变化 {out['deltaFlagged']:+d}，总计分字符变化 {out['deltaTotal']:+d}。")
    lines += ['- '+x for x in out['warnings']]
    if a['regions'] and b['regions']:
        lines+=['','|全文分区|原稿区内比例|本稿区内比例|显著字符变化|','|---|---:|---:|---:|']
        for x,y in zip(a['regions'],b['regions']):
            lines.append(f"|{x['region']}|{x['rate']}%|{y['rate']}%|{x['flagged']} → {y['flagged']}|")
    lines+=['','## 本稿显著标记复核清单','','段号从文档第一段起算，页码对应本稿 PDF。片段仅用于定位，匹配长度不等于平台计分。先核对同位置段落是否在谈同一问题。','','|本稿段|原稿段|PDF 页|对照结果|对齐依据|定位片段|','|---:|---:|---|---|---|---|']
    for r in out['review']:
        status=('保留核查 · ' if r['keep'] else '')+('待核实 · ' if r['alignment'].endswith('候选') else '')+r['status']
        lines.append(f"|{r['current']}|{r['previous'] or '—'}|{','.join(map(str,r['pages']))}|{status}|{r['alignment']}|{r['anchor']}|")
    def ids(x):return '、'.join(map(str,sorted(x))) or '无'
    lines+=['','本轮未再定位红标的对应段（含待核实候选，按本稿段号）为 '+ids(x['current'] for x in out['notRedNow'])+'。',
            '原稿未能对齐的红标段为 '+ids(out['previousUnpaired'])+'。',
            '本稿仅定位到棕色疑似标记的段落为 '+ids(out['amberOnly'])+'。疑似标记不计入全文显著字符。',
            '短片段、重复语句、公式、表格及跨页内容可能未命中。对照结果仅供核对，不能证明作者身份或某项改动造成了分值变化。']
    return '\n'.join(lines)+'\n'


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('old_doc','old_dir','new_doc','new_dir'):
        p.add_argument(name,type=Path)
    p.add_argument('--below',type=float,default=None)
    p.add_argument('--json',action='store_true')
    v=p.parse_args()
    out=summary(load(v.old_doc,v.old_dir),load(v.new_doc,v.new_dir),v.below)
    print(json.dumps(out,ensure_ascii=False,indent=2) if v.json else markdown(out))


if __name__=='__main__':
    try:
        main()
    except (OSError,KeyError,ValueError) as e:
        sys.exit(str(e))
