import VersoBlog

/-!
# Tables

The blog genre of Verso has no tables, so this adds one, written as in Verso's manual genre: a
list of rows, each a list of cells.

```
:::table (label := "Unnecessary hypotheses")
* * Library
  * Opus
* * Mathlib
  * 31/1,000 · *3.1%*
:::
```

The first row is the header. The first cell of every other row heads its row, so that screen
readers (and the browser tests) can find a row by its library. The table scrolls sideways in a
region named by `label` when the column is too narrow for it.
-/

open Lean Elab
open Lean.Doc (UnorderedListView)
open Verso Doc Elab ArgParse
open Verso.Genre.Blog

namespace TauCetiBlog

structure TableArgs where
  label : String

instance : FromArgs TableArgs DocElabM where
  fromArgs := TableArgs.mk <$> .named `label .string false

/-- An HTML element around some blocks. -/
def wrap (tag : String) (attrs : Array (String × String)) (contents : Array Term) :
    DocElabM Term :=
  ``(Verso.Doc.Block.other (Verso.Genre.Blog.BlockExt.htmlWrapper $(quote tag) $(quote attrs)) #[$contents,*])

@[directive]
def table : DirectiveExpanderOf TableArgs
  | {label}, contents => do
    let #[oneBlock] := contents
      | throwError "Expected a single unordered list of rows"
    let some outer := UnorderedListView.of oneBlock
      | throwErrorAt oneBlock "Expected a single unordered list of rows"
    let rows ← outer.items.mapM fun item => do
      let #[inner] := item.contents.filterMap UnorderedListView.of
        | throwError "Each row should be a single list of cells"
      pure (inner.items.map (·.contents))
    let some header := rows[0]?
      | throwErrorAt oneBlock "Expected a header row"
    if rows.any (·.size != header.size) then
      throwErrorAt oneBlock s!"Expected every row to have {header.size} cells, got {rows.map (·.size)}"
    let headCells ← header.mapM fun c => do
      wrap "th" #[("scope", "col")] (← c.mapM elabBlock)
    let bodyRows ← (rows.extract 1 rows.size).mapM fun r => do
      let cells ← r.mapIdxM fun i c => do
        if i == 0 then wrap "th" #[("scope", "row")] (← c.mapM elabBlock)
        else wrap "td" #[] (← c.mapM elabBlock)
      wrap "tr" #[] cells
    let thead ← wrap "thead" #[] #[← wrap "tr" #[] headCells]
    let tbody ← wrap "tbody" #[] bodyRows
    let tbl ← wrap "table" #[("class", "data")] #[thead, tbody]
    wrap "div" #[("class", "scroll"), ("tabindex", "0"), ("role", "region"), ("aria-label", label)]
      #[tbl]

end TauCetiBlog
