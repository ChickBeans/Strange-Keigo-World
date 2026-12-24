#!/usr/bin/env python3
"""収録した音声（wav）を、アプリが読む形（voice/<パック>.mp3 と voice/index.json）にまとめる。

使い方: python3 tools/build-voices.py lines.json 出力先(voice)
lines.json: [{"wav": "…/x.wav", "text": "画面のセリフ", "packs": ["visit.npc", …]}, …]

音声は Irodori-TTS v5（MIT ライセンス、https://github.com/Aratako/Irodori-TTS）で作った合成音声。
"""
import array, json, os, re, subprocess, sys, hashlib
from concurrent.futures import ThreadPoolExecutor

M = 0xFFFFFFFF
imul = lambda a, b: (a * b) & M


def line_key(text):
    """office-visit.html の lineKey() と同じ計算（cyrb53）"""
    x = re.sub(r'\s', '', re.sub(r'[（(].*?[）)]', '', text))
    a, b = 0xDEADBEEF, 0x41C6CE57
    for ch in x:
        c = ord(ch)
        a, b = imul(a ^ c, 2654435761), imul(b ^ c, 1597334677)
    a = imul(a ^ (a >> 16), 2246822507) ^ imul(b ^ (b >> 13), 3266489909)
    b = imul(b ^ (b >> 16), 2246822507) ^ imul(a ^ (a >> 13), 3266489909)
    n = 4294967296 * (2097151 & b) + a
    s = ''
    while n:
        n, r = divmod(n, 36)
        s = '0123456789abcdefghijklmnopqrstuvwxyz'[r] + s
    return s or '0'


# 前後の無音を短くする
TRIM = ('aresample=24000,silenceremove=start_periods=1:start_silence=0.06:start_threshold=-48dB,areverse,'
        'silenceremove=start_periods=1:start_silence=0.12:start_threshold=-50dB,areverse')


def ff(args, data=None):
    return subprocess.run(['ffmpeg', '-v', 'error', *args, '-'], check=True, capture_output=True, input=data).stdout


def encode(wav):
    pcm = ff(['-i', wav, '-af', TRIM, '-ac', '1', '-f', 's16le'])
    a = array.array('h', pcm)
    # 声が出ている所だけの平均で音量をそろえる（短いセリフでも安定する）
    n = 480
    pw = [sum(x * x for x in a[i:i + n:4]) / (n / 4) for i in range(0, len(a) - n, n)] or [1]
    top = max(pw)
    loud = [p for p in pw if p > top * 0.01]
    gain = min(4500 / max(1, (sum(loud) / len(loud)) ** 0.5), 8)
    return ff(['-f', 's16le', '-ar', '24000', '-ac', '1', '-i', '-', '-af', f'volume={gain:.3f},alimiter=limit=0.9:level=0',
               '-c:a', 'libmp3lame', '-b:a', '40k', '-write_xing', '0', '-id3v2_version', '0', '-f', 'mp3'], pcm)


def main():
    lines, out = json.load(open(sys.argv[1], encoding='utf8')), sys.argv[2]
    os.makedirs(out, exist_ok=True)
    wavs = sorted({l['wav'] for l in lines})
    with ThreadPoolExecutor(4) as ex:
        mp3 = dict(zip(wavs, ex.map(encode, wavs)))
    packs, index = {}, {}
    for l in lines:
        for p in l['packs']:
            ix, buf = index.setdefault(p, {}), packs.setdefault(p, bytearray())
            k = line_key(l['text'])
            if k in ix:
                continue
            ix[k] = [len(buf), len(mp3[l['wav']])]
            buf += mp3[l['wav']]
    h = hashlib.md5()
    for p, buf in sorted(packs.items()):
        h.update(buf)
        open(os.path.join(out, p + '.mp3'), 'wb').write(buf)
    index['v'] = h.hexdigest()[:8]
    json.dump(index, open(os.path.join(out, 'index.json'), 'w'), separators=(',', ':'))
    print(len(wavs), 'clips', len(packs), 'packs', sum(map(len, packs.values())) // 1024, 'KB')


if __name__ == '__main__':
    main()
