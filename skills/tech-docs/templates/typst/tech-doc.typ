// Thin Typst template for Chinese technical documents.
// Tested with Typst 0.15.1 and codly 2.0.0.
// Fonts: Times New Roman for Latin/digits, Songti SC for Chinese (fallback Noto Serif CJK SC).
// Headings are black; body paragraphs use a 2em first-line indent; heading spacing is uniform per level.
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
#let doc-font = ("Times New Roman", "Songti SC", "Noto Serif CJK SC", "Noto Serif")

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
    font: doc-font,
    size: 10.5pt,
    lang: "zh",
    region: "cn",
    fill: ink,
  )
  set par(leading: 0.95em, spacing: 1.05em, first-line-indent: (amount: 2em, all: true))
  set heading(numbering: "1.1")
  show heading.where(level: 1): set text(
    font: doc-font,
    size: 16pt,
    weight: "bold",
    fill: ink,
  )
  show heading.where(level: 2): set text(
    font: doc-font,
    size: 13pt,
    weight: "bold",
    fill: ink,
  )
  show heading.where(level: 3): set text(
    font: doc-font,
    size: 11pt,
    weight: "bold",
    fill: ink,
  )
  show heading: set block(above: 1.8em, below: 1.0em)
  show heading.where(level: 1): set block(above: 2.0em, below: 1.1em)
  show heading.where(level: 2): set block(above: 1.7em, below: 0.95em)
  show heading.where(level: 3): set block(above: 1.5em, below: 0.85em)
  set figure(gap: 0.85em)
  show figure: set block(above: 1.1em, below: 1.1em)
  show figure.caption: set text(size: 9pt, fill: muted)
  show figure.caption: set par(first-line-indent: 0pt, justify: false)
  show table.cell: set par(first-line-indent: 0pt)
  show list: set par(first-line-indent: 0pt)
  show enum: set par(first-line-indent: 0pt)
  show figure.where(kind: table): set figure.caption(position: top)
  // Booktabs-style tables: no vertical rules, accent top/bottom rules, tinted header, soft zebra rows.
  show table: set text(size: 9.2pt)
  show table: it => block(
    width: 100%,
    stroke: (top: 1.4pt + accent, bottom: 1.4pt + accent),
    inset: (top: 3pt, bottom: 3pt),
    it,
  )
  show table.cell.where(y: 0): set table.cell(stroke: (bottom: 0.8pt + accent), fill: rgb("#eef2ff"))
  show table.cell.where(y: 0): set text(weight: "bold")
  set table(stroke: none, inset: (x: 8pt, y: 6.5pt), fill: (x, y) => if y > 0 and calc.even(y) { rgb("#f8fafc") } else { white })
  show raw.where(block: true): codly.new
  show raw.where(block: false): set text(font: doc-font)
  align(center)[
    #text(
      font: doc-font,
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
