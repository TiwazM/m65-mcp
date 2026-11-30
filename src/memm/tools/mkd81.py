"""mkd81: a 1581 disk image (D81) from files on the PC, for the MEGA65's
internal drive (Xemu's -8, m65rs vf011, or copied to the SD card).

    python3 -I mkd81.py out.d81 "DISK NAME" file[=NAME[,S]] ...

A file goes on as a PRG under its own name in upper case; =NAME gives
another name, and ,S makes it a SEQ file (a text file's lines then end in
CR, as the MEGA65 reads them).
"""
import os
import sys

TRACKS, SECTORS, DIR_TRACK = 80, 40, 40


def offset(track, sector):
    return ((track - 1) * SECTORS + sector) * 256


def petscii_name(name, length=16):
    b = name.upper().encode("ascii")
    assert len(b) <= length, f"{name}: more than {length} characters"
    return b + b"\xa0" * (length - len(b))


def build(disk_name, files):
    img = bytearray(TRACKS * SECTORS * 256)
    used = set((DIR_TRACK, s) for s in range(4))            # header, two BAM sectors, first directory sector
    free = [(t, s) for t in list(range(1, DIR_TRACK)) + list(range(DIR_TRACK + 1, TRACKS + 1)) for s in range(SECTORS)]
    entries = []
    for data, name, ftype in files:
        chunks = [data[i:i + 254] for i in range(0, len(data), 254)] or [b""]
        assert len(chunks) <= len(free), "disk full"
        chain = [free.pop(0) for _ in chunks]
        used.update(chain)
        for n, ((t, s), chunk) in enumerate(zip(chain, chunks)):
            o = offset(t, s)
            if n + 1 < len(chain):
                img[o], img[o + 1] = chain[n + 1]
            else:
                img[o], img[o + 1] = 0, len(chunk) + 1         # the last one: 0, and the last byte's index
            img[o + 2:o + 2 + len(chunk)] = chunk
        entries.append((ftype, chain[0], name, len(chain)))
    # the directory, eight entries a sector, from 40/3
    dir_sectors = [(DIR_TRACK, 3 + i) for i in range(max(1, (len(entries) + 7) // 8))]
    assert dir_sectors[-1][1] < SECTORS, "too many files"
    used.update(dir_sectors)
    for i, (t, s) in enumerate(dir_sectors):
        o = offset(t, s)
        img[o], img[o + 1] = dir_sectors[i + 1] if i + 1 < len(dir_sectors) else (0, 0xFF)
        for j, (ftype, first, name, blocks) in enumerate(entries[i * 8:i * 8 + 8]):
            e = o + j * 32
            img[e + 2] = ftype
            img[e + 3], img[e + 4] = first
            img[e + 5:e + 21] = petscii_name(name)
            img[e + 30], img[e + 31] = blocks & 255, blocks >> 8
    # the header
    o = offset(DIR_TRACK, 0)
    img[o:o + 4] = bytes((DIR_TRACK, 3, 0x44, 0))
    img[o + 4:o + 20] = petscii_name(disk_name)
    img[o + 20:o + 29] = b"\xa0\xa0" + b"MM" + b"\xa0" + b"3D" + b"\xa0\xa0"
    # the block availability map: tracks 1-40 in 40/1, 41-80 in 40/2
    for half, (sector, link) in enumerate(((1, (DIR_TRACK, 2)), (2, (0, 0xFF)))):
        o = offset(DIR_TRACK, sector)
        img[o:o + 7] = bytes((link[0], link[1], 0x44, 0xBB)) + b"MM" + b"\xc0"
        for i in range(40):
            track = half * 40 + i + 1
            bits = [0 if (track, s) in used else 1 for s in range(SECTORS)]
            e = o + 16 + i * 6
            img[e] = sum(bits)
            for byte in range(5):
                img[e + 1 + byte] = sum(bits[byte * 8 + b] << b for b in range(8))
    return bytes(img)


def main():
    if len(sys.argv) < 4:
        sys.exit(__doc__)
    out, disk_name, files = sys.argv[1], sys.argv[2], []
    for spec in sys.argv[3:]:
        path, _, rest = spec.partition("=")
        name, _, kind = rest.partition(",")
        data = open(path, "rb").read()
        if kind.upper() == "S":
            data = data.replace(b"\r\n", b"\r").replace(b"\n", b"\r").upper()
        files.append((data, name or os.path.basename(path), 0x81 if kind.upper() == "S" else 0x82))
    open(out, "wb").write(build(disk_name, files))
    print(f"{out}: {len(files)} files")


if __name__ == "__main__":
    main()
