// One source, several variants. Build with
//   typst compile --input variant=text slides.typ
// Variants: base, text, addpage, rmpage, addimg, chgimg
#import "@local/typst_toolkit:0.1.1": cs-slide
#import cs-slide: *

#let variant = sys.inputs.at("variant", default: "base")

#show: setup

#title-slide(
  title: [Campus Energy Study],
  subtitle: [Preliminary results],
  author: [Example Lab],
  date: [January 2026],
)

#make-section("Study")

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
    height: 75%))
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

    #notebox[Second campaign during the exam period: night-time consumption
      up by a third.]
  ]
}

#slide[
  = Results

  #grid(columns: (1fr, 1fr), gutter: 1em,
    [
      - Sports centre: largest gap
      - Ventilation runs outside opening hours
    ],
    if variant == "addimg" { image("../assets/figure-c.png", width: 90%) },
  )
]

#slide[
  = Conclusion

  #importantbox[Scheduling ventilation on the booking calendar would save
    about twelve percent of the yearly consumption.]
]
