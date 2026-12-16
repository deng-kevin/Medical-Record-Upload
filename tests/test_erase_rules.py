"""_erase_table_rules (whitens table lines before the patient box is read one
column at a time) must give exactly the same picture as the original
pixel-by-pixel version, only faster. Made-up pages only."""
import os, sys, time, random, importlib.util
from PIL import Image, ImageDraw
SCRIPT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "app", "medical_records_uploader.py")
sys.stdout.reconfigure(encoding="utf-8")
spec = importlib.util.spec_from_file_location("u", SCRIPT)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
sys.excepthook = sys.__excepthook__
U = m.MedicalRecordsUploader

ok = True
def check(name, cond):
    global ok; ok &= bool(cond); print(("PASS " if cond else "FAIL ") + name)

def original(image):
    """The version before Dec 16, 2026, kept as the reference."""
    gray = image.convert("L")
    w, h = gray.size
    small = gray.resize((max(1, w // 3), max(1, h // 3)))
    sw, sh = small.size
    sp = small.load()
    horiz = []
    for y in range(sh):
        dark = sum(1 for x in range(sw) if sp[x, y] < 100)
        horiz.append(dark > sw * 0.62)
    vert = []
    for x in range(sw):
        run = best = 0
        for y in range(sh):
            if sp[x, y] < 100:
                run += 1
                best = max(best, run)
            else:
                run = 0
        vert.append(best > sh * 0.07)
    px = gray.load()
    for y, hit in enumerate(horiz):
        if not hit:
            continue
        y0 = int(y * h / sh)
        y1 = min(h, int((y + 1) * h / sh) + 2)
        for yy in range(y0, y1):
            for x in range(w):
                if px[x, yy] < 190:
                    px[x, yy] = 255
    for x, hit in enumerate(vert):
        if not hit:
            continue
        x0 = int(x * w / sw)
        x1 = min(w, int((x + 1) * w / sw) + 2)
        for xx in range(x0, x1):
            for y in range(h):
                if px[xx, y] < 180:
                    px[xx, y] = 255
    return gray

u = U.__new__(U)

def page(w, h, seed):
    """A made-up page: grey noise, a boxed table, text-like marks."""
    rnd = random.Random(seed)
    img = Image.new("L", (w, h), 255)
    d = ImageDraw.Draw(img)
    for _ in range(w * h // 400):                      # speckles of every grey
        x, y = rnd.randrange(w), rnd.randrange(h)
        d.point((x, y), fill=rnd.randrange(256))
    for _ in range(rnd.randint(1, 6)):                 # table rules, some faint
        y = rnd.randrange(h); d.line((rnd.randrange(w // 8), y, w - rnd.randrange(w // 8), y),
                                      fill=rnd.choice([0, 60, 120, 185, 200]), width=rnd.randint(1, 9))
    for _ in range(rnd.randint(1, 6)):
        x = rnd.randrange(w); d.line((x, rnd.randrange(h // 3), x, h - rnd.randrange(h // 3)),
                                      fill=rnd.choice([0, 60, 120, 175, 185]), width=rnd.randint(1, 9))
    for _ in range(rnd.randint(5, 40)):                # text-like blocks
        x, y = rnd.randrange(w), rnd.randrange(h)
        d.rectangle((x, y, x + rnd.randint(2, 60), y + rnd.randint(2, 15)), fill=rnd.randrange(120))
    return img

cases = [page(*rnd_size, seed) for seed, rnd_size in enumerate(
    [(300, 400), (301, 397), (640, 480), (99, 1000), (1000, 99), (512, 512), (845, 466)] * 3)]
cases += [Image.new("L", (1, 1), 0), Image.new("L", (2, 2), 0), Image.new("L", (5, 3), 128),
          Image.new("L", (300, 300), 0), Image.new("L", (300, 300), 255), Image.new("L", (301, 299), 99),
          Image.new("RGB", (200, 260), (20, 200, 40))]
same = sum(u._erase_table_rules(img.copy()).tobytes() == original(img.copy()).tobytes() for img in cases)
check(f"same picture as the original on {len(cases)} made-up pages ({same} identical)", same == len(cases))

big = page(2534, 1385, 99)                              # the top 42% of a 300 dpi page
t = time.time(); a = original(big.copy()); t_old = time.time() - t
t = time.time(); b = u._erase_table_rules(big.copy()); t_new = time.time() - t
check(f"full-size patient box: identical, {t_old:.2f}s before, {t_new:.3f}s now", a.tobytes() == b.tobytes() and t_new < t_old)
img = page(400, 300, 7)
before = img.tobytes(); u._erase_table_rules(img)
check("the page passed in is left unchanged (a copy is whitened)", img.tobytes() == before)
print("\nALL PASS" if ok else "\nSOME FAILED")
