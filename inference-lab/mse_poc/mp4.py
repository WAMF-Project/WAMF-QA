"""Strict parser for this experiment's single-track FFmpeg AVC/fMP4 output.

Not a general MP4 demuxer. Unsupported layouts fail closed. Media bytes are never
rewritten: decode times and signed composition offsets remain FFmpeg's output.
"""
from dataclasses import dataclass

MAX_BOX = 4 * 1024 * 1024
MAX_INIT = 1024 * 1024


class InvalidMP4(ValueError):
    pass


def uint(data, offset, size=4, signed=False):
    if offset < 0 or offset + size > len(data):
        raise InvalidMP4('Truncated MP4 field')
    return int.from_bytes(data[offset:offset+size], 'big', signed=signed)


def boxes(data):
    offset = 0
    while offset < len(data):
        size = uint(data, offset)
        header = 8
        if size == 1:
            size = uint(data, offset+8, 8)
            header = 16
        if size < header or size > MAX_BOX or offset+size > len(data):
            raise InvalidMP4('Invalid MP4 box size')
        yield data[offset+4:offset+8], data[offset+header:offset+size]
        offset += size


def one(data, kind):
    found = [payload for name, payload in boxes(data) if name == kind]
    if len(found) != 1:
        raise InvalidMP4('Missing or duplicate required box')
    return found[0]


class BoxReader:
    def __init__(self):
        self.pending = bytearray()

    def feed(self, chunk):
        if len(chunk) > 65536:
            raise InvalidMP4('Oversized input read')
        self.pending.extend(chunk)
        result = []
        while len(self.pending) >= 8:
            size = uint(self.pending, 0)
            header = 8
            if size == 1:
                if len(self.pending) < 16:
                    break
                size = uint(self.pending, 8, 8)
                header = 16
            if size < header or size > MAX_BOX:
                raise InvalidMP4('Invalid top-level box size')
            if len(self.pending) < size:
                break
            result.append(bytes(self.pending[:size]))
            del self.pending[:size]
        return result

    def finish(self):
        if self.pending:
            raise InvalidMP4('Partial box at EOF')


@dataclass(frozen=True)
class Config:
    codec: str
    width: int
    height: int
    timescale: int
    track: int
    nal_length: int
    defaults: tuple


def initialization(data):
    if len(data) > MAX_INIT:
        raise InvalidMP4('Initialization exceeds limit')
    one(data, b'ftyp')
    moov = one(data, b'moov')
    trak = one(moov, b'trak')
    tkhd = one(trak, b'tkhd')
    if not tkhd or tkhd[0] not in (0, 1):
        raise InvalidMP4('Unsupported track header')
    track = uint(tkhd, 20 if tkhd[0] else 12)
    mdia = one(trak, b'mdia')
    if one(mdia, b'hdlr')[8:12] != b'vide':
        raise InvalidMP4('Expected video track')
    mdhd = one(mdia, b'mdhd')
    if not mdhd or mdhd[0] not in (0, 1):
        raise InvalidMP4('Unsupported media header')
    timescale = uint(mdhd, 20 if mdhd[0] else 12)
    stsd = one(one(one(mdia, b'minf'), b'stbl'), b'stsd')
    if uint(stsd, 4) != 1:
        raise InvalidMP4('Expected one sample description')
    avc1 = one(stsd[8:], b'avc1')
    width, height = uint(avc1, 24, 2), uint(avc1, 26, 2)
    avcc = one(avc1[78:], b'avcC')
    if len(avcc) < 7 or avcc[0] != 1:
        raise InvalidMP4('Invalid AVC configuration')
    nal_length = (avcc[4] & 3)+1
    if nal_length not in (1, 2, 4):
        raise InvalidMP4('Unsupported AVC NAL length')
    pos = 6
    # Verify that codec initialization actually includes both SPS and PPS.
    for count, expected in ((avcc[5] & 31, 7), (None, 8)):
        if count is None:
            count = uint(avcc, pos, 1)
            pos += 1
        if not count:
            raise InvalidMP4('Missing AVC parameter sets')
        for _ in range(count):
            length = uint(avcc, pos, 2)
            pos += 2
            if not length or pos+length > len(avcc) or avcc[pos] & 31 != expected:
                raise InvalidMP4('Invalid AVC parameter set')
            pos += length
    trex = one(one(moov, b'mvex'), b'trex')
    if uint(trex, 4) != track or uint(trex, 8) != 1:
        raise InvalidMP4('Unexpected track defaults')
    if not timescale or not width or not height or width*height > 8_294_400:
        raise InvalidMP4('Invalid video dimensions/timescale')
    return Config('avc1.'+avcc[1:4].hex().upper(), width, height, timescale,
                  track, nal_length, tuple(uint(trex, n) for n in (12, 16, 20)))


@dataclass(frozen=True)
class Fragment:
    data: bytes
    start: int
    end: int
    pts_start: int
    pts_end: int
    random_access: bool


def fragment(moof, mdat, cfg):
    if len(moof)+len(mdat) > MAX_BOX:
        raise InvalidMP4('Fragment exceeds byte limit')
    mf = one(moof, b'moof')
    traf = one(mf, b'traf')
    tfhd = one(traf, b'tfhd')
    flags = uint(tfhd, 1, 3)
    # Require movie-fragment-relative addressing; no external/base-file offsets.
    if tfhd[0] != 0 or not flags & 0x020000 or flags & ~0x020038:
        raise InvalidMP4('Unsupported fragment addressing')
    if uint(tfhd, 4) != cfg.track:
        raise InvalidMP4('Track changed')
    pos = 8
    defaults = list(cfg.defaults)
    for i, flag in enumerate((8, 16, 32)):
        if flags & flag:
            defaults[i] = uint(tfhd, pos)
            pos += 4
    if pos != len(tfhd):
        raise InvalidMP4('Invalid track fragment header')
    tfdt = one(traf, b'tfdt')
    if not tfdt or tfdt[0] not in (0, 1):
        raise InvalidMP4('Unsupported decode time')
    start = uint(tfdt, 4, 8 if tfdt[0] else 4)
    trun = one(traf, b'trun')
    flags = uint(trun, 1, 3)
    if trun[0] not in (0, 1) or flags & ~0x000f05 or not flags & 1:
        raise InvalidMP4('Unsupported sample run')
    count = uint(trun, 4)
    if not 1 <= count <= 900 or flags & 4 and flags & 0x400:
        raise InvalidMP4('Invalid sample count/flags')
    offset = uint(trun, 8, signed=True)
    pos = 12
    first_flags = None
    if flags & 4:
        first_flags = uint(trun, pos)
        pos += 4
    payload = one(mdat, b'mdat')
    if offset != len(moof) + len(mdat)-len(payload):
        raise InvalidMP4('Unexpected sample data offset')
    decode = start
    pts = []
    total = 0
    for index in range(count):
        duration, size, sample_flags = defaults
        values = [duration, size, sample_flags, 0]
        for i, flag in enumerate((0x100, 0x200, 0x400, 0x800)):
            if flags & flag:
                values[i] = uint(trun, pos, signed=i == 3 and trun[0] == 1)
                pos += 4
        duration, size, sample_flags, composition = values
        if index == 0 and first_flags is not None:
            sample_flags = first_flags
        if duration <= 0 or size <= 0 or total+size > len(payload):
            raise InvalidMP4('Invalid sample size/duration')
        if index == 0:
            # A sync flag alone is insufficient: require an IDR NAL as well.
            sample = payload[:size]
            n = 0
            idr = False
            while n < len(sample):
                length = uint(sample, n, cfg.nal_length)
                n += cfg.nal_length
                if not length or n+length > len(sample):
                    raise InvalidMP4('Invalid AVC sample')
                idr |= sample[n] & 31 == 5
                n += length
            random_access = not sample_flags & 0x10000 and idr
        pts.append((decode+composition, decode+composition+duration))
        decode += duration
        total += size
    if pos != len(trun) or total != len(payload):
        raise InvalidMP4('Sample run length mismatch')
    if decode-start > cfg.timescale * 2:
        raise InvalidMP4('Fragment exceeds two seconds')
    earliest = min(p[0] for p in pts)
    # This small player only uses recovery points without leading pictures.
    random_access = random_access and pts[0][0] == earliest
    return Fragment(moof+mdat, start, decode, earliest,
                    max(p[1] for p in pts), random_access)


class StreamParser:
    def __init__(self):
        self.reader = BoxReader()
        self.init = b''
        self.config = None
        self.moof = None
        self.expected_decode = None

    def feed(self, chunk):
        result = []
        for box in self.reader.feed(chunk):
            kind = box[4:8]
            if self.config is None:
                expected = b'ftyp' if not self.init else b'moov'
                if kind != expected or len(self.init)+len(box) > MAX_INIT:
                    raise InvalidMP4('Unexpected initialization layout')
                self.init += box
                if kind == b'moov':
                    self.config = initialization(self.init)
            elif kind == b'moof' and self.moof is None:
                self.moof = box
            elif kind == b'mdat' and self.moof is not None:
                item = fragment(self.moof, box, self.config)
                if self.expected_decode is not None and item.start != self.expected_decode:
                    raise InvalidMP4('Decode timestamp discontinuity; restart required')
                self.expected_decode = item.end
                result.append(item)
                self.moof = None
            else:
                raise InvalidMP4('Unexpected media box layout')
        return result

    def finish(self):
        self.reader.finish()
        if self.moof is not None or self.config is None:
            raise InvalidMP4('Incomplete media stream')
