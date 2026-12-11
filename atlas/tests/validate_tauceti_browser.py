#!/usr/bin/env python3
"""Browser checks for the Tau Ceti build (tauceti/index.html): only the roadmaps
Tau Ceti's Progress page reports, its own layer counts as the headline (with the
layers read from READMEs it lists without layers), and each roadmap's live report."""
import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

REPO = Path(__file__).resolve().parents[1]
url = next((arg for arg in sys.argv[1:] if not arg.startswith('--')), (REPO / 'tauceti' / 'index.html').as_uri())
checks, errors = [], []


def record(name, ok):
    checks.append(name)
    if not ok:
        print(json.dumps({'failedCheck': name, 'checks': checks, 'pageErrors': errors}, indent=2))
        raise AssertionError(name)


with sync_playwright() as p:
    browser = p.chromium.launch()
    for scope, viewport in (('Desktop', {'width': 1440, 'height': 900}), ('Phone', {'width': 390, 'height': 844})):
        page = browser.new_page(viewport=viewport)
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(url)
        page.wait_for_function('window.TauExplorer')
        page.wait_for_timeout(1200)
        record(scope + ' shows only the roadmaps Tau Ceti\'s Progress page reports', page.evaluate("""() => {
          const d=TauExplorer.data, board=Object.keys(d.taucetiProgress.roadmaps);
          return d.variant==='tauceti' && d.roadmaps.length===board.length && d.roadmaps.every(r=>r.origin==='tauceti' && board.includes(r.id))
            && TauExplorer.getUniverse().constellations.filter(c=>!c.unmapped).length===board.length && !d.papers.length; }"""))
        record(scope + ' the headline is the share of the board\'s layers done, with its counts beneath', page.evaluate("""() => {
          const c=TauExplorer.data.taucetiProgress.counts, percent=Math.round(c.done/c.total*100), count=document.getElementById('atlas-count').textContent;
          return document.getElementById('atlas-percent').textContent===percent+'%'
            && count.includes(`${c.done.toLocaleString()} of ${c.total.toLocaleString()} layers done`) && count.includes(`${c.partial.toLocaleString()} partial`)
            && getComputedStyle(document.querySelector('.scale-marker')).display!=='none' && document.getElementById('atlas-marker').style.left===percent+'%'; }"""))
        record(scope + ' the panel says where the data comes from, which layers come from READMEs, and names any roadmap not yet placed', page.evaluate("""() => {
          const e=document.getElementById('atlas-source'), t=e.textContent, u=TauExplorer.data.taucetiProgress.unplaced, r=TauExplorer.data.taucetiProgress.readmeLayers;
          return t.startsWith("From Tau Ceti's Progress page") && (u.length ? t.includes(`${u.length} newer roadmap`) : !/newer roadmap/.test(t))
            && (r.length ? t.includes(`of ${r.length} roadmap${r.length===1?'':'s'} it lists without layers`) : !/without layers/.test(t))
            && u.every(x=>e.title.includes(x.id.split('/').pop())) && r.every(id=>e.title.includes(id.split('/').pop())); }"""))
        record(scope + ' a roadmap Tau Ceti accepted since the snapshot is on the map, counted in the layers', page.evaluate("""() => {
          const d=TauExplorer.data, added=d.roadmaps.filter(r=>(d.roadmapClassification.roadmaps[r.id]||{}).basis==='provisional'), u=TauExplorer.getUniverse();
          return added.every(r=>u.byId.has(r.id) && r.stages.every(s=>u.byId.has(s)) && TauExplorer.progress.roadmapLeaves(r.id).length===r.stages.length); }"""))
        # The board lists no layers for a roadmap whose headings it cannot read (`## A1. ...`); the
        # build reads them from the README, and none of them has a state.
        record(scope + ' a roadmap the board lists without layers has its README\'s layers on the map, unassessed', page.evaluate("""() => {
          const d=TauExplorer.data, u=TauExplorer.getUniverse(), ids=d.taucetiProgress.readmeLayers;
          return ids.every(id => { const r=d.roadmaps.find(x=>x.id===id);
            return r && r.layersFrom==='readme' && r.stages.length>0 && u.byId.has(id) && d.taucetiProgress.roadmaps[id].layers==='readme'
              && r.stages.every(s=>u.byId.has(s) && TauExplorer.progress.leafState(s).status==='unknown'); }); }"""))
        if scope == 'Desktop':
            roadmap = page.evaluate("() => Object.entries(TauExplorer.data.taucetiProgress.roadmaps).find(([id,b])=>b.status)[0]")
            page.evaluate("id => TauExplorer.openItem(id)", roadmap)
            page.wait_for_timeout(700)
            record('A roadmap shows its share of layers done, its counts and one segment per layer', page.evaluate("""id => {
              const segments=document.querySelectorAll('#inspector-content .layer-segments i'), leaves=TauExplorer.progress.roadmapLeaves(id);
              const done=leaves.filter(l=>TauExplorer.progress.leafState(l).status==='complete').length;
              return segments.length===leaves.length && document.querySelector('#inspector-content .progress-caption strong').textContent===Math.round(done/leaves.length*100)+'%'; }""", roadmap))
            record('A roadmap links to its live report and progress log', page.evaluate("""() => {
              const links=[...document.querySelectorAll('#inspector-content .report-links a')].map(a=>a.href);
              return [...document.querySelectorAll('#inspector-content .section-label')].some(h=>h.textContent==="Tau Ceti's latest report")
                && links.some(h=>h.endsWith('/STATUS.md')) && links.some(h=>h.endsWith('/PROGRESS.md')); }"""))
            layer = page.evaluate("() => Object.keys(TauExplorer.data.taucetiProgress.remaining)[0]")
            page.evaluate("id => TauExplorer.openStage(id)", layer)
            page.wait_for_timeout(700)
            record('A layer shows what its latest report says is still to do', page.evaluate("""id => [...document.querySelectorAll('#inspector-content .section-label')].some(h=>h.textContent==='Still to do')
              && document.getElementById('inspector-content').textContent.includes(TauExplorer.data.taucetiProgress.remaining[id].slice(0,40))""", layer))
            readme = page.evaluate("() => TauExplorer.data.taucetiProgress.readmeLayers[0] || null")
            if readme:
                page.evaluate("id => TauExplorer.openItem(id)", readme)
                page.wait_for_timeout(700)
                record('A roadmap whose layers come from its README says so in its report', page.evaluate("""() =>
                  [...document.querySelectorAll('#inspector-content .detail-note')].some(p=>p.textContent.includes('lists no layers for this roadmap'))"""))
        if scope == 'Desktop':
            # A roadmap rewritten since the snapshot shows its current README's text, whose relative links are written
            # against its folder in the roadmap repository. Each one opens a roadmap of the atlas (its page, or its
            # README on GitHub at the section named) or a file on GitHub; never an address beside this page, which has
            # no such file (src/links.js).
            linked = page.evaluate("""() => TauExplorer.lazy.all().then(() => { const d=TauExplorer.data, fresh=new Set(d.roadmaps.filter(r=>r.layersRefreshed&&r.layersRefreshed.readme).map(r=>r.id));
              const found=d.stages.find(s=>fresh.has(s.owner)&&/\\]\\(\\.\\.\\/[^)\\s]*README\\.md[^)\\s]*\\)/.test(s.description||'')); return found?found.id:null; })""")
            if linked:
                page.evaluate("id => TauExplorer.openStage(id)", linked)
                page.wait_for_timeout(700)
                clicked = page.evaluate("""() => { const opened=[], open=window.open; window.open=href=>{opened.push(String(href));return null;};
                  const links=[...document.querySelectorAll('#inspector-content a[data-doc-link]')].filter(a=>!a.dataset.docLink.startsWith('#'));
                  try { links.forEach(a=>a.click()); } finally { window.open=open; }
                  const pages=new Set(TauExplorer.data.roadmaps.map(r=>r.page&&r.page.href)), here=new URL('.',location.href).href;
                  return {links:links.map(a=>a.dataset.docLink), bases:[...new Set(links.map(a=>a.dataset.basePath))], opened,
                          good:opened.every(h=>!h.startsWith(here)&&(pages.has(h)||h.startsWith('https://github.com/TauCetiProject/TauCetiRoadmap/blob/')))}; }""")
                record('A rewritten roadmap\'s relative links open roadmaps of the atlas or files on GitHub, not addresses beside the page',
                       len(clicked['links']) > 0 and len(clicked['opened']) == len(clicked['links']) and clicked['good']
                       and all(base.startswith(('TauCetiRoadmap/', 'Completed/')) for base in clicked['bases']))
        record(scope + ' has no application errors', not errors)
        page.close()
    browser.close()
print(json.dumps({'url': url, 'checks': checks, 'result': 'PASS'}, indent=2))
