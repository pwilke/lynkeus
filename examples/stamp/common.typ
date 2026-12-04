// Shared pieces of the stamp overlays. Coordinates are in points from the
// top-left corner of the A4 page, measured on build/latex-article/base.pdf
// with `pdftotext -bbox`.

// A transparent A4 page: only what is placed on it shows once qpdf lays it
// over the target page.
#let overlay-page = (paper: "a4", margin: 0pt, fill: none)

#let ink = rgb("#1a2b6d")

// signature above the "Signature: ____" line of the last page
#let signature = place(top + left, dx: 125pt, dy: 172pt,
  image("../assets/signature.png", width: 130pt))

// handwritten-looking text whose baseline sits at (x, y)
#let write(x, y, body) = place(top + left, dx: x, dy: y - 10pt,
  text(fill: ink, size: 12pt, style: "italic", body))
