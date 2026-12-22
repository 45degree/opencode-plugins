// Thin Typst template for Chinese technical documents.
// Tested with Typst 0.15.1, Noto Serif/Sans CJK SC, and codly 2.0.0.
//
// Usage:
//   #import "tech-doc.typ": *
//   #show: tech-doc.with(title: "Title", subtitle: "Status and date", header: "Short header")
//
// Wrap diagrams and tables in `figure` and provide caption, label, and alt text.
// Optional diagram helpers live in `diagram-style.typ`.

#import "@preview/codly:2.0.0" as codly

#let accent = rgb("#1d4ed8")
#let ink = rgb("#111827")
#let muted = rgb("#4b5563")
#let rule-color = rgb("#d1d5db")

// Main document wrapper: page geometry, CJK fonts, headings, captions, and code blocks.
#let tech-doc(title: "", subtitle: "", header: "", body) = {
  set document(title: title)
  set page(
    paper: "a4",
    margin: (x: 2.2cm, top: 2.5cm, bottom: 2.2cm),
    header: context {
      set text(size: 8.5pt, fill: muted)
      grid(
        columns: (1fr, auto),
        align(left, header),
        align(right)[#counter(page).display()],
      )
      v(-0.55em)
      line(length: 100%, stroke: 0.4pt + rule-color)
    },
  )
  set text(
    font: ("Noto Serif CJK SC", "Noto Serif"),
    size: 10.5pt,
    lang: "zh",
    region: "cn",
    fill: ink,
  )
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
  show heading.where(level: 3): set text(
    font: ("Noto Sans CJK SC", "Noto Sans"),
    size: 10.5pt,
    weight: "bold",
    fill: ink,
  )
  show heading: set block(above: 1.4em, below: 0.65em)
  set table(stroke: 0.4pt + rule-color)
  set figure(gap: 0.85em)
  show figure: set block(above: 1.1em, below: 1.1em)
  show figure.caption: set text(font: ("Noto Sans CJK SC", "Noto Sans"), size: 8.5pt, fill: muted)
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
    #if subtitle != "" {
      v(0.35em)
      text(size: 10pt, fill: muted, subtitle)
    }
  ]
  v(1.1em)
  body
}

// Table header cell with a subtle fill and bold label.
#let hcell(body) = table.cell(fill: rgb("#eef2ff"), text(weight: "bold", body))

// Highlighted block for decision summaries or key caveats.
#let callout(body) = block(
  width: 100%,
  fill: rgb("#eff6ff"),
  stroke: (left: 2.5pt + accent),
  inset: (x: 12pt, y: 10pt),
  radius: 2pt,
  body,
)

// Table of contents with configurable depth.
#let toc(title: [目录], depth: 2) = outline(title: title, depth: depth, indent: 1.4em)
