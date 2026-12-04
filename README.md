# lynkeus

Summarize the differences between two PDF files: are they the same, did only
the metadata change, which pages changed their text, and which changed only
visually.

```console
$ lynkeus old.pdf new.pdf -o report/
== 1. hashes
  A: old.pdf
     sha1   22f31160f2070219505dbad8b13fcf56046d4708
     sha256 b78e50dfc0c1caea7c838c3af3b0d96ad5f6a3d3f959e226039f55846ef36d6a
  B: new.pdf
     ...
normalized hash differs: content changed

== 2. text   (78 vs 78 pages)
  page 17: +1/−2 words (1 change, similarity 99%)
      For example : + [-DIGIT S-] {+DIGITS+} = [0 − 9]
  ...

== 3. visual (dpi 60, fuzz 10%, threshold 4 px)
  visual-only changes (text identical): 2, 3, 13, 15, ...
  text + visual changes: 7, 8, 9, ...

== summary
78 aligned pages, 9 unchanged, 10 text changes, 5 reordered text, 54 visual-only

report: report/report.html
```

## The name

Lynkeus (Λυγκεύς, Lynceus in Latin) was the Argonaut with the sharpest eyes in
Greek myth. He could see through tree trunks, walls and rock, and spot things
from very far away. Pindar tells how, from the top of Mount Taygetus, he
spotted Castor hiding inside a hollow oak. His name became a byword for
sharp sight ("lynx-eyed"), and Goethe made him the tower watchman of
*Faust II*, "born to see, appointed to watch".

That's the job here: look through the surface of two PDFs (bytes, metadata,
text) and spot even the smallest visual change: a ticked box, a signature,
a page number that moved.

## How it works

The checks run from cheapest to most expensive, and stop as soon as the
answer is known:

1. **Hashes.** SHA-1 and SHA-256 of both files. If they differ, a
   *normalized* hash is computed: the file is rewritten by qpdf in a fixed
   form, and dates, IDs, producer and XMP metadata are removed. Equal
   normalized hashes mean "same content, only metadata differs", and the
   metadata fields that changed are listed.
2. **Text.** The text of each page is extracted (`pdftotext`) and normalized
   (Unicode NFKC, invisible characters and line-end hyphenation removed).
   Pages are matched by similarity, so an inserted or deleted page is
   reported as such instead of shifting every later page. Changed pages get
   a word count and word-level snippets. Pages with the same words in a
   different order (common with math and tables) are reported separately.
3. **Visual.** Matched pages are rendered (`pdftoppm`) and compared pixel by
   pixel (ImageMagick `compare`, with a colour tolerance). A page counts as
   visually changed when at least `--min-pixels` pixels differ. Pages whose
   text is identical but whose pixels differ are listed as **visual-only**:
   usually a figure, a font or layout change, or something pasted on top.

## Installation

lynkeus is a Python package with a `lynkeus` command. Once it is published on
PyPI:

```
uv tool install lynkeus      # or: pipx install lynkeus
```

From a checkout of this repository:

```
uv tool install .            # installs the `lynkeus` command
uv run lynkeus A.pdf B.pdf   # or run it in place, without installing
```

It also needs a few programs that pip and uv can't install: see
[Dependencies](#dependencies).

## Dependencies

### Python

Python 3.10 or newer. lynkeus uses only the standard library: the
`dependencies` list in `pyproject.toml` is empty.

### Programs lynkeus runs

| Program | Package (Debian/Ubuntu) | Used for | Tested with |
|---|---|---|---|
| `pdftotext`, `pdftoppm`, `pdfinfo` | `poppler-utils` | text extraction, page rendering, metadata | 25.03 |
| `qpdf` | `qpdf` | normalized hash (stage 1) | 12.2 |
| `magick` | `imagemagick` (version 7) | pixel comparison, change marks and image compression in the report | 7.1.2 |

```
sudo apt install poppler-utils qpdf imagemagick
```

ImageMagick 7 is needed: lynkeus calls the `magick` command, which
ImageMagick 6 doesn't provide. With `--no-visual` and without `-o`,
ImageMagick isn't used at all.

### Additionally, for the examples and tests

| Program | Package (Debian/Ubuntu) | Used for |
|---|---|---|
| `make`, `bash`, `awk`, `sed`, `grep` | `make`, base system | the test suite |
| `uv` | [docs.astral.sh/uv](https://docs.astral.sh/uv/) | runs lynkeus from the checkout |
| `pdflatex` with beamer | `texlive-latex-base`, `texlive-latex-recommended`, `cm-super` | LaTeX examples |
| `typst` 0.13 or newer (tested with 0.15.1) | [typst.app](https://github.com/typst/typst) (e.g. `cargo install typst-cli`) | Typst examples and the stamp overlays |
| typst_toolkit, with its IBM Plex fonts | see below | Typst examples |

```
sudo apt install make texlive-latex-base texlive-latex-recommended cm-super
```

The Typst examples import `@local/typst_toolkit:0.1.1`, which must be
installed as a local Typst package (for example with `utpm prj link` in a
checkout of the toolkit), and its fonts (IBM Plex Sans, Mono and Math,
Lucide) must be installed. See the toolkit's README.

## Usage

```
lynkeus A.pdf B.pdf [options]
```

`python -m lynkeus` works too.

| Option | Default | Meaning |
|---|---|---|
| `-o DIR`, `--out DIR` | | write an HTML report (`DIR/report.html`) with page images |
| `--dpi N` | 60 | render resolution for the visual comparison |
| `--fuzz P` | 10 | per-pixel colour tolerance, in % |
| `--min-pixels N` | 4 | a page counts as visually changed from N differing pixels |
| `--zoom-dpi N` | 120 | resolution of the zoomable images in the report |
| `--colors N` | 64 | palette size of the report images (`0` keeps full colour) |
| `--no-visual` | | skip stage 3 (faster, text only) |
| `-v`, `--verbose` | | show every word-level change, not only the first two per page |

**Exit status**, as with `diff`: `0` when the content is the same (identical
bytes, or only the metadata differs), `1` when it differs, `2` on error.

### The HTML report

With `-o`, lynkeus writes `report.html` and its images to the given folder:

- a header that stays visible while scrolling, with both file names and
  their SHA-1;
- filters by kind of change: text, reordered, visual-only, added, removed,
  and unchanged (off by default);
- for each page, the old page, a diff image and the new page side by side,
  with the changed words highlighted;
- click any image to open a full-screen viewer: both versions side by side,
  zoom (mouse wheel, `+`/`−`, double-click) and pan (drag) kept in sync,
  red marks over the changed areas (`m`), an optional diff pane (`d`), and
  `←`/`→` to move between pages.

When the comparison stops at stage 1, the report shows the verdict and, for
metadata-only changes, a table of the fields that differ.

## Examples and tests

`examples/` contains test documents that each change one thing at a time:

- `latex-article/`, `latex-beamer/`: LaTeX article and beamer slides
- `typst-document/`, `typst-slides/`: Typst document and slides built with
  [typst_toolkit](https://gitlab-research.centralesupelec.fr/thomas.rokicki/typst_toolkit)
  (imported as `@local/typst_toolkit`)
- `stamp/`: a signature, and a filled-in form, pasted onto an existing PDF
  with a transparent Typst overlay and `qpdf --overlay`

Each document is a single source with variants chosen at build time: `base`,
`meta` (same content, different timestamp), `text`, `addpage`, `rmpage`,
`addimg` and `chgimg`.

```
make            # build every example PDF into build/
make -j8 test   # build, then run the checks in examples/tests.tsv
make retest     # run every check again
make clean      # remove build/
```

Each line of `examples/tests.tsv` names two PDFs, the expected exit code, and
strings lynkeus's output must (or, with a `!` prefix, must not) contain.
`make test` writes an HTML report for every check and an index at
`build/reports/index.html`, with each check's status and verdict.

The checks run lynkeus from the checkout with `uv run lynkeus`. To test
another command instead, for example an installed one, set `LYNKEUS`:
`make test LYNKEUS=lynkeus`.

## Known limitations

- **Page numbers.** After a page is added or removed, every page whose number
  or page total changed shows a small text change (`+1/−1 words`).
- **Very small glyphs.** At the default 60 dpi, a change in a tiny footer
  (for example a page total going from "1/6" to "1/7") can touch fewer
  pixels than the threshold. The text stage still reports it.
- **Text extraction.** If the PDF producer changes how it encodes text,
  the text stage can report changes that aren't visible, for example an
  emoji drawn as an image instead of a glyph, or math extracted in a
  different order. Check the visual stage for those pages.
