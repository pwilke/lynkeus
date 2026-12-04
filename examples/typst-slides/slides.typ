// One source, several variants. Build with
//   typst compile --input variant=text slides.typ
// Variants: base, text, addpage, rmpage, addimg, chgimg
// Uses only the public polylux package and Typst's built-in fonts.
#import "@preview/polylux:0.4.0": *

#let variant = sys.inputs.at("variant", default: "base")
#let accent = rgb("#3b6fb6")

#set page(
  paper: "presentation-16-9",
  margin: (x: 2cm, top: 1.6cm, bottom: 1.4cm),
  footer: context [
    #set text(size: 11pt, fill: gray)
    Campus Energy Study #h(1fr) #toolbox.slide-number / #toolbox.last-slide-number
  ],
)
#set text(size: 22pt)
#show heading: set text(fill: accent)

#slide[
  #set align(center + horizon)
  #text(size: 40pt, weight: "bold", fill: accent)[Campus Energy Study]

  Preliminary results

  #text(size: 18pt)[Example Lab · January 2026]
]

#slide[
  = Context

  #if variant == "text" [
    - Five-week study in spring, two sites
  ] else [
    - Three-week study in winter
  ]
  - Library, lecture hall, sports centre
  - Meters read every fifteen minutes
]

#slide[
  = Daily consumption

  #align(center, image(
    if variant == "chgimg" { "../assets/figure-b.png" } else { "../assets/figure-a.png" },
    height: 70%))
]

#if variant != "rmpage" {
  slide[
    = Method

    + Clean the raw readings
    + Align them with the booking calendar
    + Compare expected and measured use
  ]
}

#if variant == "addpage" {
  slide[
    = Additional measurements

    - Second campaign during the exam period
    - Night-time consumption up by a third
  ]
}

#slide[
  = Results

  #toolbox.side-by-side[
    - Sports centre: largest gap
    - Ventilation runs outside opening hours
  ][
    #if variant == "addimg" { image("../assets/figure-c.png", width: 90%) }
  ]
]

#slide[
  = Conclusion

  #block(fill: accent.lighten(85%), inset: 12pt, radius: 4pt)[
    Scheduling ventilation on the booking calendar would save about twelve
    percent of the yearly consumption.
  ]
]
