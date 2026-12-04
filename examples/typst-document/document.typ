// One source, several variants. Build with
//   typst compile --input variant=text document.typ
// Variants: base, text, addpage, rmpage, addimg, chgimg
#import "@local/typst_toolkit:0.1.1": cs-doc, question, correction, notebox, definitionbox

#let variant = sys.inputs.at("variant", default: "base")

#show: cs-doc.with(
  module: "Energy and Buildings",
  title: "Field Study on Campus Energy Use",
  author: "Example Lab",
  cursus: "2A",
  doc-type: "TD",
  date: "January 2026",
  version: 1,
  bananote: false,
  print: false,
  show-correction: true,
)

// ---- page 1
#heading(numbering: none, level: 1)[Introduction]

This tutorial uses measurements from a field study on three campus buildings.
It is a test document for `lynkeus`: every variant changes exactly one thing.

#definitionbox(title: "Gap")[The difference between the expected consumption,
  computed from occupancy, and the measured consumption.]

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

#question[Which building consumes the most per square metre?]
#correction[The sports centre.]

#pagebreak()

// ---- page 3: method (removed in "rmpage")
#if variant != "rmpage" [
  = Method

  + Clean the raw meter readings.
  + Align the readings with the booking calendar.
  + Compute the gap between expected and measured use per hour.

  #question[Why align the readings with the booking calendar?]
  #correction[To compute the expected consumption from occupancy.]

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

#notebox[Scheduling the ventilation on the booking calendar would save about
  twelve percent of the yearly consumption.]
