"""Generates the "Report an issue" QR code (public/qr/report-issue.svg).

The URL never changes, so the code is drawn once here and shipped as a
static file rather than pulling a QR library into the app. This is a
minimal standalone encoder: byte mode, version 4 (33x33), error
correction level M (2 blocks of 32 data + 18 EC codewords) — enough for a
URL of up to 62 bytes. The mask is chosen by the standard penalty rules.

Standard library only. Run from the repo root:  python3 scripts/gen_qr.py
"""

import os

URL = "https://github.com/drjaeger/tile-health-app/issues"
OUT = os.path.join(os.path.dirname(__file__), "..", "public", "qr", "report-issue.svg")

VERSION = 4
SIZE = VERSION * 4 + 17  # 33
DATA_PER_BLOCK = 32
BLOCKS = 2
EC_PER_BLOCK = 18
ECL_FORMAT_BITS = 0  # M
ALIGN_CENTER = 26  # version 4's only alignment pattern outside the finders
QUIET = 4


# ---------- Reed-Solomon over GF(256), polynomial 0x11D ----------

def gf_mul(x, y):
    z = 0
    for i in range(7, -1, -1):
        z = (z << 1) ^ ((z >> 7) * 0x11D)
        z ^= ((y >> i) & 1) * x
    return z


def rs_divisor(degree):
    result = [0] * (degree - 1) + [1]
    root = 1
    for _ in range(degree):
        for j in range(degree):
            result[j] = gf_mul(result[j], root)
            if j + 1 < degree:
                result[j] ^= result[j + 1]
        root = gf_mul(root, 0x02)
    return result


def rs_remainder(data, divisor):
    result = [0] * len(divisor)
    for b in data:
        factor = b ^ result.pop(0)
        result.append(0)
        for i, coef in enumerate(divisor):
            result[i] ^= gf_mul(coef, factor)
    return result


# ---------- Codewords ----------

def codewords(text):
    data = text.encode("utf-8")
    capacity = DATA_PER_BLOCK * BLOCKS
    assert len(data) <= capacity - 2, "URL too long for version 4-M"
    bits = [0, 1, 0, 0]  # byte mode
    bits += [(len(data) >> i) & 1 for i in range(7, -1, -1)]
    for b in data:
        bits += [(b >> i) & 1 for i in range(7, -1, -1)]
    bits += [0] * min(4, capacity * 8 - len(bits))
    bits += [0] * (-len(bits) % 8)
    cw = [int("".join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8)]
    pad = 0xEC
    while len(cw) < capacity:
        cw.append(pad)
        pad ^= 0xEC ^ 0x11

    div = rs_divisor(EC_PER_BLOCK)
    blocks = [cw[i * DATA_PER_BLOCK:(i + 1) * DATA_PER_BLOCK] for i in range(BLOCKS)]
    ecs = [rs_remainder(b, div) for b in blocks]
    out = []
    for i in range(DATA_PER_BLOCK):
        out += [b[i] for b in blocks]
    for i in range(EC_PER_BLOCK):
        out += [e[i] for e in ecs]
    return out


# ---------- Matrix ----------

def new_matrix():
    modules = [[False] * SIZE for _ in range(SIZE)]
    is_func = [[False] * SIZE for _ in range(SIZE)]

    def setf(x, y, dark):
        modules[y][x] = dark
        is_func[y][x] = True

    for i in range(SIZE):  # timing patterns
        setf(6, i, i % 2 == 0)
        setf(i, 6, i % 2 == 0)

    for cx, cy in ((3, 3), (SIZE - 4, 3), (3, SIZE - 4)):  # finders + separators
        for dy in range(-4, 5):
            for dx in range(-4, 5):
                x, y = cx + dx, cy + dy
                if 0 <= x < SIZE and 0 <= y < SIZE:
                    d = max(abs(dx), abs(dy))
                    setf(x, y, d not in (2, 4))

    for dy in range(-2, 3):  # alignment pattern
        for dx in range(-2, 3):
            setf(ALIGN_CENTER + dx, ALIGN_CENTER + dy, max(abs(dx), abs(dy)) != 1)

    draw_format(modules, is_func, 0, setf)  # reserve format areas
    return modules, is_func, setf


def draw_format(modules, is_func, mask, setf):
    data = (ECL_FORMAT_BITS << 3) | mask
    rem = data
    for _ in range(10):
        rem = (rem << 1) ^ ((rem >> 9) * 0x537)
    bits = ((data << 10) | rem) ^ 0x5412

    def bit(i):
        return (bits >> i) & 1 == 1

    for i in range(6):
        setf(8, i, bit(i))
    setf(8, 7, bit(6))
    setf(8, 8, bit(7))
    setf(7, 8, bit(8))
    for i in range(9, 15):
        setf(14 - i, 8, bit(i))
    for i in range(8):
        setf(SIZE - 1 - i, 8, bit(i))
    for i in range(8, 15):
        setf(8, SIZE - 15 + i, bit(i))
    setf(8, SIZE - 8, True)  # dark module


def place_data(modules, is_func, cw):
    i = 0
    right = SIZE - 1
    while right >= 1:
        if right == 6:
            right = 5
        for vert in range(SIZE):
            for j in range(2):
                x = right - j
                upward = ((right + 1) & 2) == 0
                y = SIZE - 1 - vert if upward else vert
                if not is_func[y][x] and i < len(cw) * 8:
                    modules[y][x] = ((cw[i >> 3] >> (7 - (i & 7))) & 1) == 1
                    i += 1
        right -= 2


MASKS = [
    lambda x, y: (x + y) % 2 == 0,
    lambda x, y: y % 2 == 0,
    lambda x, y: x % 3 == 0,
    lambda x, y: (x + y) % 3 == 0,
    lambda x, y: (x // 3 + y // 2) % 2 == 0,
    lambda x, y: x * y % 2 + x * y % 3 == 0,
    lambda x, y: (x * y % 2 + x * y % 3) % 2 == 0,
    lambda x, y: ((x + y) % 2 + x * y % 3) % 2 == 0,
]


def penalty(m):
    score = 0
    lines = [row for row in m] + [[m[y][x] for y in range(SIZE)] for x in range(SIZE)]
    for line in lines:
        run = 1
        for k in range(1, SIZE + 1):
            if k < SIZE and line[k] == line[k - 1]:
                run += 1
            else:
                if run >= 5:
                    score += run - 2
                run = 1
        s = "".join("1" if v else "0" for v in line)
        for pat in ("10111010000", "00001011101"):
            score += 40 * sum(1 for k in range(len(s) - 10) if s[k:k + 11] == pat)
    for y in range(SIZE - 1):
        for x in range(SIZE - 1):
            if m[y][x] == m[y][x + 1] == m[y + 1][x] == m[y + 1][x + 1]:
                score += 3
    dark = sum(v for row in m for v in row)
    score += 10 * (abs(dark * 20 - SIZE * SIZE * 10) // (SIZE * SIZE))
    return score


def build(text):
    cw = codewords(text)
    best = None
    for mask, fn in enumerate(MASKS):
        modules, is_func, setf = new_matrix()
        place_data(modules, is_func, cw)
        for y in range(SIZE):
            for x in range(SIZE):
                if not is_func[y][x] and fn(x, y):
                    modules[y][x] = not modules[y][x]
        draw_format(modules, is_func, mask, setf)
        p = penalty(modules)
        if best is None or p < best[0]:
            best = (p, modules)
    return best[1]


def to_svg(m):
    dim = SIZE + 2 * QUIET
    path = "".join(
        f"M{x + QUIET},{y + QUIET}h1v1h-1z"
        for y in range(SIZE) for x in range(SIZE) if m[y][x]
    )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {dim} {dim}" '
        f'shape-rendering="crispEdges">'
        f'<rect width="{dim}" height="{dim}" fill="#fff"/>'
        f'<path d="{path}" fill="#000"/></svg>\n'
    )


if __name__ == "__main__":
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w") as f:
        f.write(to_svg(build(URL)))
    print("wrote", os.path.normpath(OUT))
