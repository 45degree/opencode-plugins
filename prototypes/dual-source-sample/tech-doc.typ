// PROTOTYPE ONLY: thin Typst template candidate for technical selection reports.
#import "@preview/codly:2.0.0" as codly

#let accent = rgb("#1d4ed8")
#let ink = rgb("#111827")
#let muted = rgb("#4b5563")
#let subtle = rgb("#f3f4f6")

#let tech-doc(title: "", subtitle: "", body) = {
  set document(title: title)
  set page(
    paper: "a4",
    margin: (x: 2.2cm, top: 2.5cm, bottom: 2.2cm),
    header: context {
      set text(size: 8.5pt, fill: muted)
      grid(
        columns: (1fr, auto),
        align(left)[45degree/skills · 技术文档样张 · 示例数据],
        align(right)[#counter(page).display()],
      )
      v(-0.55em)
      line(length: 100%, stroke: 0.4pt + rgb("#d1d5db"))
    },
  )
  set text(font: ("Noto Serif CJK SC", "Noto Serif"), size: 10.5pt, lang: "zh", region: "cn", fill: ink)
  set par(leading: 0.85em, spacing: 1.05em)
  set heading(numbering: "1.1")
  show heading.where(level: 1): set text(
    font: ("Noto Sans CJK SC", "Noto Sans"),
    size: 16pt,
    weight: "bold",
    fill: accent,
  )
  show heading.where(level: 2): set text(
    font: ("Noto Sans CJK SC", "Noto Sans"),
    size: 12pt,
    weight: "bold",
    fill: ink,
  )
  show heading: set block(above: 1.4em, below: 0.65em)
  set figure(gap: 0.9em)
  show figure.caption: set text(size: 9pt, fill: muted)
  show figure.where(kind: table): set figure.caption(position: top)
  show raw.where(block: true): codly.new

  align(center)[
    #text(
      font: ("Noto Sans CJK SC", "Noto Sans"),
      size: 22pt,
      weight: "bold",
      fill: ink,
      title,
    )
    #v(0.35em)
    #text(size: 10pt, fill: muted, subtitle)
  ]
  v(1.1em)
  body
}

#let hcell(body) = table.cell(fill: rgb("#eef2ff"), text(weight: "bold", body))
#let callout(body) = block(
  width: 100%,
  fill: rgb("#eff6ff"),
  stroke: (left: 2.5pt + accent),
  inset: (x: 12pt, y: 10pt),
  radius: 2pt,
  body,
)
