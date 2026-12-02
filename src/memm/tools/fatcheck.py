"""fatcheck: is the FAT32 file system in an SD card image whole?

    python3 -I fatcheck.py IMAGE [--get /PATH OUTFILE] [--tree]

Reads the image as it is (the first FAT32 partition of its partition
table) and checks what FTPD's writing could break: that the copies of the
FAT are the same, that every file's and directory's chain of clusters is as
long as its length says and ends properly, that no cluster belongs to two
of them, that no cluster is taken without belonging to one, that long name
entries carry the checksum of their short name, and that the card's count
of free clusters, if it has one, is right. Ends with 1 if something is
wrong. --get writes a file of the card out, found by this reader, not by
the MEGA65's. ftptest.py uses both.
"""
import struct
import sys


class Fat:
    def __init__(self, path):
        self.f = open(path, "rb")
        mbr = self.sec(0)
        parts = [struct.unpack("<I", mbr[454 + 16 * i:458 + 16 * i])[0] for i in range(4) if mbr[450 + 16 * i] in (0x0B, 0x0C)]
        if not parts:
            sys.exit("no FAT32 partition")
        self.part = parts[0]
        b = self.sec(self.part)
        self.spc, self.reserved, self.nfats = b[13], struct.unpack("<H", b[14:16])[0], b[16]
        self.total, self.fatsz, self.root = struct.unpack("<I", b[32:36])[0], struct.unpack("<I", b[36:40])[0], struct.unpack("<I", b[44:48])[0]
        self.info = self.part + struct.unpack("<H", b[48:50])[0]
        self.fat0 = self.part + self.reserved
        self.data = self.fat0 + self.nfats * self.fatsz
        self.maxcl = (self.part + self.total - self.data) // self.spc + 1
        self.f.seek(self.fat0 * 512)
        raw = self.f.read(self.fatsz * 512)
        self.fat = [x & 0x0FFFFFFF for x in struct.unpack("<%dI" % (len(raw) // 4), raw)]
        self.raw = raw
        self.errors = []
        self.owner = {}

    def sec(self, n, count=1):
        self.f.seek(n * 512)
        return self.f.read(512 * count)

    def err(self, text):
        self.errors.append(text)

    def chain(self, first, who):
        out, c = [], first
        while 2 <= c <= self.maxcl:
            if c in self.owner:
                self.err(f"cluster {c} belongs to {self.owner[c]} and to {who}")
                break
            self.owner[c] = who
            out.append(c)
            c = self.fat[c]
            if len(out) > self.maxcl:
                self.err(f"{who}: its chain never ends")
                break
        else:
            if out and c < 0x0FFFFFF8:
                self.err(f"{who}: its chain ends in {c:#x}")
        return out

    def cluster(self, c):
        return self.sec(self.data + (c - 2) * self.spc, self.spc)

    def entries(self, first, who):
        """the entries of a directory: (name, short name, attributes, first cluster, length)"""
        raw = b"".join(self.cluster(c) for c in self.chain(first, who))
        out, lfn, end = [], None, False
        for i in range(0, len(raw), 32):
            e = raw[i:i + 32]
            if e[0] == 0:
                end = True
                continue
            if end:
                if any(e):
                    pass        # (what is after the end mark is nobody's business)
                continue
            if e[0] == 0xE5:
                lfn = None
                continue
            if e[11] & 0x3F == 0x0F:
                seq = e[0] & 0x1F
                part = (e[1:11] + e[14:26] + e[28:32]).decode("utf-16-le", "replace")
                if e[0] & 0x40:
                    lfn = [seq, e[13], part]
                elif lfn and seq == lfn[0] - 1 and e[13] == lfn[1]:
                    lfn = [seq, e[13], part + lfn[2]]
                else:
                    self.err(f"{who}: a long name entry out of order at {i}")
                    lfn = None
                continue
            short = e[0:8].decode("latin-1").rstrip() + ("." + e[8:11].decode("latin-1").rstrip() if e[8:11].strip() else "")
            name = short
            if lfn:
                s = 0
                for ch in e[0:11]:
                    s = ((s >> 1) | ((s & 1) << 7)) + ch & 0xFF
                if lfn[0] != 1 or s != lfn[1]:
                    self.err(f"{who}/{short}: its long name entries do not belong to it")
                else:
                    name = lfn[2].split("\0")[0]
            lfn = None
            if e[11] & 0x08:
                continue
            out.append((name, short, e[11], struct.unpack("<H", e[20:22])[0] << 16 | struct.unpack("<H", e[26:28])[0],
                        struct.unpack("<I", e[28:32])[0]))
        shorts = [x[1] for x in out]
        for s in set(shorts):
            if shorts.count(s) > 1:
                self.err(f"{who}: the short name {s} twice")
        longs = [x[0].upper() for x in out]
        for s in set(longs):
            if longs.count(s) > 1:
                self.err(f"{who}: the name {s} twice")
        return out

    def walk(self, first=None, who=""):
        """every file: path -> (first cluster, length); the checks on the way"""
        files = {}
        for name, short, attr, cl, size in self.entries(first or self.root, who or "/"):
            if name in (".", ".."):
                continue
            path = who + "/" + name
            if attr & 0x10:
                files.update(self.walk(cl, path))
            else:
                files[path] = (cl, size)
                n = len(self.chain(cl, path)) if cl else 0
                want = (size + self.spc * 512 - 1) // (self.spc * 512)
                if n != want:
                    self.err(f"{path}: {size} bytes are {want} clusters, its chain has {n}")
        return files

    def check(self):
        files = self.walk()
        for k in range(1, self.nfats):
            self.f.seek((self.fat0 + k * self.fatsz) * 512)
            if self.f.read(self.fatsz * 512) != self.raw:
                self.err(f"FAT {k + 1} is not the same as FAT 1")
        lost = [c for c in range(2, self.maxcl + 1) if self.fat[c] and c not in self.owner]
        if lost:
            self.err(f"{len(lost)} clusters are taken and belong to nothing (the first: {lost[0]})")
        i = self.sec(self.info)
        free = sum(1 for c in range(2, self.maxcl + 1) if self.fat[c] == 0)
        if i[:4] == b"RRaA" and i[484:488] == b"rrAa":
            said = struct.unpack("<I", i[488:492])[0]
            if said != 0xFFFFFFFF and said != free:
                self.err(f"the card says {said} clusters are free, {free} are")
        return files, free

    def bytes_of(self, cl, size):
        """a file's bytes, by its first cluster and length"""
        out, c = [], cl
        while 2 <= c <= self.maxcl and len(out) * self.spc * 512 < size:
            out.append(self.cluster(c))
            c = self.fat[c]
        return b"".join(out)[:size]

    def get(self, path):
        files = self.walk()
        key = [k for k in files if k.upper() == path.upper()]
        if not key:
            sys.exit(f"no {path} on the card")
        return self.bytes_of(*files[key[0]])


def pieces(fat, cl):
    """how many unbroken runs of clusters a chain is"""
    n, c = 0, cl
    while 2 <= c < 0x0FFFFFF8:
        n += 1
        while fat.fat[c] == c + 1:
            c += 1
        c = fat.fat[c]
    return n


if __name__ == "__main__":
    fat = Fat(sys.argv[1])
    if "--get" in sys.argv:
        i = sys.argv.index("--get")
        open(sys.argv[i + 2], "wb").write(fat.get(sys.argv[i + 1]))
        sys.exit(0)
    files, free = fat.check()
    if "--tree" in sys.argv:
        for path, (cl, size) in sorted(files.items()):
            print(f"{size:10d}  {pieces(fat, cl):3d}  {path}")
    for e in fat.errors:
        print("WRONG:", e)
    print(f"{len(files)} files, {free} clusters free, {len(fat.errors)} things wrong")
    sys.exit(1 if fat.errors else 0)
