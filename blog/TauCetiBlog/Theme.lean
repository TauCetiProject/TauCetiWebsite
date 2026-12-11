import VersoBlog

/-!
# The site's theme for the blog

The page shell (head, top bar, footer) is not written here. `scripts/build_site.py --blog-shell`
renders it from `src/layout.html` and `src/header.html`, exactly as for every other page, with the
placeholders `{{title}}`, `{{description}}`, `{{page}}`, `{{root}}`, `{{verso_head}}` and
`{{content}}` left in, and `generate-blog --shell FILE` reads it. So the blog cannot drift from the
rest of the site; this file only lays out the news index, the posts and their cards.
-/

open Verso Genre Blog
open Verso Doc Output Html
open Lean (Html)
open Template Theme

namespace TauCetiBlog

/-- The site's page shell, with its placeholders, split around the places Verso fills in. -/
structure Shell where
  /-- Up to Verso's own `<head>` additions. -/
  head : String
  /-- From there up to the page content. -/
  top : String
  /-- After the page content. -/
  bottom : String
deriving Inhabited

/-- Split the shell at `{{verso_head}}` and `{{content}}`. -/
def Shell.parse (template : String) : Except String Shell := do
  let template := (template.dropPrefix "<!doctype html>").toString.trimAsciiStart.toString
  match template.splitOn "{{verso_head}}" with
  | [head, rest] =>
    match rest.splitOn "{{content}}" with
    | [top, bottom] => pure { head, top, bottom }
    | _ => throw "the blog shell must contain {{content}} exactly once, after {{verso_head}}"
  | _ => throw "the blog shell must contain {{verso_head}} exactly once"

def monthName : Nat → String
  | 1 => "January" | 2 => "February" | 3 => "March" | 4 => "April" | 5 => "May"
  | 6 => "June" | 7 => "July" | 8 => "August" | 9 => "September" | 10 => "October"
  | 11 => "November" | _ => "December"

/-- `28 October 2026`, as the rest of the site writes dates. -/
def longDate (d : Date) : String := s!"{d.day} {monthName d.month} {d.year}"

/-- Escape text for HTML. -/
def escape (s : String) : String :=
  s.replace "&" "&amp;" |>.replace "<" "&lt;" |>.replace ">" "&gt;" |>.replace "\"" "&quot;"

/-- A post's authors and date, under its title and on its card. -/
def byline (md : Post.PartMetadata) : Html :=
  let who := " and ".intercalate md.authors
  let lead : String := if who.isEmpty then "" else who ++ " · "
  html%{<p class="byline">{lead}<time datetime={md.date.toIso8601String}>{longDate md.date}</time></p>}

/-- `../` once per directory between the page and the site root. -/
def rootFor (path : Array String) : String := String.join (List.replicate path.size "../")

/--
Verso's `builtinHeader` without its `<base href>`, which would send the page's own `#` links (the
site's skip link among them) to the site root. Its files are linked through `root` instead.
-/
def versoHead (root : String) : TemplateM Html := do
  let mut out : Html := html%{<style>{Verso.Output.Html.«verso-vars.css»}</style>}
  for style in (← read).builtInStyles do
    out := out ++ html%{<style>{"\n"}{Html.raw style}{"\n"}</style>{"\n"}}
  for script in (← read).builtInScripts do
    out := out ++ html%{<script>{"\n"}{Html.raw script}{"\n"}</script>{"\n"}}
  for js in (← read).jsFiles do
    out := out ++ html%{<script src={s!"{root}-verso-data/{js}"}></script>}
  for css in (← read).cssFiles do
    out := out ++ html%{<link rel="stylesheet" href={s!"{root}-verso-data/{css}"}/>}
  out := out ++ html%{
    <link rel="stylesheet" href={s!"{root}-verso-data/katex/katex.css"}/>
    <script defer="defer" src={s!"{root}-verso-data/katex/katex.js"}></script>
    <script defer="defer" src={s!"{root}-verso-data/katex/math.js"}></script>
  }
  for style in (← get).headerCss do
    out := out ++ html%{<style>{"\n"}{Html.raw style}{"\n"}</style>{"\n"}}
  for script in (← get).headerJs do
    out := out ++ html%{<script>{"\n"}{Html.raw script}{"\n"}</script>{"\n"}}
  return out

/--
The theme. `descriptions` gives each post's one-line description, by title, for its card on the
news index and its `<meta name="description">`.
-/
def theme (shell : Shell) (descriptions : List (String × String)) : Theme := { Theme.default with
  primaryTemplate := do
    let path ← currentPath
    let title ← param (α := String) "title"
    let posts ← param? (α := Html) "posts"
    let root := rootFor path
    let isIndex := posts.isSome
    let pageTitle := if isIndex then "News" else title
    let description :=
      if isIndex then "News and updates from Tau Ceti."
      else (descriptions.lookup title).getD ""
    let page := "-".intercalate path.toList
    let fill (s : String) : String :=
      s.replace "{{title}}" (escape s!"{pageTitle} — Tau Ceti")
        |>.replace "{{description}}" (escape description)
        |>.replace "{{page}}" page
        |>.replace "{{root}}" root
    return .seq #[
      .raw (fill shell.head),
      ← versoHead root,
      .raw (fill shell.top),
      ← param "content",
      posts.getD .empty,
      .raw (fill shell.bottom)
    ]
  pageTemplate := do
    let title ← param (α := String) "title"
    let content ← param "content"
    return html%{
      <p class="eyebrow">News</p>
      <h1>{title}</h1>
      {content}
    }
  postTemplate := do
    let md ← param? (α := Post.PartMetadata) "metadata"
    let title ← param (α := String) "title"
    let content ← param "content"
    let by_ := md.map byline |>.getD .empty
    return html%{
      <p class="eyebrow"><a href="/blog/">News</a></p>
      <h1>{title}</h1>
      {by_}
      <article class="prose post-body">{content}</article>
    }
  archiveEntryTemplate := do
    let post : BlogPost ← param "post"
    let target ← if let some p := (← param? "path") then
        pure <| "/" ++ p ++ "/" ++ (← post.postName') ++ "/"
      else pure <| "/" ++ (← post.postName') ++ "/"
    let title := post.contents.titleString
    let by_ := post.contents.metadata.map byline |>.getD .empty
    let description := (descriptions.lookup title).getD ""
    return html%{
      <li><a class="card post" href={target}>
        <h3>{title}</h3>
        {by_}
        <p>{description}</p>
        <span class="arrow">Read it →</span>
      </a></li>
    }
}

end TauCetiBlog
