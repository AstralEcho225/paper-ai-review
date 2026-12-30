"""Offline longitudinal report, no file writes or uploads."""
import argparse
import sys
from decimal import Decimal
from pathlib import Path
from compare_runs import load, summary


def timeline(runs, limit=None):
    if len(runs)<2:
        raise ValueError('至少需要两份已核验的稿件')
    if limit is not None and not 0 < limit <= 100:
        raise ValueError('目标应大于 0 且不超过 100')
    for field in ('docHash','reportSha256'):
        if len({r[field] for r in runs})!=len(runs):
            raise ValueError('文稿或报告重复，请检查配对')
    times = [r['time'] for r in runs if r['time']]
    if times!=sorted(times):
        raise ValueError('报告顺序颠倒，请按时间排列')
    rows=['# 千笔模拟知网历次核验','','|稿次|全文|较前稿（百分点）|较原稿（百分点）|显著字符|总字符|显著字符变化|',
          '|---|---:|---:|---:|---:|---:|---:|']
    notes=[]
    for i,r in enumerate(runs):
        score=Decimal(str(r['score']))
        diff=score-Decimal(str(runs[0]['score']))
        delta=flag='—'
        if i:
            pair=summary(runs[i-1],r,limit if limit is not None else 100)
            delta=f"{pair['deltaPP']:+.2f}"
            flag=f"{pair['deltaFlagged']:+d}"
            for warning in pair['warnings']:
                notes.append(f'- 第{i+1}份与第{i}份对照，{warning}')
        rows.append(f"|{i+1}|{score:.2f}%|{delta}|{diff:+.2f}|{r['flagged']}|{r['total']}|{flag}|")
    if limit is not None:
        state='达到' if runs[-1]['score']<limit else '未达到'
        rows.extend(['',f'当前稿{state}低于 {limit:g}% 的目标。'])
    rows.extend(['','各稿按输入顺序排列。比例变化不能单独证明改动的效果，疑似片段不并入显著字符。'])
    if notes:
        rows.extend(['','## 复核事项','',*notes])
    return '\n'.join(rows)+'\n'


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pair',type=Path,nargs=2,action='append',required=True,metavar=('DOCX','REPORT_DIR'))
    parser.add_argument('--below',type=float)
    args=parser.parse_args()
    try:
        print(timeline([load(d,f) for d,f in args.pair],args.below),end='')
    except (ValueError,KeyError,OSError) as exc:
        sys.exit(str(exc))


if __name__=='__main__':
    main()
