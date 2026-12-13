"""
swfparse.py —— SWF 标签解析器（工具链的渲染验证前置模块）
"""
import struct


class BitReader:
    def __init__(self, data, pos=0):
        self.d = data
        self.p = pos
        self.bit = 0

    def read_bits(self, n):
        v = 0
        for _ in range(n):
            byte = self.d[self.p]
            b = (byte >> (7 - self.bit)) & 1
            v = (v << 1) | b
            self.bit += 1
            if self.bit == 8:
                self.bit = 0
                self.p += 1
        return v

    def read_rect(self):
        n = self.read_bits(5)
        vals = []
        for _ in range(4):
            v = self.read_bits(n)
            if v >= (1 << (n - 1)):
                v -= (1 << n)
            vals.append(v)
        if self.bit:
            self.bit = 0
            self.p += 1
        return vals


TAGS = {
    0: "End", 1: "ShowFrame", 9: "SetBackgroundColor", 22: "DefineShape2",
    26: "PlaceObject2", 28: "RemoveObject2", 32: "DefineShape3",
    37: "DefineTextEdit", 39: "DefineSprite", 46: "DefineMorphShape",
    69: "FileAttributes", 76: "DoABC", 82: "DoABC2", 14: "DefineSound",
    56: "ExportAssets", 65: "DefineBitsJPEG3", 36: "DefineBitsLossless2",
    35: "DefineBitsJPEG2", 21: "DefineBitsJPEG", 20: "DefineBitsLossless",
    64: "EnableDebugger2", 86: "DefineSceneAndFrameLabelData",
    4: "PlaceObject", 2: "DefineShape", 24: "Protect",
    91: "DefineFont4", 45: "SoundStreamHead2", 15: "StartSound",
    59: "DoInitAction", 12: "DoAction", 34: "DefineButton2",
    7: "DefineButton", 10: "DefineFont", 11: "DefineText",
    13: "DefineFontInfo", 62: "DefineFont2", 73: "DefineFontAlignZones",
    74: "CSMTextSettings", 75: "DefineFont3", 88: "DefineFontName",
    83: "DefineShape4", 60: "DefineVideoStream",
}


def parse(path):
    data = open(path, "rb").read()
    sig = data[:3].decode()
    ver = data[3]
    flen = struct.unpack("<I", data[4:8])[0]
    if sig == "CWS":
        body = zlib.decompress(data[8:])
    else:
        body = data[8:]
    br = BitReader(body)
    xmin, xmax, ymin, ymax = br.read_rect()
    fps = struct.unpack("<H", body[br.p:br.p + 2])[0] / 256
    br.p += 2
    frames = struct.unpack("<H", body[br.p:br.p + 2])[0]
    br.p += 2
    print(f"{sig} v{ver} declared={flen} actual={len(data)} "
          f"stage=({xmin},{ymin})-({xmax},{ymax}) fps={fps} frames={frames}")
    pos = br.p
    tags = []
    while pos < len(body):
        h = struct.unpack("<H", body[pos:pos + 2])[0]
        code = h >> 6
        if h & 0x3F == 0x3F:
            ln = struct.unpack("<I", body[pos + 2:pos + 6])[0]
            hl = 6
        else:
            ln = h & 0x3F
            hl = 2
        name = TAGS.get(code, f"tag{code}")
        tags.append((name, ln, body[pos + hl:pos + hl + ln]))
        pos += hl + ln
        if code == 0:
            break
    from collections import Counter
    c = Counter(n for n, _, _ in tags)
    print("tags:", dict(c))
    for n, ln, d in tags:
        if "Shape" in n:
            print(f"  {n} len={ln}")
    return tags


import zlib

if __name__ == "__main__":
    import sys
    parse(sys.argv[1])
