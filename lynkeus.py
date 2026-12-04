#!/usr/bin/env python3
"""lynkeus: summarize the differences between two PDF files.

Named after Lynkeus, the Argonaut whose sight was so sharp that he could
see through walls and under the earth.

Stages, from cheapest to most expensive:
  1. hashes   - raw sha1 and sha256, then a normalized hash that ignores metadata,
                plus a list of the metadata fields that differ
  2. text     - per-page text (pdftotext), pages aligned by similarity,
                word-level diff per page
  3. visual   - pages rendered (pdftoppm) and compared pixel-wise
                (ImageMagick compare)

Exit status: 0 = same content, 1 = content differs, 2 = error.
Requires: poppler-utils (pdftotext, pdftoppm, pdfinfo), qpdf, ImageMagick.
"""

from __future__ import annotations

import argparse
import concurrent.futures as cf
import difflib
import hashlib
import html
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

# --------------------------------------------------------------------------
# helpers


def run(cmd: list[str], ok=(0,)) -> subprocess.CompletedProcess:
    p = subprocess.run(cmd, capture_output=True)
    if p.returncode not in ok:
        raise RuntimeError(f"{cmd[0]} failed ({p.returncode}): "
                           f"{p.stderr.decode(errors='replace').strip()}")
    return p


def need(*tools: str) -> None:
    missing = [t for t in tools if shutil.which(t) is None]
    if missing:
        print(f"lynkeus: missing required tools: {', '.join(missing)}", file=sys.stderr)
        sys.exit(2)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def file_hashes(path: Path) -> tuple[str, str]:
    """(sha1, sha256) of a file, read in chunks."""
    h1, h256 = hashlib.sha1(), hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h1.update(chunk)
            h256.update(chunk)
    return h1.hexdigest(), h256.hexdigest()


# --------------------------------------------------------------------------
# stage 1: hashes and metadata

VOLATILE = re.compile(
    rb"^\s*/(CreationDate|ModDate|ID|Producer|Creator)\b.*$", re.M)
XMP = re.compile(rb"<\?xpacket begin.*?<\?xpacket end[^>]*>", re.S)


def normalized_hash(path: Path, tmp: Path) -> str:
    """Hash of the uncompressed, deterministically-numbered PDF with the
    volatile metadata (dates, IDs, producer, XMP packet) removed."""
    out = tmp / (path.stem + ".qdf")
    # qpdf exit code 3 = succeeded with warnings (damaged but readable)
    run(["qpdf", "--qdf", "--object-streams=disable", "--compress-streams=n",
         "--decode-level=generalized", "--deterministic-id",
         "--no-original-object-ids",
         str(path), str(out)], ok=(0, 3))
    data = out.read_bytes()
    data = XMP.sub(b"", data)
    data = VOLATILE.sub(b"", data)
    return sha256(data)


def pdfinfo(path: Path) -> dict[str, str]:
    p = run(["pdfinfo", str(path)])
    info = {}
    for line in p.stdout.decode(errors="replace").splitlines():
        k, sep, v = line.partition(":")
        if sep:
            info[k.strip()] = v.strip()
    return info


# --------------------------------------------------------------------------
# stage 2: text


def page_texts(path: Path) -> list[str]:
    p = run(["pdftotext", "-enc", "UTF-8", str(path), "-"])
    pages = p.stdout.decode("utf-8", errors="replace").split("\f")
    if pages and not pages[-1].strip():
        pages.pop()            # pdftotext ends with a trailing form feed
    return pages


INVISIBLE = re.compile("[\ufe00-\ufe0f\u200b-\u200d\u2060\ufeff\u00ad]")


def words(text: str) -> list[str]:
    """Normalized word list: NFKC (so ¹→1, ﬁ→fi, 𝑥→x), invisible characters
    and variation selectors dropped, hyphenation at line ends undone."""
    text = INVISIBLE.sub("", unicodedata.normalize("NFKC", text))
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)
    return text.split()


def similarity(a: list[str], b: list[str]) -> float:
    if not a and not b:
        return 1.0
    return difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()


def align_block(A, B, ia, ib, threshold=0.4):
    """Needleman-Wunsch alignment of page lists A[ia..] and B[ib..].
    Returns a list of (i or None, j or None)."""
    n, m = len(A), len(B)
    sim = [[similarity(A[i], B[j]) for j in range(m)] for i in range(n)]
    gap = threshold / 2   # pairing below `threshold` scores worse than 2 gaps
    score = [[0.0] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        score[i][0] = -gap * i
    for j in range(1, m + 1):
        score[0][j] = -gap * j
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            score[i][j] = max(score[i - 1][j - 1] + sim[i - 1][j - 1] - threshold,
                              score[i - 1][j] - gap,
                              score[i][j - 1] - gap)
    out, i, j = [], n, m
    while i or j:
        if i and j and score[i][j] == score[i - 1][j - 1] + sim[i - 1][j - 1] - threshold:
            out.append((ia + i - 1, ib + j - 1)); i -= 1; j -= 1
        elif i and score[i][j] == score[i - 1][j] - gap:
            out.append((ia + i - 1, None)); i -= 1
        else:
            out.append((None, ib + j - 1)); j -= 1
    return out[::-1]


def align_pages(wa: list[list[str]], wb: list[list[str]]):
    """Pair pages of A and B: exact matches first, then similarity-based
    alignment inside the remaining blocks."""
    keys_a = [" ".join(w) for w in wa]
    keys_b = [" ".join(w) for w in wb]
    sm = difflib.SequenceMatcher(None, keys_a, keys_b, autojunk=False)
    pairs = []
    for op, a0, a1, b0, b1 in sm.get_opcodes():
        if op == "equal":
            pairs += list(zip(range(a0, a1), range(b0, b1)))
        else:
            pairs += align_block(wa[a0:a1], wb[b0:b1], a0, b0)
    return pairs


def word_diff(a: list[str], b: list[str], ctx=6, max_hunks=5):
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    added = removed = 0
    hunks = []
    for op, a0, a1, b0, b1 in sm.get_opcodes():
        if op == "equal":
            continue
        removed += a1 - a0
        added += b1 - b0
        hunks.append((a[max(0, a0 - ctx):a0], a[a0:a1], b[b0:b1], a[a1:a1 + ctx]))
    return added, removed, hunks[:max_hunks], len(hunks)


# --------------------------------------------------------------------------
# stage 3: visual


def render(path: Path, outdir: Path, dpi: int) -> list[Path]:
    outdir.mkdir(parents=True, exist_ok=True)
    run(["pdftoppm", "-r", str(dpi), "-png", str(path), str(outdir / "p")],
        ok=(0, 99))
    # pdftoppm zero-pads to the width of the page count: sort numerically
    files = sorted(outdir.glob("p-*.png"),
                   key=lambda p: int(p.stem.split("-")[-1]))
    return files


def render_page(path: Path, index: int, dpi: int, out: Path) -> Path:
    """Render one page (0-based index) to out (a .png path)."""
    n = str(index + 1)
    run(["pdftoppm", "-r", str(dpi), "-png", "-singlefile", "-f", n, "-l", n,
         str(path), str(out.with_suffix(""))], ok=(0, 99))
    return out


def diff_overlay(a: Path, b: Path, out: Path, fuzz: float, radius=6,
                 color="#ff2d55") -> bool:
    """Write a transparent PNG marking the changed areas between two
    same-size images: changed pixels dilated into blobs, light fill plus a
    stronger outline. Returns False when nothing changed."""
    mask = out.with_name(out.stem + "-mask.png")
    p = subprocess.run(["magick", "compare", "-metric", "AE", "-fuzz", f"{fuzz}%",
                        "-highlight-color", "white", "-lowlight-color", "black",
                        "-compose", "src", str(a), str(b), str(mask)],
                       capture_output=True)
    if p.returncode not in (0, 1) or float(p.stderr.split()[0]) == 0:
        mask.unlink(missing_ok=True)
        return False
    # alpha = 25% inside the blobs + 65% on their outline
    run(["magick", str(mask), "-colorspace", "gray",
         "-morphology", "Dilate", f"Disk:{radius}", "-threshold", "50%",
         "(", "+clone", "-morphology", "EdgeIn", "Disk:1.5", "-evaluate", "multiply", "0.65", ")",
         "(", "-clone", "0", "-evaluate", "multiply", "0.25", ")",
         "-delete", "0", "-compose", "plus", "-composite", str(mask)])
    run(["magick", str(mask), "(", "+clone", "-fill", color, "-colorize", "100", ")",
         "+swap", "-alpha", "off", "-compose", "copyalpha", "-composite",
         "-define", "png:compression-level=9", f"PNG32:{out}"])
    mask.unlink()
    return True


def quantize(path: Path, colors: int) -> None:
    """Shrink a report PNG in place with a reduced palette (text stays sharp,
    files get ~3x smaller)."""
    run(["magick", str(path), "-dither", "None", "-colors", str(colors),
         "-define", "png:compression-level=9", f"PNG8:{path}"])


def compare_images(a: Path, b: Path, out: Path, fuzz: float):
    """Return the number of differing pixels and the total pixel count,
    or None when the images differ in size."""
    cmd = ["magick", "compare", "-metric", "AE", "-fuzz", f"{fuzz}%",
           str(a), str(b), str(out)]
    p = subprocess.run(cmd, capture_output=True)
    err = p.stderr.decode(errors="replace").strip()
    if p.returncode not in (0, 1):
        if "image widths or heights differ" in err:
            return None
        raise RuntimeError(f"compare failed: {err}")
    # IM7 prints e.g. "1234" or "1234 (0.0123)"
    diff = float(err.split()[0])
    size = run(["magick", "identify", "-format", "%w %h", str(a)]).stdout.split()
    total = int(size[0]) * int(size[1])
    return int(diff), total


# --------------------------------------------------------------------------
# report model


@dataclass
class PagePair:
    a: int | None          # 0-based page index in A
    b: int | None
    text_sim: float = 1.0
    added: int = 0
    removed: int = 0
    reordered: bool = False   # same words, different order
    hunks: list = field(default_factory=list)
    n_hunks: int = 0
    vis_pixels: int | None = None   # differing pixels
    vis_frac: float | None = None
    vis_size_mismatch: bool = False
    vis_raw_frac: float | None = None  # before applying --min-pixels
    diff_png: Path | None = None       # compare output, kept for every pair

    @property
    def text_changed(self):
        return self.added or self.removed

    @property
    def visual_changed(self):
        return self.vis_size_mismatch or bool(self.vis_frac)

    def label(self):
        a = "-" if self.a is None else str(self.a + 1)
        b = "-" if self.b is None else str(self.b + 1)
        return f"{a}→{b}" if a != b else a

    def kind(self):
        if self.a is None:
            return "added"
        if self.b is None:
            return "removed"
        if self.text_changed:
            return "text"
        if self.reordered:
            return "reordered"
        if self.visual_changed:
            return "visual-only"
        return "same"


# --------------------------------------------------------------------------
# main


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("a", type=Path)
    ap.add_argument("b", type=Path)
    ap.add_argument("-o", "--out", type=Path,
                    help="write diff images and report.html to this directory")
    ap.add_argument("--dpi", type=int, default=60, help="render resolution (default 60)")
    ap.add_argument("--fuzz", type=float, default=10,
                    help="per-pixel colour tolerance in %% (default 10)")
    ap.add_argument("--min-pixels", type=int, default=4,
                    help="ignore pages where fewer pixels than this differ "
                         "(default 4, at the render resolution). A changed "
                         "page number touches 10-20 pixels at 60 dpi; "
                         "rendering noise 0-1")
    ap.add_argument("--zoom-dpi", type=int, default=120,
                    help="resolution of the zoomable page images in the HTML "
                         "report (default 120)")
    ap.add_argument("--colors", type=int, default=64,
                    help="palette size of the report images; 0 keeps full "
                         "colour (default 64)")
    ap.add_argument("--no-visual", action="store_true", help="skip stage 3")
    ap.add_argument("-v", "--verbose", action="store_true",
                    help="show word-level snippets for every changed page")
    args = ap.parse_args(argv)

    need("pdftotext", "pdftoppm", "pdfinfo", "qpdf",
         *(() if args.no_visual else ("magick",)))
    for p in (args.a, args.b):
        if not p.is_file():
            print(f"lynkeus: {p}: no such file", file=sys.stderr)
            return 2

    tmp = Path(tempfile.mkdtemp(prefix="lynkeus-"))
    try:
        return compare(args, tmp)
    except RuntimeError as e:
        print(f"lynkeus: {e}", file=sys.stderr)
        return 2
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def compare(args, tmp: Path) -> int:
    A, B = args.a, args.b
    out = []
    say = out.append

    # ---- stage 1
    (sha1_a, raw_a), (sha1_b, raw_b) = file_hashes(A), file_hashes(B)
    say(f"== 1. hashes")
    for tag, name, h1, h256 in (("A", A, sha1_a, raw_a), ("B", B, sha1_b, raw_b)):
        say(f"  {tag}: {name}")
        say(f"     sha1   {h1}")
        say(f"     sha256 {h256}")
    sha1s = (sha1_a, sha1_b)

    def finish_early(headline: str, body: str) -> int:
        text = "\n".join(out)
        print(text)
        if args.out:
            write_html(args, sha1s, headline, text, body, details_open=True)
            print(f"\nreport: {args.out / 'report.html'}")
        return 0

    if raw_a == raw_b:
        say("identical bytes")
        return finish_early("Identical files: the bytes are the same.",
                            "<p class=verdict>Both files have the same SHA-1 and "
                            "SHA-256: no further comparison needed.</p>")
    say("raw hashes differ")
    norm_a, norm_b = normalized_hash(A, tmp), normalized_hash(B, tmp)
    ia, ib = pdfinfo(A), pdfinfo(B)
    meta = [k for k in sorted(set(ia) | set(ib))
            if k not in ("File size",) and ia.get(k) != ib.get(k)]
    for k in meta:
        say(f"  meta {k}: {ia.get(k, '∅')!r} → {ib.get(k, '∅')!r}")
    say(f"  file size: {A.stat().st_size:,} → {B.stat().st_size:,} bytes")
    if norm_a == norm_b:
        say("normalized hash identical: same content, only metadata differs")
        rows = "".join(f"<tr><th>{html.escape(k)}</th><td>{html.escape(ia.get(k, '∅'))}</td>"
                       f"<td>{html.escape(ib.get(k, '∅'))}</td></tr>" for k in meta)
        rows += (f"<tr><th>File size</th><td>{A.stat().st_size:,} bytes</td>"
                 f"<td>{B.stat().st_size:,} bytes</td></tr>")
        return finish_early(
            "Same content: only the metadata differs.",
            "<p class=verdict>The files differ, but once dates, IDs, producer and "
            "XMP metadata are removed they are the same, so the pages were not "
            "compared further.</p>"
            f"<table class=meta><tr><th></th><th>A</th><th>B</th></tr>{rows}</table>")
    say("normalized hash differs: content changed")

    # ---- stage 2
    ta, tb = page_texts(A), page_texts(B)
    wa, wb = [words(t) for t in ta], [words(t) for t in tb]
    pairs = [PagePair(i, j) for i, j in align_pages(wa, wb)]
    for p in pairs:
        if p.a is not None and p.b is not None:
            a, b = wa[p.a], wb[p.b]
            if a != b and Counter(a) == Counter(b):
                p.reordered = True
            elif a != b:
                p.text_sim = similarity(a, b)
                p.added, p.removed, p.hunks, p.n_hunks = word_diff(a, b)

    # ---- stage 3
    imgs_a = imgs_b = None
    if not args.no_visual:
        with cf.ThreadPoolExecutor(2) as ex:
            fa = ex.submit(render, A, tmp / "a", args.dpi)
            fb = ex.submit(render, B, tmp / "b", args.dpi)
            imgs_a, imgs_b = fa.result(), fb.result()
        diffdir = tmp / "diff"
        diffdir.mkdir()

        def vis(p: PagePair):
            if p.a is None or p.b is None:
                return
            d = diffdir / f"diff-{p.a + 1:03d}-{p.b + 1:03d}.png"
            r = compare_images(imgs_a[p.a], imgs_b[p.b], d, args.fuzz)
            if r is None:
                p.vis_size_mismatch = True
                return
            p.vis_pixels, total = r
            frac = p.vis_pixels / total
            p.vis_raw_frac = frac
            p.vis_frac = frac if p.vis_pixels >= args.min_pixels else 0.0
            p.diff_png = d

        with cf.ThreadPoolExecutor(os.cpu_count() or 4) as ex:
            list(ex.map(vis, pairs))

    # ---- summary
    kinds = {}
    for p in pairs:
        kinds.setdefault(p.kind(), []).append(p)

    say("")
    say(f"== 2. text   ({len(ta)} vs {len(tb)} pages)")
    if not any(p.text_changed for p in pairs) and "added" not in kinds and "removed" not in kinds:
        say("extracted text identical on every page")
    for p in pairs:
        if p.a is None:
            say(f"  page {p.label()}: ADDED  “{snippet(wb[p.b])}”")
        elif p.b is None:
            say(f"  page {p.label()}: REMOVED  “{snippet(wa[p.a])}”")
        elif p.text_changed:
            say(f"  page {p.label()}: +{p.added}/−{p.removed} words "
                f"({p.n_hunks} change{'s' * (p.n_hunks != 1)}, similarity {p.text_sim:.0%})")
            for h in p.hunks[: None if args.verbose else 2]:
                say("      " + fmt_hunk(h))
            if not args.verbose and p.n_hunks > 2:
                say(f"      … {p.n_hunks - 2} more (use -v)")

    reo = kinds.get("reordered", [])
    if reo:
        say(f"  same words in a different order (extraction order, usually math/tables): {pages(reo)}")

    if not args.no_visual:
        say("")
        say(f"== 3. visual (dpi {args.dpi}, fuzz {args.fuzz:g}%, "
            f"threshold {args.min_pixels} px)")
        vo = kinds.get("visual-only", [])
        tv = [p for p in kinds.get("text", []) + reo if p.visual_changed]
        tnv = [p for p in kinds.get("text", []) if not p.visual_changed]
        mism = [p for p in pairs if p.vis_size_mismatch]
        if mism:
            say(f"  page size changed: {pages(mism)}")
        say(f"  visual-only changes (text identical): {pages(vo) or 'none'}")
        for p in sorted(vo, key=lambda p: -(p.vis_frac or 0))[:10]:
            if p.vis_frac:
                say(f"      page {p.label()}: {p.vis_frac:.2%} of pixels")
        say(f"  text + visual changes: {pages(tv) or 'none'}")
        if tnv:
            say(f"  text changed, visual change below {args.min_pixels} px at "
                f"{args.dpi} dpi: {pages(tnv)} (tiny glyphs such as page "
                "numbers, or encoding / extraction differences)")

    say("")
    say("== summary")
    n_same = len(kinds.get("same", []))
    parts = [f"{len(pairs)} aligned pages", f"{n_same} unchanged"]
    for k, name in (("text", "text changes"), ("reordered", "reordered text"),
                    ("visual-only", "visual-only"),
                    ("added", "added"), ("removed", "removed")):
        if kinds.get(k):
            parts.append(f"{len(kinds[k])} {name}")
    say(", ".join(parts))
    shifted = [p for p in pairs if p.a is not None and p.b is not None and p.a != p.b]
    if shifted:
        say(f"page numbering shifts from A p.{shifted[0].a + 1} → B p.{shifted[0].b + 1}")

    text = "\n".join(out)
    print(text)

    if args.out:
        write_report(args, pairs, ta, tb, text, imgs_a, imgs_b, args.min_pixels, sha1s)
        print(f"\nreport: {args.out / 'report.html'}")

    return 0 if n_same == len(pairs) else 1


def snippet(ws: list[str], n=10) -> str:
    s = " ".join(ws[:n])
    return s + (" …" if len(ws) > n else "")


def fmt_hunk(h) -> str:
    pre, old, new, post = h
    def cut(ws, n=12):
        return " ".join(ws) if len(ws) <= n else " ".join(ws[:n]) + " …"
    s = " ".join(pre[-4:])
    if old:
        s += f" [-{cut(old)}-]"
    if new:
        s += f" {{+{cut(new)}+}}"
    s += " " + " ".join(post[:4])
    return s.strip()


def pages(ps: list[PagePair]) -> str:
    return ", ".join(p.label() for p in ps)


# --------------------------------------------------------------------------
# HTML report


def write_report(args, pairs, ta, tb, summary, imgs_a, imgs_b, min_pixels, sha1s):
    out: Path = args.out
    out.mkdir(parents=True, exist_ok=True)
    imgdir = out / "img"
    imgdir.mkdir(exist_ok=True)
    zoom = {}
    if imgs_a is not None and pairs:
        zoom = render_zoom(args, pairs, imgdir / "zoom")
    rows = []
    for p in pairs:
        k = p.kind()
        body = ""
        if p.a is not None and p.b is not None and p.text_changed:
            body += "<ul class=hunks>" + "".join(
                f"<li>{hunk_html(h)}</li>" for h in p.hunks) + "</ul>"
            if p.n_hunks > len(p.hunks):
                body += f"<p class=more>… {p.n_hunks - len(p.hunks)} more changes</p>"
        elif k == "reordered":
            body += "<p class=more>Same words, different extraction order.</p>"
        elif k in ("added", "removed"):
            t = tb[p.b] if p.a is None else ta[p.a]
            body += f"<pre>{html.escape(t.strip()[:600])}</pre>"
        imgs = page_images(p, imgs_a, imgs_b, imgdir, min_pixels)
        z = zoom.get(id(p), {})
        zattrs = "".join(f" data-z{key}='{html.escape(v)}'" for key, v in z.items())
        rows.append(f"<section class='{k}' data-kind='{k}' data-label='page {html.escape(p.label())}'{zattrs}>"
                    f"<h2>page {html.escape(p.label())} "
                    f"<span class=tag>{KIND_LABEL.get(k, k)}</span></h2>{body}{imgs}</section>")
    counts = {}
    for p in pairs:
        counts[p.kind()] = counts.get(p.kind(), 0) + 1
    order = ["text", "reordered", "visual-only", "added", "removed", "same"]
    # unchanged pages start hidden, unless nothing else changed
    show_same = len(counts) == 1
    chips = "".join(
        f"<label class='chip {k}'><input type=checkbox value='{k}'"
        f"{' checked' if k != 'same' or show_same else ''}> "
        f"{KIND_LABEL.get(k, k)} <b>{counts[k]}</b></label>"
        for k in order if counts.get(k))
    filters = (f"<div id=filters>Show: {chips}"
               f"<button data-set=all>all</button><button data-set=none>none</button>"
               f"<span id=shown></span></div>") if chips else ""
    headline = summary.rstrip().splitlines()[-1]
    if headline.startswith("page numbering shifts"):
        headline = summary.rstrip().splitlines()[-2] + " — " + headline
    write_html(args, sha1s, headline, summary,
               "".join(rows) or "<p>No pages.</p>", filters)
    if args.colors:
        files = [f for f in imgdir.rglob("*.png") if not f.name.startswith("ov-")]
        with cf.ThreadPoolExecutor(os.cpu_count() or 4) as ex:
            list(ex.map(lambda f: quantize(f, args.colors), files))


KIND_LABEL = {"same": "unchanged"}


def write_html(args, sha1s, headline: str, summary: str, body: str,
               filters: str = "", details_open: bool = False) -> None:
    """Write report.html: sticky header (files, sha1, filters), headline,
    folded text report, then the body (page sections or a verdict)."""
    out: Path = args.out
    out.mkdir(parents=True, exist_ok=True)

    def file_id(tag, path, sha1):
        return (f"<span class=file><b>{tag}</b> {html.escape(str(path))} "
                f"<code title='sha1 {sha1}'>sha1 {sha1[:10]}</code></span>")
    header = (f"<header id=top><div class=files>{file_id('A', args.a, sha1s[0])}"
              f"<span class=arrow>→</span>{file_id('B', args.b, sha1s[1])}</div>"
              f"{filters}</header>")
    doc = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>lynkeus {html.escape(args.a.name)} vs {html.escape(args.b.name)}</title>
<style>
body{{font:14px/1.45 system-ui,sans-serif;max-width:1200px;margin:2em auto;padding:0 1em;color:#222}}
.headline{{font-size:15px;font-weight:600}} details summary{{cursor:pointer;color:#555}}
pre.summary{{background:#f6f6f6;padding:1em;overflow:auto;font-size:12px}}
section{{border-top:1px solid #ddd;padding:.5em 0}}
h2{{font-size:16px;margin:.4em 0}}
.tag{{font-size:11px;padding:1px 6px;border-radius:3px;background:#eee;vertical-align:middle}}
.text .tag{{background:#fde2b8}} .visual-only .tag{{background:#d6e6fb}}
.added .tag{{background:#cdeccd}} .reordered .tag{{background:#eadcf6}} .removed .tag{{background:#f6cfcf}}
del{{background:#fbd3d3;text-decoration:line-through}} ins{{background:#cdf0cd;text-decoration:none}}
.imgs{{display:flex;gap:8px}} figure{{margin:0;flex:1}} img{{width:100%;border:1px solid #ccc}}
figcaption{{font-size:11px;color:#666;text-align:center}}
.imgs figure{{max-width:33%}} .nodiff div{{border:1px dashed #ccc;color:#888;height:100%;display:flex;align-items:center;justify-content:center}}
#top{{position:sticky;top:0;background:#fff;padding:.6em 0;border-bottom:1px solid #ddd;z-index:1}}
.files{{display:flex;flex-wrap:wrap;gap:4px 12px;align-items:baseline;font-size:17px;font-weight:600}}
.file b{{color:#888;font-weight:600}} .arrow{{color:#888}}
.file code{{font-size:11px;font-weight:400;color:#666;background:#f3f3f3;padding:1px 5px;border-radius:3px}}
#filters{{margin-top:.5em;display:flex;flex-wrap:wrap;gap:6px;align-items:center}}
.chip{{padding:2px 8px;border-radius:12px;background:#eee;cursor:pointer;user-select:none}}
.chip.text{{background:#fde2b8}} .chip.visual-only{{background:#d6e6fb}} .chip.reordered{{background:#eadcf6}}
.chip.added{{background:#cdeccd}} .chip.removed{{background:#f6cfcf}}
.chip:has(input:not(:checked)){{opacity:.45}}
#filters button{{font:inherit;font-size:12px}} #shown{{color:#666;font-size:12px;margin-left:auto}}
section.hidden{{display:none}}
.same .tag,.chip.same{{background:#e4e4e4}} section.same h2{{color:#777}}
.verdict{{font-size:15px}} table.meta{{border-collapse:collapse;font-size:13px}}
table.meta th,table.meta td{{border:1px solid #ddd;padding:3px 10px;text-align:left}}
table.meta th{{background:#f6f6f6}}
section[data-za] .imgs img, section[data-zb] .imgs img{{cursor:zoom-in}}
#lb{{position:fixed;inset:0;background:#1d1f22;z-index:10;display:flex;flex-direction:column;color:#ddd}}
#lb[hidden]{{display:none}}
.lb-bar{{display:flex;align-items:center;gap:6px;padding:6px 10px;background:#2a2d31;flex-wrap:wrap}}
.lb-bar button{{font:inherit;font-size:13px;background:#3a3e44;color:#eee;border:1px solid #555;border-radius:4px;padding:2px 9px;cursor:pointer}}
.lb-bar button:hover{{background:#4a4f56}} .lb-bar button.on{{background:#5a6f8f;border-color:#7a93b8}}
.lb-bar button:disabled{{opacity:.35;cursor:default}}
#lb-title{{font-weight:600;margin-right:8px}} #lb-zoom{{min-width:4em;text-align:right;font-variant-numeric:tabular-nums}}
.lb-hint{{margin-left:auto;font-size:11px;color:#999}}
.lb-panes{{flex:1;display:flex;gap:4px;padding:4px;min-height:0}}
.pane{{flex:1;position:relative;overflow:hidden;background:#2b2e33;cursor:grab;touch-action:none}}
.pane.drag{{cursor:grabbing}} .pane[hidden]{{display:none}}
.pane img{{position:absolute;inset:0;width:100%;height:100%;object-fit:contain;transform-origin:0 0;
  border:0;user-select:none;-webkit-user-drag:none;pointer-events:none}}
.pane img.ov{{display:none}} #lb.marks .pane img.ov.has{{display:block}}
.pane .cap{{position:absolute;top:6px;left:8px;z-index:1;background:rgba(0,0,0,.6);padding:1px 8px;border-radius:3px;font-size:12px}}
.pane .missing{{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;color:#888}}
</style></head><body>
{header}
<p class=headline>{html.escape(headline)}</p>
<details{' open' if details_open else ''}><summary>Full text report (hashes, metadata, text changes)</summary>
<pre class=summary>{html.escape(summary)}</pre></details>
{body}
<div id=lb hidden>
  <div class=lb-bar>
    <span id=lb-title></span>
    <button id=lb-prev title="previous page (←)">‹ prev</button>
    <button id=lb-next title="next page (→)">next ›</button>
    <button id=lb-out title="zoom out (−)">−</button>
    <span id=lb-zoom>100%</span>
    <button id=lb-in title="zoom in (+)">+</button>
    <button id=lb-fit title="fit (0)">fit</button>
    <button id=lb-diff title="show the diff pane (d)">diff</button>
    <button id=lb-ov class=on title="mark the changed areas on A and B (m)">marks</button>
    <span class=lb-hint>wheel: zoom · drag: pan · double-click: zoom in/out · ←/→: page · d: diff · m: marks · Esc: close</span>
    <button id=lb-close title="close (Esc)">✕</button>
  </div>
  <div class=lb-panes>
    <div class=pane data-k=a><span class=cap>A</span><img alt=""><img class=ov alt=""></div>
    <div class=pane data-k=d hidden><span class=cap>diff</span><img alt=""></div>
    <div class=pane data-k=b><span class=cap>B</span><img alt=""><img class=ov alt=""></div>
  </div>
</div>
<script>
const boxes = [...document.querySelectorAll('#filters input')];
const secs = [...document.querySelectorAll('section[data-kind]')];
function apply() {{
  const on = new Set(boxes.filter(b => b.checked).map(b => b.value));
  let n = 0;
  for (const s of secs) {{ const v = on.has(s.dataset.kind); s.classList.toggle('hidden', !v); n += v; }}
  const el = document.getElementById('shown'); if (el) el.textContent = n + ' / ' + secs.length + ' pages shown';
}}
boxes.forEach(b => b.addEventListener('change', apply));
document.querySelectorAll('#filters button').forEach(btn => btn.addEventListener('click', () => {{
  boxes.forEach(b => b.checked = btn.dataset.set === 'all'); apply();
}}));
apply();

// ---- side-by-side viewer: one shared transform for all panes, so A, B
// and the diff stay aligned while zooming and panning
(() => {{
  const lb = document.getElementById('lb');
  const panes = [...lb.querySelectorAll('.pane')];
  const $ = id => document.getElementById(id);
  let cur = null, showDiff = false, t = {{s: 1, x: 0, y: 0}};
  lb.classList.add('marks');

  function render() {{
    for (const img of lb.querySelectorAll('.pane img')) img.style.transform =
      `translate(${{t.x}}px,${{t.y}}px) scale(${{t.s}})`;
    $('lb-zoom').textContent = Math.round(t.s * 100) + '%';
  }}
  function zoomAt(px, py, s2) {{
    s2 = Math.min(20, Math.max(1, s2));
    t.x = px - (px - t.x) * (s2 / t.s);
    t.y = py - (py - t.y) * (s2 / t.s);
    t.s = s2;
    if (t.s === 1) t.x = t.y = 0;
    render();
  }}
  function center() {{
    const r = panes.find(p => !p.hidden).getBoundingClientRect();
    return [r.width / 2, r.height / 2];
  }}
  function fit() {{ t = {{s: 1, x: 0, y: 0}}; render(); }}
  const visible = () => secs.filter(s => !s.classList.contains('hidden') && (s.dataset.za || s.dataset.zb));

  function open(sec) {{
    cur = sec;
    const d = sec.dataset;
    $('lb-title').textContent = d.label + ' — ' + d.kind;
    const src = {{a: d.za, b: d.zb, d: d.zd}};
    const cap = {{a: d.zcapa, b: d.zcapb, d: d.zcapd}};
    for (const p of panes) {{
      const k = p.dataset.k, img = p.querySelector('img'), ov = p.querySelector('img.ov');
      if (ov) {{
        ov.classList.toggle('has', !!d.zov);
        if (d.zov) ov.src = d.zov; else ov.removeAttribute('src');
      }}
      p.hidden = k === 'd' ? !(showDiff && src.d) : !src[k];
      if (src[k]) img.src = src[k]; else img.removeAttribute('src');
      p.querySelector('.cap').textContent = cap[k] || '';
    }}
    $('lb-diff').disabled = !src.d;
    $('lb-ov').disabled = !d.zov;
    $('lb-diff').classList.toggle('on', showDiff && !!src.d);
    const v = visible(), i = v.indexOf(sec);
    $('lb-prev').disabled = i <= 0;
    $('lb-next').disabled = i < 0 || i >= v.length - 1;
    lb.hidden = false;
    document.body.style.overflow = 'hidden';
    render();
  }}
  function close() {{
    lb.hidden = true; document.body.style.overflow = '';
    if (cur) cur.scrollIntoView({{block: 'nearest'}});
  }}
  function step(n) {{
    const v = visible(), i = v.indexOf(cur) + n;
    if (i >= 0 && i < v.length) open(v[i]);   // keep the zoom: compare the same spot
  }}

  document.addEventListener('click', e => {{
    const img = e.target.closest('section .imgs img');
    if (!img) return;
    const sec = img.closest('section');
    if (sec.dataset.za || sec.dataset.zb) {{ fit(); open(sec); }}
  }});
  for (const p of panes) {{
    p.addEventListener('wheel', e => {{
      e.preventDefault();
      const r = p.getBoundingClientRect();
      zoomAt(e.clientX - r.left, e.clientY - r.top, t.s * Math.exp(-e.deltaY * 0.0015));
    }}, {{passive: false}});
    p.addEventListener('dblclick', e => {{
      const r = p.getBoundingClientRect();
      if (t.s > 1) fit(); else zoomAt(e.clientX - r.left, e.clientY - r.top, 3);
    }});
    p.addEventListener('pointerdown', e => {{
      p.setPointerCapture(e.pointerId); p.classList.add('drag');
      let lx = e.clientX, ly = e.clientY;
      const move = ev => {{ t.x += ev.clientX - lx; t.y += ev.clientY - ly; lx = ev.clientX; ly = ev.clientY; render(); }};
      const up = () => {{ p.classList.remove('drag'); p.removeEventListener('pointermove', move); p.removeEventListener('pointerup', up); }};
      p.addEventListener('pointermove', move); p.addEventListener('pointerup', up);
    }});
  }}
  $('lb-close').onclick = close;
  $('lb-prev').onclick = () => step(-1);
  $('lb-next').onclick = () => step(1);
  $('lb-in').onclick = () => zoomAt(...center(), t.s * 1.5);
  $('lb-out').onclick = () => zoomAt(...center(), t.s / 1.5);
  $('lb-fit').onclick = fit;
  $('lb-diff').onclick = () => {{ showDiff = !showDiff; open(cur); }};
  const toggleMarks = () => $('lb-ov').classList.toggle('on', lb.classList.toggle('marks'));
  $('lb-ov').onclick = toggleMarks;
  document.addEventListener('keydown', e => {{
    if (lb.hidden) return;
    const k = e.key;
    if (k === 'Escape') close();
    else if (k === 'ArrowLeft') step(-1);
    else if (k === 'ArrowRight') step(1);
    else if (k === '+' || k === '=') zoomAt(...center(), t.s * 1.5);
    else if (k === '-') zoomAt(...center(), t.s / 1.5);
    else if (k === '0') fit();
    else if (k === 'd' && cur.dataset.zd) {{ showDiff = !showDiff; open(cur); }}
    else if (k === 'm') toggleMarks();
    else return;
    e.preventDefault();
  }});
}})();
</script>
</body></html>"""
    (out / "report.html").write_text(doc, encoding="utf-8")


def render_zoom(args, listed, zdir: Path) -> dict:
    """Render the listed pages at --zoom-dpi (plus a diff at that resolution)
    for the viewer. Returns {id(pair): {"a": relpath, "b": ..., "d": ...}}."""
    zdir.mkdir(parents=True, exist_ok=True)

    def job(p: PagePair):
        r = {}
        if p.a is not None:
            render_page(args.a, p.a, args.zoom_dpi, zdir / f"a-{p.a + 1:03d}.png")
            r["a"] = f"img/zoom/a-{p.a + 1:03d}.png"
            r["capa"] = f"A: {args.a.name} p.{p.a + 1}"
        if p.b is not None:
            render_page(args.b, p.b, args.zoom_dpi, zdir / f"b-{p.b + 1:03d}.png")
            r["b"] = f"img/zoom/b-{p.b + 1:03d}.png"
            r["capb"] = f"B: {args.b.name} p.{p.b + 1}"
        if "a" in r and "b" in r and not p.vis_size_mismatch:
            d = zdir / f"diff-{p.a + 1:03d}-{p.b + 1:03d}.png"
            if compare_images(zdir / f"a-{p.a + 1:03d}.png",
                              zdir / f"b-{p.b + 1:03d}.png", d, args.fuzz):
                r["d"] = f"img/zoom/{d.name}"
                r["capd"] = "diff (red: changed pixels)"
            ov = zdir / f"ov-{p.a + 1:03d}-{p.b + 1:03d}.png"
            if diff_overlay(zdir / f"a-{p.a + 1:03d}.png",
                            zdir / f"b-{p.b + 1:03d}.png", ov, args.fuzz):
                r["ov"] = f"img/zoom/{ov.name}"
        return id(p), r

    with cf.ThreadPoolExecutor(os.cpu_count() or 4) as ex:
        return dict(ex.map(job, listed))


def page_images(p: PagePair, imgs_a, imgs_b, imgdir: Path, min_pixels) -> str:
    """A / diff / B figures for a page pair; only one figure for an added or
    removed page. Empty when the visual stage was skipped."""
    if imgs_a is None:
        return ""

    def fig(src: Path, name: str, caption: str) -> str:
        shutil.copy(src, imgdir / name)
        return (f"<figure><img loading=lazy src='img/{name}'>"
                f"<figcaption>{html.escape(caption)}</figcaption></figure>")

    figs = []
    if p.a is not None:
        figs.append(fig(imgs_a[p.a], f"a-{p.a + 1:03d}.png", f"A p.{p.a + 1}"))
    if p.a is not None and p.b is not None:
        if p.vis_size_mismatch:
            figs.append("<figure class=nodiff><div>page size differs</div></figure>")
        elif p.diff_png and p.diff_png.exists():
            frac = p.vis_raw_frac or 0.0
            cap = f"diff {frac:.2%}"
            if not p.vis_frac:
                cap += f" ({p.vis_pixels} px, below the {min_pixels} px threshold: no visible change)"
            figs.append(fig(p.diff_png, p.diff_png.name, cap))
    if p.b is not None:
        figs.append(fig(imgs_b[p.b], f"b-{p.b + 1:03d}.png", f"B p.{p.b + 1}"))
    return f"<div class=imgs>{''.join(figs)}</div>"


def hunk_html(h) -> str:
    pre, old, new, post = h
    e = lambda ws: html.escape(" ".join(ws))
    s = e(pre[-6:])
    if old:
        s += f" <del>{e(old)}</del>"
    if new:
        s += f" <ins>{e(new)}</ins>"
    return s + " " + e(post[:6])


if __name__ == "__main__":
    sys.exit(main())
