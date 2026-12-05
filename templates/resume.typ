// One-page, single-column, ATS-friendly resume (inspired by "Jake's Resume").
// Data comes from a tailored.json passed as a string: sys.inputs.data.
// Rendered by jobpilot/resume/render.py. Everything is real, selectable text.

#let data = json(bytes(sys.inputs.at("data", default: "{}")))
#let paper = sys.inputs.at("paper", default: "a4")
#let b = data.basics

#set document(title: b.name + " - Resume", author: b.name)
#set page(paper: paper, margin: (x: 0.5in, y: 0.45in))
#set text(font: "New Computer Modern", size: 10.5pt, lang: "en")
#set par(justify: false, leading: 0.55em, spacing: 0.55em)
#set list(indent: 6pt, body-indent: 5pt, spacing: 0.4em, marker: [•])
#show link: underline

// ---- helpers -------------------------------------------------------------

#let get(d, key) = d.at(key, default: none)

#let months = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")

// "2025-10" -> "Oct 2025", "2028" -> "2028", "Present" -> "Present"
#let fmt-date(d) = {
  if d == none { return none }
  let parts = d.split("-")
  if parts.len() == 2 { months.at(int(parts.at(1)) - 1) + " " + parts.at(0) } else { d }
}

#let date-span(start, end) = {
  let s = fmt-date(start)
  let e = fmt-date(end)
  if s != none and e != none and s != e { s + " – " + e }
  else if e != none { e }
  else if s != none { s + " – Present" }
  else { "" }
}

#let href(u) = if u.starts-with("http") or u.starts-with("mailto:") { u } else { "https://" + u }

#let section(title) = block(
  above: 12pt, below: 6pt, width: 100%,
  stroke: (bottom: 0.6pt), inset: (bottom: 2pt),
  text(size: 11.5pt, weight: "bold", tracking: 0.4pt, upper(title)),
)

#let row(left, right) = block(above: 0pt, below: 4pt, width: 100%)[#left #h(1fr) #right]

#let bullet-list(items) = if items.len() > 0 {
  block(above: 2pt, below: 6pt, list(..items.map(it => it.text)))
}

// Projects show title | stack | link; experience and leadership show title -- org.
#let entry(e, show-org: true) = {
  let head = text(weight: "bold", e.title)
  if show-org and get(e, "org") != none { head += [ -- #e.org] }
  let stack = get(e, "stack")
  if stack != none and stack.len() > 0 { head += [ | #emph(stack.join(", "))] }
  if get(e, "link") != none {
    let label = if e.link.contains("github.com") { "GitHub" } else { "Link" }
    head += [ | #link(href(e.link), label)]
  }
  row(head, date-span(get(e, "start"), get(e, "end")))
  bullet-list(e.bullets)
}

// ---- header --------------------------------------------------------------

#align(center)[
  #text(size: 20pt, weight: "bold", b.name)
  #v(-4pt)
  #set text(size: 10pt)
  #{
    let items = ()
    if get(b, "phone") != none { items.push(b.phone) }
    items.push(link("mailto:" + b.email, b.email))
    if get(b, "location") != none { items.push(b.location) }
    for l in b.at("links", default: ()) { items.push(link(href(l.url), l.label)) }
    items.join(" | ")
  }
]

// ---- sections ------------------------------------------------------------

#if data.education.len() > 0 {
  section("Education")
  for ed in data.education {
    row(text(weight: "bold", ed.school), get(ed, "location"))
    let degree = emph(ed.degree)
    if get(ed, "score") != none { degree += [, #ed.score] }
    row(degree, date-span(get(ed, "start"), get(ed, "end")))
    v(2pt)
  }
}

#if data.experience.len() > 0 {
  section("Experience")
  for e in data.experience { entry(e) }
}

#if data.projects.len() > 0 {
  section("Projects")
  for e in data.projects { entry(e, show-org: false) }
}

#{
  let s = data.skills
  let groups = (
    ("Languages", s.languages),
    ("Frameworks", s.frameworks),
    ("Databases", s.databases),
    ("Developer Tools", s.tools),
    ("Concepts", s.concepts),
    ("Coursework", s.coursework),
  ).filter(g => g.at(1).len() > 0)
  if groups.len() > 0 {
    section("Technical Skills")
    for g in groups {
      block(above: 0pt, below: 3pt)[#text(weight: "bold", g.at(0)): #g.at(1).join(", ")]
    }
  }
}

#if data.achievements.len() > 0 {
  section("Achievements")
  bullet-list(data.achievements)
}

#if data.leadership.len() > 0 {
  section("Leadership & Volunteering")
  for e in data.leadership { entry(e) }
}

#if data.certifications.len() > 0 {
  section("Certifications")
  for c in data.certifications {
    let left = text(weight: "bold", c.name)
    if get(c, "issuer") != none { left += [ -- #c.issuer] }
    if get(c, "link") != none { left += [ | #link(href(c.link))[Certificate]] }
    row(left, fmt-date(get(c, "date")))
  }
}
