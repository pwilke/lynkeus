// One source, several variants. Build with
//   typst compile --input variant=text document.typ
// Variants: base, text, addpage, rmpage, addimg, chgimg
// Plain Typst: no package, built-in fonts only.

#let variant = sys.inputs.at("variant", default: "base")
#let accent = rgb("#3b6fb6")

#set document(title: "Field Study on Campus Energy Use", author: "Example Lab")
#set page(
  paper: "a4",
  margin: 2.5cm,
  header: context if here().page() > 1 [
    #set text(size: 9pt, fill: gray)
    Field Study on Campus Energy Use #h(1fr) Example Lab
  ],
  footer: context [
    #set text(size: 9pt, fill: gray)
    #h(1fr) #counter(page).display() / #counter(page).final().first() #h(1fr)
  ],
)
#set text(size: 11pt)
#set heading(numbering: "1.")
#show heading: set text(fill: accent)

// a highlighted box, for questions and notes
#let note(title, body) = block(width: 100%, inset: 10pt, radius: 3pt,
  stroke: (left: 3pt + accent), fill: accent.lighten(90%))[*#title.* #body]

// ---- page 1
#align(center)[
  #text(size: 20pt, weight: "bold")[Field Study on Campus Energy Use]

  Example Lab · January 2026
]

#heading(numbering: none)[Introduction]

This tutorial uses measurements from a field study on three campus buildings.
It is a test document for `lynkeus`: every variant changes exactly one thing.

#note("Gap")[The difference between the expected consumption, computed from
  occupancy, and the measured consumption.]

#pagebreak()

// ---- page 2: context, with a figure
= Context

#if variant == "text" [
  The study ran for five weeks in spring, on two sites, and covered the
  library, the main lecture hall, and the sports centre.
] else [
  The study ran for three weeks in winter and covered the library, the main
  lecture hall, and the sports centre.
]

#figure(
  image(if variant == "chgimg" { "../assets/figure-b.png" } else { "../assets/figure-a.png" },
    width: 70%),
  caption: [Daily consumption per building.],
)

#note("Question")[Which building consumes the most per square metre?]

#pagebreak()

// ---- page 3: method (removed in "rmpage")
#if variant != "rmpage" [
  = Method

  + Clean the raw meter readings.
  + Align the readings with the booking calendar.
  + Compute the gap between expected and measured use per hour.

  #note("Question")[Why align the readings with the booking calendar?]

  #pagebreak()
]

// ---- inserted page in "addpage"
#if variant == "addpage" [
  = Additional measurements

  A second campaign was run during the exam period, when the library stays
  open at night. Night-time consumption rose by a third.

  #pagebreak()
]

// ---- page 4: results (an image is added in "addimg")
= Results

The sports centre showed the largest gap, because its ventilation runs at
full speed outside opening hours.

#if variant == "addimg" {
  figure(image("../assets/figure-c.png", width: 45%),
    caption: [Share of consumption outside opening hours.])
}

#note("Conclusion")[Scheduling the ventilation on the booking calendar would
  save about twelve percent of the yearly consumption.]
