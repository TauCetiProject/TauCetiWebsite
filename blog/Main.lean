import VersoBlog
import TauCetiBlog

/-!
# The news section of taucetiproject.org

    lake exe generate-blog --shell SHELL.html --output DIR

writes the news index at `DIR/blog/`, each post at `DIR/blog/<date>-<slug>/`, the feed at
`DIR/blog/feed.xml` and `DIR/blog/posts.json`, which `scripts/build_site.py` reads for the home
page's latest-news line. `SHELL.html` is the page shell from `build_site.py --blog-shell`.

To add a post, write `TauCetiBlog/Posts/Name.lean`, import it in `TauCetiBlog.lean`, and list it
below with its one-line description.
-/

open Verso Genre Blog Site Syntax
open Verso.Doc

/-- Each post's one-line description, for its card on the news index, its page's
`<meta name="description">` and the feed. Keyed by title. -/
def descriptions : List (String × String) := [
  ("Guest post: Jane Shi’s slides from the Fields Institute",
   "Jane Shi’s slides from her Fields Institute talk, “Bridging the LMFDB and Lean & auto-formalization via Tau Ceti”."),
  ("An Anthropic grant for Tau Ceti",
   "A significant grant of inference from Anthropic, and how Tau Ceti will use it."),
  ("Simple quality indicators for Lean libraries",
   "An audit of a few formalization quality indicators across several Lean libraries, including Mathlib and Tau Ceti.")
]

def blogSite : Site := site TauCetiBlog.Root /
  "blog" TauCetiBlog.Index with
    TauCetiBlog.Posts.JaneShiSlides
    TauCetiBlog.Posts.AnthropicGrant
    TauCetiBlog.Posts.QualityIndicators

def siteUrl : String := "https://taucetiproject.org"

/-- The posts of the site, newest first. -/
def posts : Array BlogPost :=
  let all := match blogSite with
    | .page _ _ subs => subs.foldl (init := #[]) fun acc (d : Dir) => match d with
        | .blog _ _ _ ps => acc ++ ps
        | _ => acc
    | .blog _ _ ps => ps
  let date (p : BlogPost) : Nat := p.contents.metadata.map
    (fun m => (m.date.year.toNat * 100 + m.date.month) * 100 + m.date.day) |>.getD 0
  all.qsort (fun a b => date a > date b)

def postDate (p : BlogPost) : Date :=
  p.contents.metadata.map (·.date) |>.getD {year := 1900, month := 1, day := 1}

/-- The post's directory under `blog/`: Verso's default post name. -/
def postSlug (p : BlogPost) : String :=
  let d := postDate p
  s!"{d.year}-{d.month}-{d.day}-{slugifyTitle p.contents.titleString}"

def xmlEscape (s : String) : String :=
  s.replace "&" "&amp;" |>.replace "<" "&lt;" |>.replace ">" "&gt;" |>.replace "\"" "&quot;"

def monthAbbrev (m : Nat) : String :=
  #["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][m - 1]!

def pad2 (n : Nat) : String := (if n ≤ 9 then "0" else "") ++ toString n

/-- An RFC 822 date at midnight UTC, without the optional day of the week. -/
def rfc822 (d : Date) : String := s!"{pad2 d.day} {monthAbbrev d.month} {d.year} 00:00:00 +0000"

def feed : String := Id.run do
  let mut items := ""
  for p in posts do
    let url := s!"{siteUrl}/blog/{postSlug p}/"
    let desc := (descriptions.lookup p.contents.titleString).getD ""
    items := items ++ "  <item>\n" ++
      s!"    <title>{xmlEscape p.contents.titleString}</title>\n" ++
      s!"    <link>{url}</link>\n    <guid isPermaLink=\"true\">{url}</guid>\n" ++
      s!"    <pubDate>{rfc822 (postDate p)}</pubDate>\n" ++
      s!"    <description>{xmlEscape desc}</description>\n  </item>\n"
  return "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n" ++
    "<rss version=\"2.0\" xmlns:atom=\"http://www.w3.org/2005/Atom\">\n<channel>\n" ++
    "  <title>Tau Ceti news</title>\n  <description>News and updates from Tau Ceti.</description>\n" ++
    s!"  <link>{siteUrl}/blog/</link>\n" ++
    s!"  <atom:link href=\"{siteUrl}/blog/feed.xml\" rel=\"self\" type=\"application/rss+xml\"/>\n" ++
    items ++ "</channel>\n</rss>\n"

def postsJson : Lean.Json := .arr <| posts.map fun p =>
  Lean.Json.mkObj [
    ("title", p.contents.titleString),
    ("date", (postDate p).toIso8601String),
    ("url", s!"blog/{postSlug p}/"),
    ("description", (descriptions.lookup p.contents.titleString).getD "")]

/-- Split `--shell FILE` off the command line; the rest is Verso's. -/
def shellArg : List String → Option String × List String
  | "--shell" :: file :: rest => let (_, r) := shellArg rest; (some file, r)
  | a :: rest => let (s, r) := shellArg rest; (s, a :: r)
  | [] => (none, [])

def destination : List String → System.FilePath
  | "--output" :: dir :: _ => dir
  | _ :: rest => destination rest
  | [] => "./_site"

def main (args : List String) : IO UInt32 := do
  let (some shellFile, args) := shellArg args
    | IO.eprintln "usage: generate-blog --shell SHELL.html [--output DIR]"; return 2
  let shell ← match TauCetiBlog.Shell.parse (← IO.FS.readFile shellFile) with
    | .ok s => pure s
    | .error e => IO.eprintln s!"{shellFile}: {e}"; return 2
  let undescribed := posts.filter (descriptions.lookup ·.contents.titleString |>.isNone)
  unless undescribed.isEmpty do
    IO.eprintln s!"posts without a description in Main.lean: {undescribed.map (·.contents.titleString)}"
    return 1
  let status ← blogMain (TauCetiBlog.theme shell descriptions) blogSite (options := args)
  if status != 0 then return status
  let dir := destination args / "blog"
  IO.FS.writeFile (dir / "feed.xml") feed
  IO.FS.writeFile (dir / "posts.json") (postsJson.pretty ++ "\n")
  return 0
