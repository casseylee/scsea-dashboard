"""Temporary probe (deleted after use): can the OECD TiVA bulk file be downloaded with a plain HTTP client?"""
import subprocess, zipfile, csv, io, collections
u = "https://webfs-sti.oecd.org/files/STI-PIE/TIVA/2026/MAINSH/EXGR_FVASH.zip"
r = subprocess.run(["curl", "-sS", "-L", "-o", "/tmp/x.zip", "-w", "%{http_code} %{size_download}", u], capture_output=True, text=True)
print("curl", r.stdout, r.stderr[:300])
try:
    z = zipfile.ZipFile("/tmp/x.zip"); print(z.namelist())
    with z.open(z.namelist()[0]) as fh:
        rd = csv.reader(io.TextIOWrapper(fh, "utf-8", errors="replace")); h = next(rd); print(h)
        rows = [x for _, x in zip(range(300000), rd)]
    for i, c in enumerate(h):
        cc = collections.Counter(x[i] for x in rows); print("  ", c, len(cc), list(cc)[:20])
except Exception as e: print("not a zip:", e, open("/tmp/x.zip", "rb").read(300))
