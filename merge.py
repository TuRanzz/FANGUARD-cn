# -*- coding: utf-8 -*-
"""Merge translated batches and sanity-check them before building."""
import json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
PLACEHOLDER = re.compile(r'\{[^}]*\}')


def merge_ui():
    src = json.load(open(os.path.join(HERE, 'ui_source.json'), encoding='utf-8'))
    d = os.path.join(HERE, 'jobs', 'ui')
    merged, dup, bad = {}, 0, []
    for f in sorted(os.listdir(d)):
        if not f.startswith('zh_ui_'):
            continue
        part = json.load(open(os.path.join(d, f), encoding='utf-8'))
        for k, v in part.items():
            if k in merged and merged[k] != v:
                dup += 1
            merged[k] = v
    missing = [ko for ko, _, _ in src if ko not in merged]
    bad_ph = []
    fixed = 0
    for ko, en, ja in src:
        zh = merged.get(ko)
        if zh is None:
            continue
        a = PLACEHOLDER.findall(ko)
        b = PLACEHOLDER.findall(zh)
        if len(a) != len(b):
            bad_ph.append((ko, zh, a, b))
        if b == [f'{{{i}}}' for i in range(len(b))]:
            continue
        # Some batches kept the {}/ {n} markers; fill() only understands {0}, {1} … so number them in order.
        it = iter(range(len(b)))
        merged[ko] = PLACEHOLDER.sub(lambda m: '{%d}' % next(it), zh)
        fixed += 1
        if re.search(r'[\uac00-\ud7af\u3040-\u30fa\u30fc-\u30ff]', merged[ko]):
            bad.append((ko, merged[ko]))
    print(f'  renumbered placeholders in {fixed} entries')
    print(f'UI merged {len(merged)} | source {len(src)} | missing {len(missing)} | conflicting dup {dup}')
    print(f'  placeholder mismatch {len(bad_ph)} | kana/hangul left {len(bad)}')
    for x in bad_ph[:8]:
        print('   PH', x[0], '->', x[1], x[2], x[3])
    for x in bad[:8]:
        print('   KANA', x[0], '->', x[1])
    json.dump(merged, open(os.path.join(HERE, 'zh_ui.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=0)
    return merged, missing


def merge_names():
    d = os.path.join(HERE, 'jobs', 'names')
    merged, nfiles = {}, 0
    for f in sorted(os.listdir(d)):
        if not f.startswith('zh_names_'):
            continue
        nfiles += 1
        part = json.load(open(os.path.join(d, f), encoding='utf-8'))
        merged.update(part)
    src = json.load(open(os.path.join(HERE, 'names_source.json'), encoding='utf-8'))
    missing = [c['id'] for c in src if c['id'] not in merged]
    badname = [(i, v) for i, v in merged.items() if re.search(r'[\uac00-\ud7af\u3040-\u30fa\u30fc-\u30ff]', v)]
    print(f'names from {nfiles} files: {len(merged)} | cards {len(src)} | missing {len(missing)}'
          f' | kana/hangul left {len(badname)}')
    for x in badname[:8]:
        print('   KANA', x)
    json.dump(merged, open(os.path.join(HERE, 'zh_names.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=0)
    return merged, missing


def merge_texts(strict=False):
    """Card effect text: batches are keyed by the deduplicated text index."""
    plan = json.load(open(os.path.join(HERE, 'jobs', 'text_plan.json'), encoding='utf-8'))
    d = os.path.join(HERE, 'jobs', 'text')
    by_k, nfiles = {}, 0
    for f in sorted(os.listdir(d)):
        if not f.startswith('zh_text_'):
            continue
        nfiles += 1
        for k, v in json.load(open(os.path.join(d, f), encoding='utf-8')).items():
            by_k[str(k)] = v
    keys = plan['keys']
    missing = [x['k'] for x in keys if str(x['k']) not in by_k]
    bad = [v for v in by_k.values() if re.search(r'[\uac00-\ud7af\u3040-\u30fa\u30fc-\u30ff]', v)]
    print(f'card text from {nfiles}/{len(plan["batches"])} files: {len(by_k)}/{len(keys)} texts'
          f' | missing {len(missing)} | kana/hangul left {len(bad)}')
    if missing:
        print('   first missing k:', missing[:10])
    if strict and missing:
        raise SystemExit('card text incomplete')
    out = {}
    for cid, k in plan['card_key'].items():
        zh = by_k.get(str(k))
        if zh:
            out[cid] = zh
    json.dump(out, open(os.path.join(HERE, 'zh_text.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=0)
    print(f'  zh_text.json: {len(out)} cards')
    return out


def merge_labels():
    """clans / kinds / card types (from jobs/labels/misc.json) + races (two batches)."""
    out = {}
    misc = json.load(open(os.path.join(HERE, 'jobs', 'labels', 'misc.json'), encoding='utf-8'))
    zh = json.load(open(os.path.join(HERE, 'zh_labels_misc.json'), encoding='utf-8'))
    for key in ('clans', 'kinds', 'types'):
        src, dst = misc[key], zh[key]
        if len(src) != len(dst):
            raise SystemExit(f'{key}: {len(src)} entries but {len(dst)} translations')
        out[key] = dict(zip(src, dst))
    races = {}
    bad = []
    for f in ('zh_labels_races_1.json', 'zh_labels_races_2.json'):
        part = json.load(open(os.path.join(HERE, f), encoding='utf-8'))
        for k, v in part.items():
            if re.search(r'[\u3040-\u30fa\u30fc-\u30ff\uac00-\ud7af]', v):
                bad.append((k, v))
            races[k] = v
    print(f'labels: clans {len(out["clans"])} | kinds {len(out["kinds"])} | types {len(out["types"])} | races {len(races)}'
          f' | kana/hangul left {len(bad)}')
    if bad:
        print('   ', bad[:5])
    out['races'] = races
    json.dump(out, open(os.path.join(HERE, 'zh_labels.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=0)
    return out


if __name__ == '__main__':
    what = sys.argv[1] if len(sys.argv) > 1 else 'all'
    if what in ('all', 'labels'):
        merge_labels()
    if what in ('all', 'ui'):
        merge_ui()
    if what in ('all', 'names'):
        merge_names()
    if what in ('all', 'text'):
        merge_texts(strict='strict' in sys.argv)
