// CVlocal - Template Typst ATS-friendly (mono-colonne, blocs dynamiques, 0 donnée personnelle)
#let data_path = sys.inputs.at("data", default: "/_preview.json")
#let cv = json(data_path)

#let lang = cv.at("lang", default: "fr")
#let accent = rgb(cv.at("accent_color", default: "#1b4965"))
#let muted = rgb(cv.at("muted_color", default: "#4b5563"))
#let body_color = rgb(cv.at("text_color", default: "#1f2937"))
#let base_size = float(cv.at("font_size", default: 9.0)) * 1pt
#let margin_v = float(cv.at("margin_v", default: 0.95)) * 1cm
#let margin_h = float(cv.at("margin_h", default: 1.25)) * 1cm

#let header = cv.at("header", default: (:))
#let name_txt = header.at("name", default: "").trim()
#let title_txt = header.at("title", default: "").trim()
#let contact_items = header.at("contact", default: ()).filter(x => x.trim() != "")
#let meta_items = header.at("meta", default: ()).filter(x => x.trim() != "")
#let summary_txt = header.at("summary", default: "").trim()
#let show_photo = header.at("show_photo", default: false)
#let photo_path = header.at("photo", default: "").trim()

#set document(
  title: if name_txt != "" { name_txt + if title_txt != "" { " - " + title_txt } else { "" } } else { "CV" },
  author: name_txt,
)

#set page(
  paper: "a4",
  margin: (top: margin_v, bottom: margin_v, left: margin_h, right: margin_h),
)

#set text(
  font: ("Open Sans", "Calibri", "Arial", "Liberation Sans", "DejaVu Sans"),
  size: base_size,
  fill: body_color,
  lang: lang,
)

#set par(
  leading: 0.46em,
  justify: false,
)

#let section_title(title) = {
  v(0.45em)
  text(
    size: base_size + 1.1pt,
    weight: "bold",
    fill: accent,
    tracking: 0.04em,
    title,
  )
  v(-0.5em)
  line(length: 100%, stroke: 0.75pt + accent.lighten(45%))
  v(0.2em)
}

// --- HEADER (FIXE) ---
#let has_header_content = (
  name_txt != "" or title_txt != "" or contact_items.len() > 0 or meta_items.len() > 0
)

#let header_text = [
  #if name_txt != "" [
    #text(size: 18pt, weight: "bold", fill: rgb("#111827"), name_txt)
    #linebreak()
  ]
  #if title_txt != "" [
    #v(0.1em)
    #text(size: 11.5pt, weight: "semibold", fill: accent, title_txt)
    #v(0.2em)
  ]
  #if contact_items.len() > 0 [
    #text(size: base_size - 0.3pt, fill: muted, contact_items.join("  |  "))
    #linebreak()
  ]
  #if meta_items.len() > 0 [
    #text(size: base_size - 0.5pt, weight: "medium", fill: muted, meta_items.join("  |  "))
  ]
]

#if has_header_content [
  #if show_photo and photo_path != "" [
    #grid(
      columns: (1fr, auto),
      gutter: 12pt,
      align: (left + horizon, right + horizon),
      header_text,
      box(
        width: 2.35cm,
        height: 2.35cm,
        radius: 50%,
        clip: true,
        stroke: 1.2pt + accent.lighten(35%),
        image(photo_path, width: 100%, height: 100%, fit: "cover"),
      )
    )
  ] else [
    #block(width: 100%)[#header_text]
  ]
] else if show_photo and photo_path != "" [
  #align(right)[
    #box(
      width: 2.35cm,
      height: 2.35cm,
      radius: 50%,
      clip: true,
      stroke: 1.2pt + accent.lighten(35%),
      image(photo_path, width: 100%, height: 100%, fit: "cover"),
    )
  ]
]

#if summary_txt != "" [
  #v(0.35em)
  #text(size: base_size, fill: body_color, summary_txt)
]

// --- BLOCS DYNAMIQUES ---
#let blocks = cv.at("blocks", default: ())
#for blk in blocks [
  #let b_title = blk.at("title", default: "").trim()
  #let b_type = blk.at("type", default: "entries")

  #if b_type == "text" [
    #let content = blk.at("content", default: "").trim()
    #if b_title != "" and content != "" [
      #section_title(b_title)
      #text(size: base_size, fill: body_color, content)
    ]
  ] else if b_type == "list" [
    #let items = blk.at("items", default: ()).filter(x => str(x).trim() != "")
    #if b_title != "" and items.len() > 0 [
      #section_title(b_title)
      #for item in items [
        #box(width: 100%, inset: (left: 0.25em))[
          #grid(
            columns: (0.7em, 1fr),
            [•],
            [#str(item).trim()]
          )
        ]
        #v(-0.15em)
      ]
    ]
  ] else if b_type == "key_values" [
    #let items = blk.at("items", default: ()).filter(x => (
      x.at("label", default: "").trim() != "" or x.at("value", default: "").trim() != ""
    ))
    #if b_title != "" and items.len() > 0 [
      #section_title(b_title)
      #for (idx, kv) in items.enumerate() [
        #let lbl = kv.at("label", default: "").trim()
        #let val = kv.at("value", default: "").trim()
        #if lbl != "" [
          #text(weight: "semibold", fill: rgb("#111827"), lbl + " : ")
        ]#val
        #if idx < items.len() - 1 { v(0.18em) }
      ]
    ]
  ] else [
    // type == "entries"
    #let items = blk.at("items", default: ()).filter(x => (
      x.at("title", default: "").trim() != "" or
      x.at("subtitle", default: "").trim() != "" or
      x.at("bullets", default: ()).len() > 0
    ))
    #if b_title != "" and items.len() > 0 [
      #section_title(b_title)
      #for (idx, ent) in items.enumerate() [
        #if idx > 0 { v(0.4em) }
        #let e_title = ent.at("title", default: "").trim()
        #let e_sub = ent.at("subtitle", default: "").trim()
        #let e_loc = ent.at("location", default: "").trim()
        #let e_tag = ent.at("tag", default: "").trim()
        #let e_dates = ent.at("dates", default: "").trim()
        #let e_ctx = ent.at("context", default: "").trim()

        #block(breakable: false)[
          #grid(
            columns: (1fr, auto),
            align: (left, right),
            [
              #if e_title != "" [
                #text(weight: "bold", size: base_size + 0.4pt, fill: rgb("#111827"), e_title)
              ]
              #if e_sub != "" [
                #if e_title != "" [ — ]
                #text(weight: "bold", size: base_size + 0.4pt, fill: accent, e_sub)
              ]
            ],
            [
              #if e_dates != "" [
                #text(size: base_size - 0.3pt, weight: "medium", fill: muted, e_dates)
              ]
            ]
          )
          #let sub_parts = ()
          #if e_loc != "" { sub_parts.push(e_loc) }
          #if e_tag != "" { sub_parts.push(e_tag) }
          #if sub_parts.len() > 0 [
            #v(-0.2em)
            #text(size: base_size - 0.5pt, fill: muted, sub_parts.join(" · "))
          ]
          #if e_ctx != "" [
            #v(0.05em)
            #text(size: base_size - 0.4pt, style: "italic", fill: muted, e_ctx)
          ]
        ]
        #let bullets = ent.at("bullets", default: ()).filter(b => (
          b.at("lead", default: "").trim() != "" or b.at("text", default: "").trim() != ""
        ))
        #if bullets.len() > 0 [
          #v(0.12em)
          #for b in bullets [
            #let lead = b.at("lead", default: "").trim()
            #let body = b.at("text", default: "").trim()
            #box(width: 100%, inset: (left: 0.3em))[
              #grid(
                columns: (0.7em, 1fr),
                [•],
                [
                  #if lead != "" [
                    #text(weight: "semibold", fill: rgb("#111827"), lead + " : ")
                  ]#body
                ]
              )
            ]
            #v(-0.15em)
          ]
        ]
      ]
    ]
  ]
]
