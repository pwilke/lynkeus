// Overlay that fills in the form: page 1 gets a name, a date and a tick in
// the consent box, page 2 (laid over the last page) gets the signature.
#import "common.typ": *
#set page(..overlay-page)

// page 1: the fields
#write(108pt, 333pt)[Jane Doe]
#write(104pt, 363pt)[04/12/2026]
// tick drawn in the box before "I agree"
#place(top + left, dx: 71pt, dy: 386pt,
  curve(stroke: 1.6pt + ink,
    curve.move((1pt, 5pt)), curve.line((4pt, 9pt)), curve.line((11pt, -2pt))))

#pagebreak()

// page 2: the signature
#signature
