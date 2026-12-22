// Shared visual style for Typst diagrams in tech-docs.
// Import after tech-doc.typ:
//   #import "diagram-style.typ": *
//
// Palette, card nodes, flow diagrams, and chart wrappers keep every figure
// in a document visually consistent. Tested with Fletcher 0.6.0 and Lilaq 0.6.0.

#import "@preview/fletcher:0.6.0" as fletcher
#import "@preview/lilaq:0.6.0" as lq

#let palette = (
  ink: rgb("#0f172a"),
  muted: rgb("#475569"),
  faint: rgb("#94a3b8"),
  rule: rgb("#e2e8f0"),
  blue: rgb("#2563eb"),
  blue-soft: rgb("#eff6ff"),
  blue-border: rgb("#93c5fd"),
  amber: rgb("#b45309"),
  amber-soft: rgb("#fffbeb"),
  amber-border: rgb("#fcd34d"),
  teal: rgb("#0f766e"),
  teal-soft: rgb("#f0fdfa"),
  teal-border: rgb("#5eead4"),
  slate: rgb("#64748b"),
  slate-soft: rgb("#f8fafc"),
  slate-border: rgb("#cbd5e1"),
)

#let sans = ("Noto Sans CJK SC", "Noto Sans")
#let series = (palette.blue, palette.teal, palette.amber, palette.slate)

#let tones = (
  blue: (fill: palette.blue-soft, stroke: palette.blue-border, ink: palette.blue),
  teal: (fill: palette.teal-soft, stroke: palette.teal-border, ink: palette.teal),
  amber: (fill: palette.amber-soft, stroke: palette.amber-border, ink: palette.amber),
  slate: (fill: palette.slate-soft, stroke: palette.slate-border, ink: palette.muted),
)

// Content for a node card. Use `title` for a bold heading and optional `subtitle`.
#let diagram-card(body, tone: "blue", title: none, subtitle: none) = {
  let t = tones.at(tone)
  set text(font: sans, size: 9pt, fill: palette.ink)
  if title == none {
    align(center, text(weight: "medium", body))
  } else {
    align(center, {
      text(weight: "bold", size: 9.5pt, fill: t.ink, title)
      if subtitle != none {
        linebreak()
        text(size: 8pt, fill: palette.muted, subtitle)
      }
    })
  }
}

// Styled Fletcher node. `tone` selects a semantic palette pair.
#let dnode(pos, body, tone: "blue", title: none, subtitle: none, ..args) = fletcher.node(
  pos,
  diagram-card(body, tone: tone, title: title, subtitle: subtitle),
  fill: tones.at(tone).fill,
  stroke: 0.8pt + tones.at(tone).stroke,
  corner-radius: 6pt,
  inset: 8pt,
  ..args,
)

// Styled Fletcher edge; pass marks such as "-|>" or "<->".
#let dedge(..args) = fletcher.edge(stroke: 1.1pt + palette.muted, ..args)

// Fletcher diagram with consistent spacing and edge styling.
#let flow(..args, spacing: 2.2em) = fletcher.diagram(
  spacing: spacing,
  edge-stroke: 1.1pt + palette.muted,
  edge-corner-radius: 6pt,
  mark-scale: 0.85,
  ..args,
)

// Lilaq diagram with clean axes, soft horizontal grid, sans labels, and
// a quiet top-left legend. Pass plots, axes, and labels as usual.
#let chart(..args, width: 15.5cm, height: 5.6cm) = {
  set text(font: sans, size: 8.5pt, fill: palette.muted)
  show: lq.set-spine(stroke: none)
  show: lq.set-tick(inset: 0pt, outset: 0pt)
  show: lq.set-grid(stroke: 0.5pt + palette.rule, stroke-sub: none)
  show: lq.set-legend(
    position: top + left,
    fill: white,
    stroke: none,
    inset: 0.15em,
    radius: 2pt,
  )
  lq.diagram(width: width, height: height, fill: white, ..args)
}
