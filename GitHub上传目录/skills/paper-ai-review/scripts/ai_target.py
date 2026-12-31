"""Offline maximum of verified whole-document AI percentages for one submission copy."""
import argparse
import hashlib
import json
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path

MODES = {'模拟知网': 'speedai-zhiwang', '模拟维普': 'speedai-weipu',
         '模拟Turnitin': 'speedai-turnitin'}
SOURCES = ('qianbi', 'paperpass', *MODES.values())


def percentage(value):
    try:
        n = Decimal(str(value))
    except InvalidOperation:
        raise ValueError('缺少有效的百分数') from None
    if not n.is_finite() or not 0 <= n <= 100:
        raise ValueError('百分数超出范围')
    return n


def threshold(value, strict):
    n = percentage(value)
    if n < 5 or (strict and n == 5):
        raise ValueError('最严格的目标为 ≤5%，请重新选择目标')
    return n


def result(row):
    if not isinstance(row, dict):
        raise ValueError('请提供单份报告记录')
    platform, stage = row.get('platform'), row.get('stage')
    if platform == '千笔模拟知网' and stage in ('score_only', 'report_saved'):
        return 'qianbi', percentage(row.get('score'))
    if platform == 'PaperPass 免费版' and stage == 'result':
        return 'paperpass', percentage(row.get('aigc'))
    if (row.get('site') == 'SpeedAI' and row.get('source') == 'imported_report'
            and row.get('free') is True and row.get('mode') in MODES):
        return MODES[row['mode']], percentage(row.get('percent'))
    raise ValueError('无法核实平台、模式或检测完成状态')


def evaluate(sha256, expected, reports, limit, strict=False):
    cap = threshold(limit, strict)
    if not expected or not set(expected) <= set(SOURCES) or len(set(expected)) != len(expected):
        raise ValueError('必须给出本次完整、无重复的检测范围')
    if not re.fullmatch('[0-9a-f]{64}', sha256):
        raise ValueError('文稿哈希无效')
    scores = {}
    for row in reports:
        key, score = result(row)
        if str(row.get('sha256')).lower() != sha256:
            raise ValueError('报告与本次送检副本不匹配')
        if key not in expected:
            raise ValueError('报告超出给定范围，请核对本轮检测清单')
        # Keep every valid repeat in the decision, including the highest one.
        scores[key] = max(scores.get(key, score), score)
    missing = [k for k in expected if k not in scores]
    high = max(scores.values(), default=None)
    failed = high is not None and (high >= cap if strict else high > cap)
    return {'target': ('<' if strict else '≤') + format(cap, 'f') + '%',
            'highestPercent': None if high is None else format(high, 'f'),
            'sources': [k for k in expected if scores.get(k) == high and k in scores],
            'missing': missing,
            'status': '未达标' if failed else '待核验' if missing else '达标'}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('docx', type=Path)
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument('--at-most')
    group.add_argument('--below')
    p.add_argument('--expected', choices=SOURCES, nargs='+', required=True)
    p.add_argument('--reports', type=Path, nargs='*', default=[])
    args = p.parse_args()
    try:
        sha = hashlib.sha256(args.docx.read_bytes()).hexdigest()
        rows = [json.loads(f.read_text(encoding='utf-8-sig'), parse_float=Decimal)
                for f in args.reports]
        strict = args.below is not None
        out = evaluate(sha, args.expected, rows, args.below if strict else args.at_most, strict)
        print(json.dumps(out, ensure_ascii=False))
    except (OSError, ValueError) as exc:
        p.error(str(exc))


if __name__ == '__main__':
    main()
