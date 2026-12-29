/* Tau Ceti universe renderer. One continuous scene drawn with level of detail:
   galaxies (areas) → constellations (roadmaps) → stars (layers) → planets
   (definitions, theorems, constructions). Only what the camera can see and
   resolve is in the DOM, so panning and zooming stay quick. Every mark is
   flat: solid fills, thin strokes, no gradients. Requires the bundled D3 v5. */
(function () {
  'use strict';
  let instanceCount = 0;
  const SVG_NS = 'http://www.w3.org/2000/svg';
  const BACKGROUND = '#0b1016', ACCENT = '#dfc186', NO_PROGRESS = '#6f7f8c', NOT_STARTED = '#6e747b', CREAM = '#e8e4da', DUST = '#8ea1b6';
  // Planets carry no progress. They are all round and flat, and what they
  // look like says what they are: a definition or construction is an Earth
  // (a blue disc with green land), and a result is a Saturn (a sand disc with
  // a tilted ring), drawn a little larger, most of all for a named theorem.
  // Their colours lie outside the red-to-white progress ramp.
  const OCEAN = '#6f9fcf', LAND = '#9cc59a', SAND = '#d9c391', RING = '#ece0bf';
  const DEFINITION_FILL = OCEAN, RESULT_FILL = SAND;
  const REFERENCE_CHART = { width: 1204, height: 782 };
  // The Mathlib disk (src/universe.js) is hidden at rest, so the map is the live one: the sun and the empty circle
  // round it. Hovering over the sun opens it to DISK_PEEK of its size; a click opens it fully, and a second closes it.
  const DISK_PEEK = .42, DISK_FILL = '#9fb3c8', DISK_TIMES = { peek: 250, open: 450, closed: 350 };
  // The disk's items are stars, as the landed pull requests are: a near-white core in a faint halo of its colour. A
  // definition burns blue-white and a theorem pale gold; a landmark is brighter than a header's item. None twinkles:
  // on the atlas a twinkling star is an open pull request.
  const DISK_STAR = { definition: { core: '#eef4ff', glow: '#7aa3ff' }, theorem: { core: '#fff4dc', glow: '#f0c46e' } };
  const isDefinitionKind = kind => kind === 'definition' || kind === 'construction' || !kind;
  const planetFill = d => isDefinitionKind(d.kind) ? OCEAN : SAND;
  const nameHash = text => Array.from(String(text)).reduce((seed, character) => ((seed * 31 + character.charCodeAt(0)) >>> 0), 7);
  // An open pull request's star (drawLive): a halo of yellow-white light that reddens outwards, and a pale core. It
  // twinkles through these opacities and scales at these fractions of its own period, eased in and out between them
  // (CSS's ease-in-out, cubic-bezier(.42, 0, .58, 1), on each interval); with reduced motion it stands still at LIVE_STILL.
  const LIVE_STAR = [[0, '#fffbe8', 1], [.14, '#ffe27a', .95], [.36, '#ffa13b', .62], [.66, '#ff5a2b', .24], [1, '#ff3a1e', 0]];
  const LIVE_HALO = 5.5, LIVE_CORE = 1.15, LIVE_CORE_FILL = '#fff3c4', LIVE_STILL = .85, LIVE_FPS = 15;
  // What a star shows (drawLive's class tau-live-STATE, none when open): a new one appearing, a merged one's flare, a
  // closed one's fade, or an open one twinkling.
  const liveState = d => d.state === 'merged' ? 'merged' : d.state === 'closed' ? 'closed' : d.fresh ? 'new' : 'open';
  // The canvas's backing store stays within what every browser allocates: iOS Safari limits a canvas's area (to 4096²
  // pixels), the others its sides (to 8192 or more). The halos' pictures come in a few sizes, a quarter octave apart, from
  // 1 to 256 pixels in radius (paintStar).
  // The sliding pan's overscan (setOverscan): each SVG's raster at most this many times the chart's box, no side over this
  // and no more device pixels than this (4096², as the stars' canvas: a large box at a high pixel ratio, two such layers).
  const OVERSCAN_BUDGET = 2.5, OVERSCAN_SIDE = 8192, OVERSCAN_AREA = 4096 * 4096;
  // How long the map stays as a drag left it (wide, settleIdle) before the scene is drawn again for the view and 15% of it.
  const PAN_IDLE_MS = 500;
  const LIVE_CANVAS_AREA = 4096 * 4096, LIVE_CANVAS_SIDE = 8192, LIVE_SPRITE_STEPS = 4, LIVE_SPRITE_TOP = 32;
  const TWINKLE = [[0, .55, .86], [.09, 1, 1.08], [.14, .64, .9], [.23, .92, 1], [.35, .46, .82], [.48, .86, 1.02], [.57, .6, .9], [.66, 1, 1.1], [.78, .5, .85], [.89, .82, .97], [1, .55, .86]];
  // The curve's x(t) = 3(.42)t(1-t)² + 3(.58)t²(1-t) + t³ is increasing: Newton's method from t = x, bisection if it stalls.
  const easeX = t => 3 * .42 * t * (1 - t) * (1 - t) + 3 * .58 * t * t * (1 - t) + t * t * t, easeY = t => 3 * t * t * (1 - t) + t * t * t;
  const easeInOut = x => {
    let t = x;
    for (let i = 0; i < 8; i++) { const e = easeX(t) - x, d = 3 * .42 * (1 - t) * (1 - 3 * t) + 3 * .58 * t * (2 - 3 * t) + 3 * t * t; if (Math.abs(e) < 1e-7 || !d) break; t = Math.min(1, Math.max(0, t - e / d)); }
    if (Math.abs(easeX(t) - x) > 1e-6) { let lo = 0, hi = 1; for (let i = 0; i < 40; i++) { t = (lo + hi) / 2; if (easeX(t) < x) lo = t; else hi = t; } }
    return easeY(t);
  };
  // The halo's stops for a canvas. A canvas blends between stops with premultiplied alpha and an SVG gradient without, which
  // differ where the alpha changes; with a stop every sixteenth of each interval, blended as the SVG blends, they agree.
  const LIVE_CANVAS_STOPS = (() => {
    const rgb = hex => [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16)), stops = [];
    LIVE_STAR.slice(1).forEach(([to, colourTo, alphaTo], i) => {
      const [from, colourFrom, alphaFrom] = LIVE_STAR[i], a = rgb(colourFrom), b = rgb(colourTo);
      for (let j = 0; j < 16; j++) { const f = j / 16, c = a.map((v, n) => +(v + (b[n] - v) * f).toFixed(3)); stops.push([from + (to - from) * f, `rgba(${c.join(',')},${+(alphaFrom + (alphaTo - alphaFrom) * f).toFixed(4)})`]); }
    });
    const [last, colour, alpha] = LIVE_STAR[LIVE_STAR.length - 1];
    return stops.concat([[last, `rgba(${rgb(colour).join(',')},${alpha})`]]);
  })();
  const twinkle = (p, look) => { let i = 0; while (i < TWINKLE.length - 2 && p >= TWINKLE[i + 1][0]) i++; const a = TWINKLE[i], b = TWINKLE[i + 1], e = easeInOut((p - a[0]) / (b[0] - a[0])); look.opacity = a[1] + (b[1] - a[1]) * e; look.scale = a[2] + (b[2] - a[2]) * e; };
  // The area, in map units, each landed pull request's star takes in the cloud round its roadmap (cloudShape): the
  // 641 of Elliptic curves reach about four times its radius.
  const LANDED_AREA = 120;
  // A small seeded generator (mulberry32), so that a drawing comes out the same every time.
  const seededRandom = seed => () => {
    seed = (seed + 0x6D2B79F5) >>> 0;
    let t = seed;
    t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
  // About normally distributed, from four uniform draws.
  const gaussian = random => (random() + random() + random() + random() - 2) * Math.sqrt(3);
  // The cloud a roadmap's landed pull requests make round it: a few soft lumps of stars spread round the roadmap, each
  // stretched and turned its own way, so that no cloud is a circle and no two share a shape. Its size shows their
  // number: outside the roadmap's disc it covers about LANDED_AREA map units a star.
  function cloudShape(node, count) {
    const random = seededRandom(nameHash(node.id + '#cloud'));
    const reach = Math.sqrt(node.r * node.r + LANDED_AREA * Math.max(count, 4) / Math.PI) - node.r * .92;
    const number = 3 + Math.floor(random() * 3), first = random() * Math.PI * 2;
    const lumps = Array.from({ length: number }, (_, index) => {
      const angle = first + (index + (random() - .5) * .8) * 2 * Math.PI / number, distance = node.r + reach * (.15 + random() * .5);
      return { x: Math.cos(angle) * distance, y: Math.sin(angle) * distance, weight: .4 + random(),
               spread: reach * (.28 + random() * .22), stretch: 1 + random() * 1.4, turn: random() * Math.PI };
    });
    return { lumps, total: lumps.reduce((sum, lump) => sum + lump.weight, 0) };
  }
  // One star of such a cloud, drawn with `random`; an open pull request is a star on its outskirts (`rim`). The
  // roadmap's disc hides what is behind it, so a star that would fall there is drawn again.
  function cloudStar(node, shape, random, rim) {
    for (let attempt = 0; ; attempt++) {
      let pick = random() * shape.total, lump = shape.lumps[shape.lumps.length - 1];
      for (const each of shape.lumps) if ((pick -= each.weight) <= 0) { lump = each; break; }
      let u = gaussian(random), v = gaussian(random);
      if (rim) { const length = Math.hypot(u, v) || 1, out = 1.5 + random() * .8; u = u / length * out; v = v / length * out; }
      const along = u * lump.spread * Math.sqrt(lump.stretch), across = v * lump.spread / Math.sqrt(lump.stretch);
      const x = node.x + lump.x + along * Math.cos(lump.turn) - across * Math.sin(lump.turn);
      const y = node.y + lump.y + along * Math.sin(lump.turn) + across * Math.cos(lump.turn);
      if (attempt >= 8 || Math.hypot(x - node.x, y - node.y) > node.r * 1.08) return [x, y];
    }
  }
  // Two continents on a unit disc, kept well inside its rim.
  const LAND_PATH = 'M-.55,-.35Q-.3,-.75 .05,-.55Q.3,-.4 .1,-.15Q-.1,.05 -.35,-.05Q-.7,0 -.55,-.35Z' +
    'M.2,.25Q.55,.1 .65,.35Q.6,.65 .3,.7Q.05,.6 .2,.25Z';
  const RING_TILT = -18;
  // The far half of a ring passes behind the planet and the near half in front.
  const ringArc = (r, near) => `M${-1.75 * r},0A${1.75 * r},${.42 * r} 0 0,${near ? 0 : 1} ${1.75 * r},0`;
  // A Lean name as a map label: verbatim, its last components, as many as say what it is (the panel has the whole).
  const leanLabel = name => {
    const parts = String(name).split('.');
    let label = parts.pop();
    while (parts.length && label.length < 14) label = parts.pop() + '.' + label;
    return label.length > 34 ? '…' + label.slice(-33) : label;
  };
  // The disk's names, made again on every frame (collectDisk), are kept by Lean name.
  const leanLabels = new Map(), leanLabelOf = name => { let label = leanLabels.get(name); if (label === undefined) { label = leanLabel(name); leanLabels.set(name, label); } return label; };
  const normalizeText = value => String(value == null ? '' : value).replace(/([a-z])([A-Z])/g, '$1 $2').replace(/_/g, ' ');
  // An attribute written as d3's attr writes it (null removes it), but only where the element's value differs: setting
  // an attribute to the value it has changes nothing in the DOM, and costs a style invalidation. The element itself is
  // the record, so nothing can go stale.
  const writeAttr = (element, name, value) => {
    if (value == null) { if (element.hasAttribute(name)) element.removeAttribute(name); return; }
    const text = '' + value;
    if (element.getAttribute(name) !== text) element.setAttribute(name, text);
  };
  // A disk item's star's width (paintDiskItems): its glow is twice that and its halo 3.4 times.
  const diskCoreWidth = (d, grow, active) => (d.tier === 1 ? 2 + .1 * Math.max(0, Math.min(7, d.importance)) : 1.3) * grow * (d.id === active ? 1.25 : 1);
  // What of a roadmap's mark follows the scale and the highlight (renderConstellations, paintConstellationHighlight).
  const roadmapHitR = (d, k, coarse) => Math.min(d.resolved ? d.r * 1.08 : Math.max(d.r, (coarse ? 14 : 11) / k), Math.max(d.r * .6, (d.spacing || d.r * 4) * .48));
  const roadmapBeaconR = (d, k) => d.resolved ? 0 : d.unmapped ? Math.max(2.4 / k, Math.min(d.r, 3 / k)) : Math.max(2.4 / k, Math.min(d.r * .9, (2.4 + Math.min(2.4, d.r * k * .1)) / k));
  const roadmapDiscOpacity = (d, active) => d.resolved ? (active === d.id ? .12 : .07) : 0;
  const roadmapRingR = (d, k) => d.resolved ? d.r * 1.16 : Math.max(d.r * .9, 7 / k);
  // The ring shows round the roadmap highlighted, and round the one an open pull request's star under the mouse sits
  // beside (ringed: liveRingId).
  const roadmapRingOpacity = (d, active, ringed) => active === d.id || ringed === d.id ? .9 : 0;
  const roadmapBeaconWidth = (d, k) => (d.unmapped ? 1 : 1.1) / k;
  // What is drawn as a dot is picked before the links over it, what is drawn as an area after them: a roadmap drawn as a
  // point within its hit or its beacon, where that reaches farther (roadmapPointR), a layer within its dot (starDotR),
  // papers and planets; then the open pull requests' stars; then the links; then a layer's hit beyond its dot and an
  // opened roadmap's disc. A link's hit stops at a dot's rim (renderLinks). The dots' radii, at scale k: a roadmap's
  // point its hit (at least 11 px, 14 on a touch screen, less where its neighbours are closer) or its beacon; an opened
  // roadmap none above the links; a layer's dot its disc, at least 10 px, 14 on a touch screen, never past its hit.
  const roadmapPointR = (d, k, coarse) => d.resolved ? 0 : Math.max(roadmapHitR(d, k, coarse), roadmapBeaconR(d, k) + roadmapBeaconWidth(d, k) / 2);
  const starHitR = (d, k, coarse) => Math.min(Math.max(d.r * 1.8, (coarse ? 14 : 10) / k), Math.max(d.r * 1.2, (d.nearest || d.r * 6) * .48));
  const starDotR = (d, k, coarse) => Math.min(Math.max(d.r, (coarse ? 14 : 10) / k), starHitR(d, k, coarse));
  // The layers that only take the pointer (the constructor), which draw nothing.
  const PROXY_LAYERS = '.tau-layer-star-area, .tau-layer-live-hit, .tau-layer-roadmap-dot';
  // The tooltips of a roadmap's and a layer's marks (their hit shapes above the links carry the same).
  const roadmapTitle = d => normalizeText(d.label) + (progressDescription(d) ? '\n' + progressDescription(d) : '') + '\nClick to open';
  const starTitle = d => normalizeText(d.label) + (progressDescription(d) ? '\n' + progressDescription(d) : '') + '\nClick to open its planets';

  function progressValue(value) {
    return typeof value === 'number' && Number.isFinite(value) ? Math.max(0, Math.min(100, value)) : null;
  }
  // Colour means recorded progress and nothing else. Not started is grey;
  // once work is recorded an object is red, and it brightens through salmon
  // to white as its roadmap fills in. An object without recorded status has
  // no colour at all.
  function progressColor(value) {
    const progress = progressValue(value);
    if (progress === null) return null;
    if (progress === 0) return NOT_STARTED;
    // Once started, dark to bright is the whole encoding.
    const stops = [[143, 46, 38], [232, 150, 120], [247, 243, 233]];
    const index = progress <= 50 ? 0 : 1, fraction = progress <= 50 ? progress / 50 : (progress - 50) / 50;
    return '#' + stops[index].map((channel, i) => Math.round(channel + (stops[index + 1][i] - channel) * fraction).toString(16).padStart(2, '0')).join('');
  }
  const hasProgress = node => progressValue(node.progress) !== null;
  const accentOf = node => progressColor(node.progress) || NO_PROGRESS;
  function progressDescription(node) {
    if (typeof node.progressLabel === 'string' && node.progressLabel.trim()) return node.progressLabel.trim();
    const value = progressValue(node.progress);
    return value === null ? '' : Math.round(value) + '% of layers complete';
  }

  // A text is wrapped the same way every time, and the names are collected again on every frame (collectScene): the lines
  // are kept by text and width, and given out again. Nothing changes a list of lines once it is made.
  const wrappedTexts = new Map();
  function wrapText(text, maxChars, maxLines) {
    if (typeof text !== 'string') return wrapLines(text, maxChars, maxLines);
    const key = maxChars + '|' + maxLines + '|' + text;
    let lines = wrappedTexts.get(key);
    if (!lines) { if (wrappedTexts.size >= 20000) wrappedTexts.clear(); lines = wrapLines(text, maxChars, maxLines); wrappedTexts.set(key, lines); }
    return lines;
  }
  function wrapLines(text, maxChars, maxLines) {
    const words = normalizeText(text).split(/\s+/).filter(Boolean), lines = [];
    let line = '';
    for (let word of words) {
      while (word.length > maxChars) { if (line) { lines.push(line); line = ''; } lines.push(word.slice(0, maxChars - 1) + '–'); word = word.slice(maxChars - 1); }
      if (line && line.length + word.length + 1 > maxChars) { lines.push(line); line = ''; }
      line += (line ? ' ' : '') + word;
    }
    if (line) lines.push(line);
    if (lines.length > maxLines) { lines.length = maxLines; lines[maxLines - 1] = lines[maxLines - 1].replace(/[ .,;:–-]+$/, '') + '…'; }
    return lines.length ? lines : ['Untitled'];
  }

  class TauGraph {
    constructor(container, options) {
      if (!window.d3) throw new Error('The local graph library did not load. Keep the vendor folder beside the explorer.');
      if (typeof container === 'string') container = document.querySelector(container);
      if (!container) throw new Error('Graph container is missing.');
      this.container = container; this.options = options || {}; this.id = 'tau-graph-' + (++instanceCount);
      this.universe = null; this.selectedId = null; this.hoveredId = null; this.transform = d3.zoomIdentity; this.destroyed = false;
      this.isCoarse = !!(window.matchMedia && window.matchMedia('(pointer: coarse)').matches);
      this.showReferences = false; this.lastFocus = null; this.renderScheduled = false; this.busy = false; this.widthCache = new Map();
      this.svg = d3.select(container).append('svg').attr('class', 'tau-graph').attr('xmlns', SVG_NS)
        .attr('width', '100%').attr('height', '100%').attr('role', 'group')
        .attr('aria-label', 'Interactive mathematics universe. Tab to an object and press Enter to select it, and Enter again to open it.')
        .style('display', 'block').style('width', '100%').style('height', '100%').style('background', BACKGROUND).style('touch-action', 'none');
      this.svg.append('style').text(`
        .tau-graph text, .tau-above text { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', 'Helvetica Neue', Helvetica, Arial, sans-serif; pointer-events: none; paint-order: stroke fill; stroke: ${BACKGROUND}; stroke-linejoin: round; }
        .tau-graph .tau-node { cursor: pointer; outline: none; }
        .tau-graph .tau-hit { fill: transparent; pointer-events: all; }
        .tau-graph .tau-hit-off { fill: transparent; pointer-events: none; }
        .tau-graph .tau-proxy { cursor: pointer; }
        .tau-graph .tau-area-hit { fill: transparent; pointer-events: all; }
        .tau-graph .tau-live-hit circle { fill: transparent; pointer-events: fill; }
        .tau-graph .tau-layer-live { pointer-events: none; }
        .tau-graph .tau-core, .tau-graph .tau-galaxy-disc, .tau-graph .tau-dust, .tau-graph .tau-constellation-disc, .tau-graph .tau-figure, .tau-graph .tau-orbit, .tau-graph .tau-field, .tau-graph .tau-link, .tau-graph .tau-route, .tau-graph .tau-ring { pointer-events: none; }
        .tau-graph .tau-disk-base, .tau-graph .tau-disk-rule, .tau-graph .tau-disk-dust { pointer-events: none; }
        .tau-graph .tau-disk-dust path, .tau-graph .tau-disk-item path { fill: none; stroke-linecap: round; }
        .tau-graph .tau-disk-item .tau-disk-ring { fill: none; pointer-events: none; }
        .tau-graph .tau-core .tau-core-hit { fill: transparent; pointer-events: all; cursor: pointer; outline: none; }
        .tau-graph .tau-core .tau-core-hit:focus-visible { stroke: rgba(240, 228, 200, .5); }
        .tau-graph .tau-disk-item { cursor: pointer; outline: none; }
        .tau-graph .tau-disk-item .tau-disk-hit { stroke: transparent; pointer-events: stroke; }
        .tau-above .tau-label-mathlib text { fill: #b9c5d0; font-weight: 500; stroke-width: 2.5px; }
        .tau-above .tau-label-mathlib.is-landmark text { fill: #e1e7ec; }
        .tau-above .tau-label-disksector text { fill: #93a4b5; font-weight: 600; letter-spacing: 1.1px; stroke-width: 3px; }
        .tau-above .tau-label-emptysector text { fill: #6f7c8a; font-weight: 600; letter-spacing: 1.2px; stroke-width: 3px; }
        .tau-above .tau-label-core text { fill: #efe3c8; font-weight: 600; letter-spacing: 2.5px; text-transform: uppercase; stroke-width: 3px; }
        .tau-label-galaxy text { fill: #b3bec9; font-weight: 500; letter-spacing: .2px; stroke-width: 2.5px; }
        .tau-label-field text, .tau-above .tau-label-galaxy.is-field text { fill: #d3dae1; font-weight: 600; letter-spacing: 1.3px; stroke-width: 3px; }
        .tau-above .tau-label-field.is-active text, .tau-above .tau-label-galaxy.is-field.is-active text { fill: #f1f3f5; }
        .tau-above .tau-label-galaxy.is-active text { fill: #e2e6eb; }
        .tau-above .tau-label-constellation text { fill: #c9d2da; font-weight: 400; stroke-width: 2.5px; }
        .tau-above .tau-label-star text { fill: #dbe1e7; font-weight: 500; stroke-width: 3px; }
        .tau-above .tau-label-planet text { fill: #c9d2da; font-weight: 500; stroke-width: 2.5px; }
        .tau-above .tau-label-artefact text { fill: #aeb8c2; font-weight: 500; font-style: italic; stroke-width: 2.5px; }
        .tau-above .tau-label-card text { fill: #8fa0b0; font-weight: 400; stroke-width: 2.5px; }
        .tau-above .tau-label-card text tspan:first-child { fill: #dfc186; font-size: 8px; letter-spacing: .3px; text-transform: uppercase; }
        .tau-above .tau-label-moon text { fill: #9fabb8; font-weight: 400; stroke-width: 2px; }
        .tau-graph .tau-system-link { fill: none; stroke: #7d8a99; }
        .tau-graph .tau-moon { pointer-events: none; }
        .tau-above .tau-label.is-active text { fill: #f0e4c8; }
        .tau-above .tau-label-hit { fill: transparent; pointer-events: all; cursor: pointer; }
        .tau-graph .tau-figure { fill: none; stroke: #4f5f6d; }
        .tau-graph .tau-orbit { fill: none; stroke: #3a4652; }
        .tau-graph .tau-link { fill: none; stroke: ${ACCENT}; }
        .tau-graph .tau-link.is-reference { stroke: #8fa0b0; }
        .tau-graph .tau-link.is-selected { stroke: #f0e4c8; }
        .tau-graph .tau-link-hit { fill: none; stroke: transparent; pointer-events: stroke; cursor: pointer; outline: none; }
        .tau-graph .tau-link-hit:focus-visible { stroke: rgba(240, 228, 200, .18); }
        .tau-above .tau-link-card-box { fill: #0f151c; stroke: #3a4652; }
        .tau-above .tau-link-card text { fill: #dbe1e7; stroke: none; }
        .tau-above .tau-link-card .tau-link-card-caption { fill: #dfc186; letter-spacing: .4px; text-transform: uppercase; }
        .tau-above .tau-link-card [data-end] { cursor: pointer; }
        .tau-above .tau-link-card [data-end] rect { fill: transparent; pointer-events: all; }
        .tau-above .tau-link-card [data-end]:hover text { fill: #f0e4c8; text-decoration: underline; }
        .tau-graph .tau-route { fill: none; stroke: #6f8496; }
        .tau-graph .tau-live { cursor: pointer; }
        .tau-graph .tau-live circle { transform-box: fill-box; transform-origin: center; fill-opacity: 0; }
        .tau-graph .tau-live .tau-live-core { fill: ${LIVE_CORE_FILL}; }
        .tau-graph .tau-landed path, .tau-graph .tau-dust-speck { fill: none; stroke-linecap: round; pointer-events: none; }
        .tau-graph .tau-landed-glow { stroke: #7aa3ff; stroke-opacity: .22; }
        .tau-graph .tau-landed-bright { stroke: #f6f9ff; stroke-opacity: .95; }
        .tau-graph .tau-landed-medium { stroke: #d6e2ff; stroke-opacity: .78; }
        .tau-graph .tau-landed-faint { stroke: #9fb8ec; stroke-opacity: .6; }
        /* Forced colours remap the SVG's colours, not a canvas's, and print wants vectors: there the circles draw the stars. */
        @media (forced-colors: active), print {
          .tau-graph .tau-live circle { fill-opacity: 1; }
          .tau-graph .tau-live .tau-live-halo, .tau-graph .tau-live .tau-live-core { animation: tau-live-twinkle var(--twinkle, 7s) ease-in-out infinite; }
          .tau-live-canvas { display: none !important; }
        }
        .tau-graph .tau-live-new { animation: tau-live-appear 3s ease-out 1 both; }
        .tau-graph .tau-live.tau-live-merged circle { animation: tau-live-nova 8s ease-out 1 forwards; }
        .tau-graph .tau-live-closed { animation: tau-live-fade 4s ease-in 1 forwards; }
        @keyframes tau-live-twinkle { ${TWINKLE.map(([at, opacity, scale]) => `${Math.round(at * 100)}% { opacity: ${opacity}; transform: scale(${scale}); }`).join(' ')} }
        @keyframes tau-live-appear { from { opacity: 0; } to { opacity: 1; } }
        @keyframes tau-live-nova { 0% { opacity: .9; transform: scale(1); } 12% { opacity: 1; transform: scale(2.3); } 100% { opacity: 0; transform: scale(1.5); } }
        @keyframes tau-live-fade { to { opacity: 0; } }
        @media (prefers-reduced-motion: reduce) { .tau-graph .tau-live .tau-live-halo, .tau-graph .tau-live .tau-live-core { animation: none; opacity: .85; } }
      `);
      const defs = this.svg.append('defs');
      defs.append('marker').attr('id', this.id + '-arrow').attr('viewBox', '0 -4 9 8').attr('refX', 8).attr('refY', 0)
        .attr('markerWidth', 6).attr('markerHeight', 6).attr('orient', 'auto').attr('markerUnits', 'strokeWidth')
        .append('path').attr('d', 'M0,-3.5L8,0L0,3.5Z').attr('fill', ACCENT);
      defs.append('marker').attr('id', this.id + '-arrow-quiet').attr('viewBox', '0 -4 9 8').attr('refX', 8).attr('refY', 0)
        .attr('markerWidth', 7).attr('markerHeight', 7).attr('orient', 'auto').attr('markerUnits', 'strokeWidth')
        .append('path').attr('d', 'M0,-3.5L8,0L0,3.5Z').attr('fill', '#7d8a99');
      // The sun at the centre: limb darkening from a white-gold centre to an
      // orange rim, and a corona that fades into the dark.
      const sun = defs.append('radialGradient').attr('id', this.id + '-sun');
      [[0, '#fffbea'], [.45, '#ffe89c'], [.78, '#ffc34a'], [.93, '#f69b2d'], [1, '#e0701d']]
        .forEach(([offset, colour]) => sun.append('stop').attr('offset', offset).attr('stop-color', colour));
      const corona = defs.append('radialGradient').attr('id', this.id + '-corona');
      [[.46, '#ffd06e', .55], [.52, '#ffb54a', .3], [.7, '#ff9b3d', .09], [1, '#ff9b3d', 0]]
        .forEach(([offset, colour, opacity]) => corona.append('stop').attr('offset', offset).attr('stop-color', colour).attr('stop-opacity', opacity));
      // A star of the live galaxy, an open pull request: yellow-white light that reddens into its halo. Those that
      // have landed are blue-white (drawLanded).
      const liveStar = defs.append('radialGradient').attr('id', this.id + '-live-star');
      LIVE_STAR.forEach(([offset, colour, opacity]) => liveStar.append('stop').attr('offset', offset).attr('stop-color', colour).attr('stop-opacity', opacity));
      this.viewport = this.svg.append('g').attr('class', 'tau-viewport');
      this.layers = {};
      // Three layers draw nothing and only take the pointer, where the pick order (starDotR) differs from the order the
      // marks are drawn in: a layer's hit beyond its dot (starArea, under the links), the open pull requests' stars
      // (liveHit: the stars themselves are drawn on a canvas, over everything) and the roadmaps drawn as points
      // (roadmapDot, over the links and under the layers' dots). Their shapes have no keyboard stop: a press on one
      // focuses its mark (bindProxy).
      ['field', 'disk', 'core', 'galaxy', 'landed', 'route', 'constellation', 'figure', 'starArea', 'link', 'liveHit', 'roadmapDot', 'star', 'planet', 'artefact', 'live'].forEach(name => {
        this.layers[name] = this.viewport.append('g').attr('class', 'tau-layer-' + name.replace(/[A-Z]/g, c => '-' + c.toLowerCase()));
      });
      ['starArea', 'liveHit', 'roadmapDot'].forEach(name => this.layers[name].attr('aria-hidden', 'true'));
      this.liveItems = []; this.landedCounts = new Map(); this.liveSprites = new Map(); this.spriteBytes = 0; this.liveLook = { opacity: 0, scale: 0, group: 0, change: 0 };
      // Over the map, in the chart's box and in this order: the open pull requests' stars on a canvas (drawStars), and an
      // SVG of the names and the link card. Their groups stay in the map, unseen, for the pointer, their titles and the
      // export. Neither surface takes the pointer itself; the names and the card do, as in the map.
      if (window.getComputedStyle(container).position === 'static') { this.containerPosition = container.style.position; container.style.position = 'relative'; }
      // The overscan (setOverscan) clips what lies outside the box: the box's own overflow is put back by destroy().
      this.containerOverflow = [container.style.getPropertyValue('overflow'), container.style.getPropertyPriority('overflow')]; this.overscan = null;
      const surface = selection => selection.style('position', 'absolute').style('left', 0).style('top', 0).style('width', '100%').style('height', '100%').style('pointer-events', 'none');
      this.liveCanvas = surface(d3.select(container).append('canvas').attr('class', 'tau-live-canvas').attr('aria-hidden', 'true').attr('width', 0).attr('height', 0)).style('display', 'none');
      this.above = surface(d3.select(container).append('svg').attr('class', 'tau-above').attr('id', this.id + '-names').attr('role', 'none'));
      // To assistive technology the names and the card are still the map's, after its marks.
      this.svg.attr('aria-owns', this.id + '-names');
      // The names under the map's camera (zoom), and in screen space, above everything, the card of a selected link.
      this.aboveViewport = this.above.append('g').attr('class', 'tau-above-viewport').style('pointer-events', 'auto');
      this.layers.label = this.aboveViewport.append('g').attr('class', 'tau-layer-label');
      this.overlay = this.above.append('g').attr('class', 'tau-overlay').style('pointer-events', 'auto');
      this.selectedLinkId = null; this.hoveredLinkId = null;
      // The links drawn are those of the object selected (linkOwnerId): the pointer passing over others does not swap them.
      // A link chosen from the list of an object only hovered keeps that list (linkPin) while it is selected. focusHover:
      // the hover was set by a keyboard stop's focus, whose own links are then drawn, so that Tab reaches them.
      this.linkPin = null; this.focusHover = false;
      // A ride along a link under way (rideLink), and the roadmap an open pull request's star under the mouse rings.
      this.riding = null; this.liveRingId = null; this.liveRingKey = null;
      // The ride under way at the last press, and the last ride stopped: a press that stops one does no more (stopsRide).
      this.ridePressed = null; this.rideStopped = null;
      this.slide = null; this.slid = false; this.layer = false; this.wide = false; this.written = null; this.highlightDeferred = false;  // sliding pan (slideTo)
      this.released = false; this.cover = null; this.idleTimer = 0; this.releaseDue = false; this.settleDue = false; this.pressAt = null;  // a released drag's wide scene (releasePan)
      this.panStats = { slides: 0, rebases: 0, maxOffset: 0, wide: 0, released: 0, idle: 0 };
      // The universe spans thousands of times in scale, so a wheel or trackpad
      // step must move the camera a long way; a pinch keeps a gentler gain.
      this.zoom = d3.zoom().scaleExtent([.015, 900]).clickDistance(6)
        .wheelDelta(() => -d3.event.deltaY * (d3.event.deltaMode === 1 ? .05 : d3.event.deltaMode ? 1 : .002) * (d3.event.ctrlKey ? 1.6 : 3.2))
        // A ride along a link (rideLink) is stopped by a wheel, a press or a touch: the gesture interrupts it.
        .filter(() => (!this.busy || !!this.riding) && !d3.event.button && (!d3.event.ctrlKey || d3.event.type === 'wheel'))
        // A pan at an unchanged scale, by a gesture, slides the two SVGs by a CSS translate within their overscan
        // (slideTo): nothing is written into them and nothing is drawn. Anything else rebases first, in the same event.
        // A press (or a wheel) keeps a released drag's wide scene from being drawn narrow while it lasts (releasePan).
        // Where the gesture began (pressAt): a drag goes wide only once it has moved past the click distance (slideTo).
        .on('start.pan', () => { clearTimeout(this.idleTimer); this.idleTimer = 0; const t = d3.event.transform; this.pressAt = { x: t.x, y: t.y, k: t.k }; })
        .on('end.pan', () => this.releasePan())
        .on('zoom', () => { if (this.destroyed) return; this.transform = d3.event.transform; const source = d3.event.sourceEvent; if (!source) this.fallbackSpots = null; else if (source.type === 'mousemove' || source.type === 'touchmove') this.holding = true; this.mirrorZoom();
          if (this.slideTo(this.transform, source)) { this.scheduleFocus(); this.queueStars(); return; }
          this.rebase(source); this.scheduleRender(); this.scheduleFocus();
          // The stars move with the map in the same frame: a gesture's event comes before the frame's callbacks, and a travel's step is one of them.
          if (d3.event.sourceEvent) this.queueStars(); else this.paintStars();
          // Their circles too, those the new camera reaches: a travel's render comes a frame after its step, and a star
          // coming into view may hold the size of a much earlier scale. The render then finds them written.
          this.positionLive(true); });
      // A drag holds the names lying over points in their spots (renderLabels) from its first move (above: a mouse's or a
      // finger's, a pinch's too) until the gesture ends, by any way: a release, a wheel's or a travel's end, the window
      // losing focus (letGo). Then, if any frame placed the names while they were held, they are placed afresh once,
      // whatever the camera's net move, so that the picture at rest is always the fresh choice at that camera. No other
      // frame (a hover, a selection, a resize, a travel) uses what was held.
      this.letGo = () => {
        this.holding = false;
        if (!this.heldUsed) return;
        this.heldUsed = false; this.fallbackSpots = null; this.labelsDue = true; this.queueFrame();
      };
      this.zoom.on('end.hold', this.letGo);
      window.addEventListener('blur', this.letGo);
      // The zoom behaviour is bound to the chart's box, which never moves: a gesture on the map, a name or the card bubbles
      // up to it, and its pointer positions are the box's (no padding or border, so the same as the map's SVG's). The
      // styles it gives the box on touch devices are put back by destroy().
      this.zoomHost = d3.select(container);
      this.hostStyles = ['touch-action', '-webkit-tap-highlight-color'].map(name => [name, container.style.getPropertyValue(name), container.style.getPropertyPriority(name)]);
      this.zoomHost.call(this.zoom).on('dblclick.zoom', null);
      // Callers from before kept the camera through the map's SVG (graph.svg.call(graph.zoom.transform, ...), translateTo,
      // scaleBy): each camera is mirrored onto both elements (d3 keeps it in their __zoom), so either one starts the next
      // change from the present camera. Transitions run on the box: graph.svg.interrupt() no longer stops a travel.
      this.mirrorZoom = () => { container.__zoom = this.svg.node().__zoom = this.transform; };
      const node = this.svg.node();
      this.svg.on('click.background', () => { if (d3.event.target === this.svg.node()) this.select(null, true); });
      // A press on one surface and its release on another, or on a name and the card, is a click on the chart's box or the
      // names' SVG. When the names and the card were drawn in the map, that click went to the map's SVG and cleared the
      // selection, unless both ends were under its camera (the names and the map's marks, not the card): then it went to a
      // group in it and changed nothing. A click with no press and release of its own (one a script sends) changes the
      // selection only on the names' SVG, as on the map's; the chart's box was never the map.
      const underCamera = element => !!element && (this.viewport.node().contains(element) || this.aboveViewport.node().contains(element));
      // A drag in one SVG never selected text when the names were in the map. Dragged from the map onto a name, Chromium
      // carries the caret into the names' SVG as a selection, and the next press on a name drags that text instead of the
      // map: while a mouse or pen button is held, the names' SVG is not selectable.
      const selectable = yes => { const style = this.above.node().style; ['user-select', '-webkit-user-select'].forEach(name => yes ? style.removeProperty(name) : style.setProperty(name, 'none')); };
      this.boxListeners = {
        // Pointer events: the zoom behaviour stops a mouseup before it gets here.
        pointerdown: event => { this.ridePressed = this.riding; this.pressedOn = event.target; this.releasedOn = null; selectable(event.pointerType === 'touch' || event.button); },
        mousedown: event => { if (this.stopsRide()) event.preventDefault(); },  // the focus stays where it is
        pointerup: event => { this.releasedOn = event.target; }, pointercancel: () => { this.pressedOn = this.releasedOn = null; },
        click: event => {
          const pressed = this.pressedOn, released = this.releasedOn; this.pressedOn = this.releasedOn = null;
          if (event.detail && this.stopsRide()) { this.ridePressed = null; event.stopPropagation(); return; }
          if (event.target !== container && event.target !== this.above.node()) return;
          if (pressed || released ? !(underCamera(pressed) && underCamera(released)) : event.target !== container) this.select(null, true);
        }
      };
      Object.entries(this.boxListeners).forEach(([type, listener]) => container.addEventListener(type, listener, true));
      this.pressEnded = () => selectable(true);
      ['pointerup', 'pointercancel'].forEach(type => window.addEventListener(type, this.pressEnded, true));
      // A pinch is a camera gesture: while two fingers are down, and briefly
      // after they lift, the click a browser may still synthesise is ignored.
      this.gestureTouches = 0; this.suppressClicksUntil = 0;
      const gestureEnded = event => { if (event.touches && event.touches.length) return; if (this.gestureTouches >= 2) this.suppressClicksUntil = Date.now() + 700; this.gestureTouches = 0; };
      // Something the camera carries under a resting pointer is not being
      // pointed at: after a travel, hovering waits until the pointer moves.
      // Pointer events report fractional pixels and mouse events whole ones.
      this.pointer = null; this.pointerAtTravel = null;
      [node, this.above.node()].forEach(target => {
        target.addEventListener('touchstart', event => { this.gestureTouches = Math.max(this.gestureTouches, event.touches.length); if (event.touches.length >= 2) this.suppressClicksUntil = Infinity; }, { passive: true, capture: true });
        target.addEventListener('touchend', gestureEnded, { passive: true, capture: true });
        target.addEventListener('touchcancel', gestureEnded, { passive: true, capture: true });
        target.addEventListener('pointermove', event => {
          this.pointer = [event.clientX, event.clientY];
          if (!this.pointerResting(event)) this.pointerAtTravel = null;
        }, { passive: true });
      });
      this.width = 800; this.height = 600;
      this.resize = () => {
        if (this.destroyed) return;
        this.settlePan(false);
        const box = this.container.getBoundingClientRect();
        const previousWidth = this.width, previousHeight = this.height;
        this.width = Math.max(160, box.width || 800); this.height = Math.max(160, box.height || 600); this.box = [box.width, box.height];
        const fits = box.width >= 160 && box.height >= 160;
        this.setOverscan(fits);
        // A box under 160 pixels either way shows the map's SVG scaled down to it (the viewBox), and d3 reads a pointer on
        // the box in the box's pixels, not in the map's units as on the SVG: the box borrows the SVG's conversion until it
        // is 160 pixels again (destroy() puts it back). Its SVG is then neither slid nor enlarged (setOverscan).
        const container = this.container, map = this.svg.node();
        if (fits) { delete container.createSVGPoint; delete container.getScreenCTM; }
        else { container.createSVGPoint = () => map.createSVGPoint(); container.getScreenCTM = () => map.getScreenCTM(); }
        this.zoom.extent([[0, 0], [this.width, this.height]]);
        // Drawn at once: this runs after layout and before the frame is painted, which then shows the stars at the new size.
        // Their circles too, where a larger box now reaches (the render that culls with it comes a frame later).
        this.paintStars(); this.positionLive(true);
        if (this.awaitingFit && box.width > 0 && box.height > 0) { this.awaitingFit = false; this.fitAll(false); return; }
        const aspectBefore = previousWidth / previousHeight, aspectAfter = this.width / this.height;
        if (this.universe && Math.abs(aspectAfter / aspectBefore - 1) > .25 && this.options.onAspectChange) this.options.onAspectChange({ width: previousWidth, height: previousHeight });
        else this.scheduleRender();
      };
      this.resize();
      if (window.ResizeObserver) { this.observer = new ResizeObserver(this.resize); this.observer.observe(container); }
      else window.addEventListener('resize', this.resize);
      // The stars are drawn again when the tab is shown (and not while it is hidden), when reduced motion, forced colours
      // or printing start or stop, and when the device pixel ratio changes (a window moved to another screen, or zoomed).
      this.starsChanged = () => { if (!document.hidden) { this.queueStars(); return; } clearTimeout(this.starTimer); this.starTimer = 0; if (this.starFrame) { cancelAnimationFrame(this.starFrame); this.starFrame = 0; } };
      const listen = (query, handler, on) => query && (query.addEventListener ? query[on ? 'addEventListener' : 'removeEventListener']('change', handler) : query[on ? 'addListener' : 'removeListener'](handler));
      this.reducedMotion = window.matchMedia ? window.matchMedia('(prefers-reduced-motion: reduce)') : null;
      this.motionChanged = () => { this.starsChanged(); requestAnimationFrame(() => { if (!this.destroyed) this.hideFadedHits(); }); };  // a faded star shows with reduced motion: its style is new a frame later
      this.plainStars = window.matchMedia ? window.matchMedia('(forced-colors: active), print') : null;
      this.plainChanged = () => { this.settlePan(true); this.positionLive(); this.alignTwinkles(); this.starsChanged(); };
      this.layers.live.node().addEventListener('animationend', () => this.hideFadedHits());
      this.beforePrint = () => { this.settlePan(true); this.positionLive(); }; window.addEventListener('beforeprint', this.beforePrint);
      listen(this.reducedMotion, this.motionChanged, true); listen(this.plainStars, this.plainChanged, true); document.addEventListener('visibilitychange', this.starsChanged);
      // A tab hidden or a window left in the middle of a drag may never see its release: the slide ends there (settlePan),
      // and the names held for the drag are let go and placed afresh, as at a release (letGo; a blur calls it too).
      this.panLost = () => { this.letGo(); if (this.slide || this.wide || this.layer) this.settlePan(false); };
      window.addEventListener('blur', this.panLost); document.addEventListener('visibilitychange', this.panLost);
      // Tab, anywhere on the page, moves the focus through the map's marks in the order of the settled scene: a released
      // drag's wide scene (which has the margins' marks too), or one still held, is drawn narrow first, before the browser
      // picks the next one. A drag still held goes on from there, and goes wide again at its next move.
      // Escape lets go of a selected link when no object is selected (the page's Escape clears a selected object, and its
      // link with it).
      this.tabKey = event => { if (event.key === 'Tab' && this.wide) this.settlePan(true);
        if (event.key === 'Escape' && !this.riding && this.selectedLinkId && !this.selectedId && !document.querySelector('dialog[open]')) { this.selectedLinkId = null; this.linkPin = null; this.scheduleHighlight(); } };
      document.addEventListener('keydown', this.tabKey, true);
      // A range round the present ratio: an exact one can fail to match a fractional ratio, and then never changes.
      const watchRatio = () => {
        if (this.destroyed || !window.matchMedia) return;
        const ratio = window.devicePixelRatio || 1, low = ratio - .005, high = ratio + .005;
        const query = window.matchMedia(`(min-resolution: ${low}dppx) and (max-resolution: ${high}dppx), (-webkit-min-device-pixel-ratio: ${low}) and (-webkit-max-device-pixel-ratio: ${high})`);
        // The overscan's size is in device pixels (fitOverscan): fitted again at the next render. Until then, for a frame,
        // a wide scene's raster can be over OVERSCAN_AREA.
        const changed = () => { listen(query, changed, false); this.starsChanged(); this.scheduleRender(); watchRatio(); };
        listen(query, changed, true); this.unwatchRatio = () => listen(query, changed, false);
      };
      watchRatio();
      this.unlisten = () => { window.removeEventListener('beforeprint', this.beforePrint); listen(this.reducedMotion, this.motionChanged, false); listen(this.plainStars, this.plainChanged, false); document.removeEventListener('visibilitychange', this.starsChanged);
        window.removeEventListener('blur', this.panLost); document.removeEventListener('visibilitychange', this.panLost); document.removeEventListener('keydown', this.tabKey, true); if (this.unwatchRatio) this.unwatchRatio(); };
    }

    // ----- data -----------------------------------------------------------
    setUniverse(universe, settings) {
      settings = settings || {};
      if (this.riding) this.zoomHost.interrupt();  // a ride ends where it is: its far end is the last universe's
      this.liveRingId = null; this.liveRingKey = null;
      this.universe = universe; this.busy = false; this.fallbackSpots = null;
      this.selectedId = universe.byId.has(settings.selectedId) ? settings.selectedId : null;
      this.showReferences = !!settings.showReferences;
      this.edgeIndex = this.indexEdges(universe);
      // Every layer is drawn afresh: nothing the frames before drew is kept (render).
      this.drawn = {};
      this.layers.field.selectAll('*').remove(); this.layers.core.selectAll('*').remove(); this.layers.galaxy.selectAll('*').remove(); this.layers.route.selectAll('*').remove();
      this.layers.constellation.selectAll('*').remove(); this.layers.figure.selectAll('*').remove(); this.layers.link.selectAll('*').remove();
      this.layers.star.selectAll('*').remove(); this.layers.planet.selectAll('*').remove(); this.layers.artefact.selectAll('*').remove(); this.layers.label.selectAll('*').remove();
      this.layers.roadmapDot.selectAll('*').remove(); this.layers.starArea.selectAll('*').remove();
      this.drawField(); this.drawDisk(); this.drawCore(); this.drawGalaxies(); this.drawLanded();
      if (settings.camera) this.restoreCamera(settings.camera);
      else if (settings.keepCamera && this.transform !== d3.zoomIdentity) this.scheduleRender();
      else { this.awaitingFit = true; this.resize(); }
      this.drawLive();
      this.scheduleRender();
      return this;
    }

    // The edges at each object, for the kinds of link drawn when it is highlighted (renderLinks): node id -> the edges'
    // places in their list, in order. A roadmap's or a layer's edges are found from either end, a paper's from its own.
    indexEdges(universe) {
      const add = (map, id, index) => { const list = map.get(id); if (list) list.push(index); else map.set(id, [index]); };
      const ends = edges => { const map = new Map(); (edges || []).forEach((edge, index) => { add(map, edge.source, index); if (edge.target !== edge.source) add(map, edge.target, index); }); return map; };
      const targets = map => ((universe.artefactEdges || []).forEach((edge, index) => add(map, edge.target, index)), map);
      return { star: ends(universe.starEdges), constellation: ends(universe.constellationEdges), related: ends(universe.relatedEdges), artefact: targets(new Map()) };
    }

    // ----- the live galaxy ----------------------------------------------------
    // Open pull requests (src/live.js) twinkle slowly beside their roadmaps, each at a spot of its
    // own; a merged one flares and fades, a closed one fades. They keep their size on screen.
    setLive(items) { this.liveItems = items || []; this.drawLive(); return this; }

    // An umbrella roadmap with no layers of its own (Tau Ceti's Representation theory) has its label on pull
    // requests for any of its sub-roadmaps, and the label does not say which: its pull requests are shown beside
    // its sub-roadmaps, rather than round an empty disc. Umbrella id -> its sub-roadmaps that have layers.
    umbrellaChildren() {
      const children = new Map();
      (this.universe.constellations || []).forEach(c => {
        if (c.parentRoadmapId && (c.starIds || []).length) (children.get(c.parentRoadmapId) || children.set(c.parentRoadmapId, []).get(c.parentRoadmapId)).push(c);
      });
      return children;
    }

    drawLive() {
      if (!this.universe || this.destroyed) return;
      const byId = this.universe.byId, placed = [], children = this.umbrellaChildren();
      // An umbrella's pull request twinkles beside one of its sub-roadmaps, picked by its number.
      this.liveItems.forEach(item => {
        let node = byId.get(item.roadmapId), umbrella = null;
        if (node && !(node.starIds || []).length && children.has(node.id)) {
          const kids = children.get(node.id);
          umbrella = node; node = kids[nameHash(String(item.number)) % kids.length];
        }
        if (!node || !Number.isFinite(node.x)) return;
        // On the outskirts of the roadmap's cloud of landed pull requests (drawLanded).
        const h = nameHash(item.key), [x, y] = cloudStar(node, cloudShape(node, (this.landedOwners || new Map()).get(node.id) || 0), seededRandom(h), true);
        const period = 5 + ((h >>> 8) % 4000) / 1000;
        placed.push(Object.assign({}, item, { x, y, ringId: node.id,
                                               period, phase: -((h >>> 4) % 9000) / 1000,
                                               umbrella: umbrella ? normalizeText(umbrella.label) : null }));
      });
      const join = this.layers.live.selectAll('g.tau-live').data(placed, d => d.key);
      join.exit().remove();
      // A star's circles are drawn on the canvas (drawStars) and stay here unseen (liveHit, below, takes the pointer for them);
      // in forced colours and in print they are seen. Each star flickers at its own slow rhythm and phase, like starlight,
      // from when it appeared.
      const enter = join.enter().append('g').property('__born', () => this.now());
      enter.append('circle').attr('class', 'tau-live-halo').attr('r', LIVE_HALO).attr('fill', `url(#${this.id}-live-star)`);
      enter.append('circle').attr('class', 'tau-live-core').attr('r', LIVE_CORE);
      enter.append('title');
      // A new one appears, a closed one fades, and a merged one brightens at once and fades: CSS runs these, and drawStars
      // reads them back.
      const all = enter.merge(join).attr('class', d => 'tau-live' + (liveState(d) === 'open' ? '' : ' tau-live-' + liveState(d)));
      // When each star entered the state it shows (captureState): a change of its class starts that state's animation.
      const stamp = this.now();
      all.each(function (d) { const state = liveState(d); if (this.__state !== state) { this.__state = state; this.__since = stamp; } });
      all.selectAll('circle').style('--twinkle', function () { return this.parentNode.__data__.period + 's'; })
        .style('animation-delay', function () {
          const d = this.parentNode.__data__;
          return d.state === 'open' ? d.phase + 's' : null;
        });
      const title = d => `#${d.number} ${d.title}\n${d.state === 'merged' ? 'Merged just now' : d.state === 'closed' ? 'Closed' : 'Open pull request'}` +
        `${d.user ? ' by ' + d.user : ''}` + (d.umbrella ? `\nLabelled for ${d.umbrella} as a whole, so shown beside one of its sub-roadmaps` : '') +
        '\nClick to open it on GitHub';
      all.select('title').text(title);
      // The stars take the pointer in their own layer (liveHit), under the dots and over the links: each its halo's circle.
      // The star under the mouse (liveRingKey) and the roadmap it rings; a star removed under the mouse sends no mouseleave.
      const ring = d => { const id = d ? d.ringId : null; this.liveRingKey = d ? d.key : null; if (id !== this.liveRingId) { this.liveRingId = id; this.scheduleHighlight(); } };
      if (this.liveRingId != null && !placed.some(d => d.key === this.liveRingKey && d.ringId === this.liveRingId)) ring(null);
      const hits = this.layers.liveHit.selectAll('g.tau-live-hit').data(placed, d => d.key);
      hits.exit().remove();
      const hitEnter = hits.enter().append('g').attr('class', 'tau-proxy tau-live-hit');
      hitEnter.append('circle').attr('r', LIVE_HALO);
      hitEnter.append('title');
      hitEnter.on('click', d => { d3.event.stopPropagation(); window.open(d.url, '_blank', 'noopener'); })
        // The mouse on a star rings the roadmap it sits beside: not a star that the camera brought under a resting mouse,
        // until the mouse moves on it.
        .on('mouseenter mousemove', d => { if (!this.isCoarse && !this.pointerResting(d3.event)) ring(d); })
        .on('mouseleave', () => ring(null));
      hitEnter.merge(hits).select('title').text(title);
      this.hideFadedHits();
      this.positionLive();
      // Drawn at once, as the circles are placed: the canvas is never a frame behind them.
      this.paintStars();
    }

    // A closed or merged star that has faded to nothing takes no pointer in the seconds until it is removed: its hit is not
    // displayed. Asked when the stars are given, when an animation of theirs ends (setup) and when a state is restored.
    hideFadedHits() {
      const gone = new Set();
      for (const star of this.layers.live.node().children) { const d = star.__data__; if (d && (d.state === 'merged' || d.state === 'closed') && this.liveFaded(star)) gone.add(d.key); }
      this.layers.liveHit.selectAll('g.tau-live-hit').attr('display', d => gone.has(d.key) ? 'none' : null);
    }

    // An open pull request grows a little closer in, as the landed ones round it do (render).
    liveGrow(k) { return Math.max(1, Math.min(3, Math.sqrt(k / .5))); }

    // The stars' unseen circles (forced colours, print and the export show them) and their hits (liveHit: they take the
    // pointer), at the scale's size. All of them (drawLive, print, exportSVG), or (culled: a step of the camera, a render)
    // only those whose circle, at the size it was written for or at the new one, reaches the part of the map the marks are
    // culled with (cullRect) or the SVG shows: the rest keep the size of an earlier scale, out of sight, and are written when a later cull
    // reaches them. The canvas draws the stars from their data (drawStars), never from these.
    positionLive(culled) {
      const k = this.transform.k, scale = this.liveGrow(k) / k;
      let rect = culled ? this.cullRect() : null;
      // A released drag's marks keep the cull of the drag (cover), which a last slide may have left: the SVG as the release
      // placed it (sceneRect) shows stars beyond it, so both.
      if (rect && this.released && this.cover) {
        const s = this.sceneRect(), x0 = Math.min(rect.x, s.x), y0 = Math.min(rect.y, s.y);
        rect = { x: x0, y: y0, w: Math.max(rect.x + rect.w, s.x + s.w) - x0, h: Math.max(rect.y + rect.h, s.y + s.h) - y0 };
      }
      // A box under 160 pixels either way shows the view with margins beyond it (fitView), where the canvas draws stars too:
      // the cull reaches them as well. A larger box has none, and its cull is cullRect's.
      const view = rect && this.fitView();
      if (view && view.fit > 0 && (view.x > 0 || view.y > 0)) {
        const t = this.transform, mx = view.x / view.fit, my = view.y / view.fit, x0 = Math.min(rect.x, (-mx - t.x) / k), y0 = Math.min(rect.y, (-my - t.y) / k);
        rect = { x: x0, y: y0, w: Math.max(rect.x + rect.w, (this.width + mx - t.x) / k) - x0, h: Math.max(rect.y + rect.h, (this.height + my - t.y) / k) - y0 };
      }
      const x1 = rect && rect.x + rect.w, y1 = rect && rect.y + rect.h, reach = LIVE_HALO * 2.3;  // 2.3: a merged star's largest
      for (const layer of [this.layers.live, this.layers.liveHit]) for (let star = layer.node().firstElementChild; star; star = star.nextElementSibling) {
        const d = star.__data__;
        if (!d) continue;
        if (rect) {
          if (star.__liveScale === scale) continue;
          const r = reach * Math.max(scale, star.__liveScale || 0);
          if (d.x + r < rect.x || d.x - r > x1 || d.y + r < rect.y || d.y - r > y1) continue;
        }
        writeAttr(star, 'transform', `translate(${d.x},${d.y}) scale(${scale})`); star.__liveScale = scale;
      }
    }

    // How the SVGs fit their view (this.width by this.height, at least 160 a side) into the box, centred: the scale, and the
    // margins it leaves left and right (x) and above and below (y), in the box's pixels. A box at least 160 a side: 1, 0, 0.
    fitView() {
      const [boxWidth, boxHeight] = this.box, fit = Math.min(boxWidth / this.width, boxHeight / this.height);
      return { fit, x: (boxWidth - this.width * fit) / 2, y: (boxHeight - this.height * fit) / 2 };
    }

    // What a star looks like now, written into `look`: its circles' opacity and scale, the opacity of its group as a whole,
    // and how it is changing (0 not, 1 twinkling, 2 appearing, flaring or fading). A twinkle is worked out from the star's
    // period and phase (TWINKLE); the rest CSS runs on the unseen SVG, so that it keeps its timing, and is read back: a
    // new star's appearance and a closed one's fade (the group), and a merged one's flare (the circles).
    starLook(star, now, still, look) {
      const d = star.__data__, merged = d.state === 'merged', fading = !merged && (d.state === 'closed' || !!d.fresh);  // as drawLive's classes
      look.opacity = LIVE_STILL; look.scale = 1; look.group = 1;
      if (merged) { const style = window.getComputedStyle(star.firstChild), matrix = /^matrix\(([-\d.e]+)/.exec(style.transform); look.opacity = +style.opacity; look.scale = matrix ? +matrix[1] : 1; }
      else if (!still) {
        // As a CSS animation with that period, delayed by the phase (an open star's: a closed one's is cleared), begun when the star appeared.
        const period = d.period * 1000, local = now - (star.__born || 0) - (d.state === 'open' ? d.phase * 1000 : 0);
        twinkle(((local % period) + period) % period / period, look);
      }
      if (fading) look.group = +window.getComputedStyle(star).opacity;
      const running = (merged || fading) && star.getAnimations && star.getAnimations({ subtree: true }).some(a => a.playState === 'running');
      look.change = running ? 2 : !still && !merged ? 1 : 0;
      return look;
    }

    // The stars in view, on the canvas between the map and the names; returns how they are changing (starLook). With no
    // stars, where the circles draw them (forced colours, print), or while the chart has no box (hidden, or no size), the
    // canvas is hidden and holds no pixels; the chart's resize draws it again when it has one.
    drawStars() {
      const canvas = this.liveCanvas.node(), stars = this.layers.live.node().children, [boxWidth, boxHeight] = this.box;
      const plain = !!(this.plainStars && this.plainStars.matches);
      if (!stars.length || plain || !(boxWidth > 0 && boxHeight > 0)) {
        // The first draw to find forced colours or print (an engine may not report the change) hands the twinkle to CSS.
        if (canvas.style.display !== 'none' || this.liveSprites.size) { this.releaseStars(); if (plain) this.alignTwinkles(); }
        return 0;
      }
      const context = this.liveContext || (this.liveContext = canvas.getContext('2d'));
      if (!context) return 0;  // refused: no stars rather than an error
      // Device pixels, unless the chart is too large for that: then fewer, scaled up by the browser.
      const scale = Math.min(window.devicePixelRatio || 1, Math.sqrt(LIVE_CANVAS_AREA / (boxWidth * boxHeight)), LIVE_CANVAS_SIDE / boxWidth, LIVE_CANVAS_SIDE / boxHeight);
      const width = Math.round(boxWidth * scale), height = Math.round(boxHeight * scale), sx = width / boxWidth, sy = height / boxHeight;
      if (canvas.width !== width || canvas.height !== height) { canvas.width = width; canvas.height = height; }
      if (canvas.style.display) canvas.style.display = '';
      context.setTransform(1, 0, 0, 1, 0, 0); context.globalAlpha = 1; context.clearRect(0, 0, width, height); context.fillStyle = LIVE_CORE_FILL;
      // The SVGs fit their view into the box, centred (fitView): so do the stars.
      const { fit, x: fitX, y: fitY } = this.fitView();
      const t = this.transform, k = t.k, grow = this.liveGrow(k), now = this.now(), still = !!(this.reducedMotion && this.reducedMotion.matches), look = this.liveLook;
      const reach = (LIVE_HALO * grow * 2.3 * fit + 2) * scale;  // 2.3: a merged star's largest
      let change = 0;
      for (let i = 0; i < stars.length; i++) {
        const star = stars[i], d = star.__data__;
        if (!d) continue;
        const x = (fitX + (d.x * k + t.x) * fit) * sx, y = (fitY + (d.y * k + t.y) * fit) * sy;
        if (x + reach < 0 || y + reach < 0 || x - reach > width || y - reach > height) continue;
        this.starLook(star, now, still, look);
        if (look.change > change) change = look.change;
        if (look.group <= 0 || look.opacity <= 0) continue;
        const halo = LIVE_HALO * grow * look.scale * fit * scale, core = LIVE_CORE * grow * look.scale * fit * scale;
        if (look.group >= 1) { this.paintStar(context, x, y, halo, core, look.opacity); continue; }
        // A group's opacity applies to its halo and core together, as the SVG group's did: drawn apart, then laid on at it.
        const size = Math.ceil(2 * halo + 4), left = Math.floor(x - halo - 2), top = Math.floor(y - halo - 2), pad = this.scratchPad(size);
        if (!pad) continue;
        this.paintStar(pad, x - left, y - top, halo, core, look.opacity);
        context.globalAlpha = look.group; context.drawImage(pad.canvas, 0, 0, size, size, left, top, size, size);
      }
      context.globalAlpha = 1;
      return change;
    }

    // A star's halo, laid on whole from a picture of it made at the next size up (LIVE_SPRITE_STEPS a doubling), scaled down
    // to its radius and placed at its centre to a fraction of a pixel, as the SVG's radialGradient fills its circle (a
    // canvas without a GPU fills gradients slowly); then its core, in the target's fillStyle. A twinkle, a zoom or a move
    // makes no new pictures: there are at most LIVE_SPRITE_TOP + 1 of them.
    paintStar(target, x, y, halo, core, alpha) {
      const step = Math.max(0, Math.min(LIVE_SPRITE_TOP, Math.ceil(Math.log2(halo) * LIVE_SPRITE_STEPS - 1e-9)));
      const sprite = this.liveSprites.get(step) || this.makeSprite(step);
      target.globalAlpha = alpha;
      if (sprite) { const f = halo / 2 ** (step / LIVE_SPRITE_STEPS), c = sprite.width / 2 * f; target.drawImage(sprite, x - c, y - c, 2 * c, 2 * c); }
      target.beginPath(); target.arc(x, y, core, 0, 2 * Math.PI); target.fill();
    }

    makeSprite(step) {
      const radius = 2 ** (step / LIVE_SPRITE_STEPS), c = Math.ceil(radius) + 1, sprite = document.createElement('canvas');
      sprite.width = sprite.height = 2 * c;
      const pen = sprite.getContext('2d');
      if (!pen) return null;  // refused: this halo is left out
      const gradient = pen.createRadialGradient(c, c, 0, c, c, radius);
      LIVE_CANVAS_STOPS.forEach(([offset, colour]) => gradient.addColorStop(offset, colour));
      pen.fillStyle = gradient; pen.beginPath(); pen.arc(c, c, radius, 0, 2 * Math.PI); pen.fill();
      this.liveSprites.set(step, sprite); this.spriteBytes += sprite.width * sprite.height * 4;
      return sprite;
    }

    // A cleared corner of a spare canvas, at least `size` pixels square, for a star drawn apart (drawStars).
    scratchPad(size) {
      const scratch = this.starScratch || (this.starScratch = document.createElement('canvas'));
      if (scratch.width < size || scratch.height < size) scratch.width = scratch.height = size;
      const pad = this.scratchContext || (this.scratchContext = scratch.getContext('2d'));
      if (!pad) return null;
      pad.setTransform(1, 0, 0, 1, 0, 0); pad.globalAlpha = 1; pad.clearRect(0, 0, size, size); pad.fillStyle = LIVE_CORE_FILL;
      return pad;
    }

    // The canvases' pixels and the halos' pictures, let go.
    releaseStars() {
      const canvas = this.liveCanvas.node();
      this.liveSprites.forEach(sprite => { sprite.width = sprite.height = 0; }); this.liveSprites.clear(); this.spriteBytes = 0;
      canvas.width = canvas.height = 0; canvas.style.display = 'none';
      if (this.starScratch) this.starScratch.width = this.starScratch.height = 0;
    }

    // Drawn now (the camera moved in this frame, or a frame is due), and again while a star in view is changing: in the next
    // frame while one appears, flares or fades, and LIVE_FPS times a second while they only twinkle. Not while the tab is
    // hidden, with no stars (the header's switch hides them), or when all stand still.
    paintStars() {
      if (this.starFrame) { cancelAnimationFrame(this.starFrame); this.starFrame = 0; }
      clearTimeout(this.starTimer); this.starTimer = 0;
      if (this.destroyed) return;
      const change = this.drawStars();
      if (!change || document.hidden || this.testClock != null) return;
      if (change > 1) this.queueStars();
      else this.starTimer = setTimeout(() => { this.starTimer = 0; this.queueStars(); }, 1000 / LIVE_FPS - 8);
    }

    // In the next frame, once however often it is asked for before then.
    queueStars() { if (!this.starFrame && !this.destroyed) this.starFrame = requestAnimationFrame(() => { this.starFrame = 0; this.paintStars(); }); }

    // Where CSS twinkles the circles (forced colours, print), each keeps the phase it has had since its star appeared, as
    // on the canvas, rather than starting again.
    alignTwinkles() {
      if (!this.plainStars || !this.plainStars.matches) return;
      for (const star of this.layers.live.node().children) {
        if (star.getAnimations) star.getAnimations({ subtree: true }).forEach(a => { if (a.animationName === 'tau-live-twinkle') a.startTime = star.__born; });
      }
    }

    // ----- landed pull requests ------------------------------------------------
    // Every pull request that has landed for a Tau Ceti roadmap (the Progress page's count) is a small blue-white
    // star in a cloud round it (cloudShape), as an open one twinkles on its outskirts in red and yellow, so the cloud
    // grows with the work merged for it. The stars keep their size on screen from afar and grow closer in (render),
    // and a roadmap's are four paths, a glow and three brightnesses, however many there are. An umbrella's stars are
    // shared among its sub-roadmaps.
    setLanded(counts) { this.landedCounts = counts instanceof Map ? counts : new Map(Object.entries(counts || {})); this.drawLanded(); return this; }

    drawLanded() {
      const layer = this.layers.landed;
      layer.selectAll('*').remove();
      this.landedOwners = new Map();  // drawLive shapes the clouds by it: with no counts, none are left from earlier ones
      if (!this.universe || this.destroyed || !this.landedCounts.size) return;
      const byId = this.universe.byId, children = this.umbrellaChildren(), owners = new Map();
      this.landedCounts.forEach((count, id) => {
        const node = byId.get(id), kids = node && !(node.starIds || []).length ? children.get(node.id) : null;
        if (!node || !(count > 0)) return;
        if (kids && kids.length) kids.forEach((kid, index) => owners.set(kid, (owners.get(kid) || 0) + Math.floor(count / kids.length) + (index < count % kids.length ? 1 : 0)));
        else if (Number.isFinite(node.x)) owners.set(node, (owners.get(node) || 0) + count);
      });
      this.landedOwners = new Map([...owners].map(([node, count]) => [node.id, count]));
      const data = [];
      owners.forEach((count, node) => {
        // A few bright stars, more of middling brightness and many faint ones.
        const shape = cloudShape(node, count), random = seededRandom(nameHash(node.id + '#stars')), paths = { bright: '', medium: '', faint: '' };
        for (let index = 0; index < count; index++) {
          const [x, y] = cloudStar(node, shape, random, false), shine = random();
          paths[shine < .1 ? 'bright' : shine < .55 ? 'medium' : 'faint'] += `M${x.toFixed(1)},${y.toFixed(1)}h0`;
        }
        data.push({ id: node.id, count, paths });
      });
      const groups = layer.selectAll('g.tau-landed').data(data, d => d.id).enter().append('g').attr('class', 'tau-landed')
        .attr('data-node-id', d => d.id).attr('data-count', d => d.count);
      const grow = this.landedGrow || 1;
      groups.append('path').attr('class', 'tau-landed-glow').attr('d', d => d.paths.bright).attr('vector-effect', 'non-scaling-stroke')
        .attr('data-width', 4.2).attr('stroke-width', 4.2 * grow);
      [['bright', 1.8], ['medium', 1.2], ['faint', .8]].forEach(([shine, width]) => groups.append('path').attr('class', 'tau-landed-star tau-landed-' + shine)
        .attr('d', d => d.paths[shine]).attr('vector-effect', 'non-scaling-stroke').attr('data-width', width).attr('stroke-width', width * grow));
    }

    setProgress(values) {
      if (!this.universe) return this;
      const progress = values instanceof Map ? values : new Map(Object.entries(values || {}));
      progress.forEach((value, id) => {
        const node = this.universe.byId.get(id);
        if (!node) return;
        if (value && typeof value === 'object') { node.progress = value.progress; node.progressLabel = value.progressLabel; if ('unlocked' in value) node.unlocked = value.unlocked; } else node.progress = value;
      });
      this.layers.constellation.selectAll('*').remove(); this.layers.star.selectAll('*').remove(); this.layers.artefact.selectAll('*').remove();
      this.layers.roadmapDot.selectAll('*').remove(); this.layers.starArea.selectAll('*').remove();
      if (this.drawn) this.drawn.roadmaps = this.drawn.stars = null;
      this.paintDust();
      this.scheduleRender();
      return this;
    }

    setReferences(show) { this.showReferences = !!show; this.scheduleRender(); return this; }

    // ----- static scenery ---------------------------------------------------
    drawField() {
      const bounds = this.universe.bounds, field = this.layers.field;
      const stars = Array.from({ length: 64 }, (_, index) => ({
        x: bounds.x + (((index * 619 + 89) % 2017) / 2017) * bounds.w, y: bounds.y + (((index * 383 + 53) % 1877) / 1877) * bounds.h,
        r: index % 23 === 0 ? 1.4 : index % 7 === 0 ? .9 : .5, opacity: index % 11 === 0 ? .4 : index % 3 === 0 ? .22 : .12 }));
      field.selectAll('circle').data(stars).enter().append('circle').attr('class', 'tau-field').attr('cx', d => d.x).attr('cy', d => d.y).attr('r', d => d.r).attr('fill', '#c7d3df').attr('opacity', d => d.opacity);
      // The sector map's guides: rings at whole distances from Mathlib, named at the top, and rules between sectors.
      const guides = this.universe.guides;
      if (!guides) return;
      field.selectAll('circle.tau-distance-ring').data(guides.rings).enter().append('circle').attr('class', 'tau-distance-ring').attr('cx', 0).attr('cy', 0)
        .attr('r', d => d.radius).attr('fill', 'none').attr('stroke', ACCENT).attr('vector-effect', 'non-scaling-stroke').attr('stroke-width', 1)
        .attr('stroke-opacity', d => d.distance % 2 ? .05 : .1);
      field.selectAll('line.tau-sector-rule').data(guides.rules).enter().append('line').attr('class', 'tau-sector-rule')
        .attr('x1', d => Math.cos(d.angle) * guides.inner).attr('y1', d => Math.sin(d.angle) * guides.inner)
        .attr('x2', d => Math.cos(d.angle) * guides.outer).attr('y2', d => Math.sin(d.angle) * guides.outer)
        .attr('stroke', ACCENT).attr('vector-effect', 'non-scaling-stroke').attr('stroke-width', 1).attr('stroke-opacity', d => d.major ? .16 : .06);
      // The rings are named along the rule between categories nearest the top, where no roadmap lies.
      const offTop = angle => Math.abs(Math.atan2(Math.sin(angle + Math.PI / 2), Math.cos(angle + Math.PI / 2)));
      const along = guides.rules.filter(rule => rule.major).reduce((best, rule) => offTop(rule.angle) < offTop(best.angle) ? rule : best, { angle: -Math.PI / 2 }).angle;
      field.selectAll('text.tau-ring-label').data(guides.rings.filter(ring => ring.distance % 2 === 0)).enter().append('text').attr('class', 'tau-ring-label')
        .attr('x', d => Math.cos(along) * d.radius).attr('y', d => Math.sin(along) * d.radius).attr('dx', '.4em').attr('dy', '-.35em')
        .attr('fill', '#8a97a5').attr('opacity', .75).text(d => 'zone ' + d.distance);
    }

    // Mathlib at the centre as the sun: a disc that darkens towards its rim,
    // a faint corona, light granulation and two small spots. It is the one
    // object in the atlas drawn with gradients.
    drawCore() {
      const core = this.universe.core, layer = this.layers.core;
      if (!core) return;
      const r = core.r, g = layer.append('g').attr('class', 'tau-core').attr('data-node-id', core.id).attr('transform', `translate(${core.x},${core.y})`);
      g.append('circle').attr('class', 'tau-core-corona').attr('r', r * 2.1).attr('fill', `url(#${this.id}-corona)`);
      g.append('circle').attr('class', 'tau-core-disc').attr('r', r).attr('fill', `url(#${this.id}-sun)`);
      // Granulation: faint bright cells, placed the same way every time.
      let seed = 20260921;
      const next = () => (seed = seed * 16807 % 2147483647) / 2147483647;
      for (let i = 0; i < 90; i++) {
        const angle = next() * 2 * Math.PI, reach = Math.sqrt(next()) * r * .9;
        g.append('circle').attr('class', 'tau-core-granule').attr('cx', (Math.cos(angle) * reach).toFixed(2)).attr('cy', (Math.sin(angle) * reach).toFixed(2))
          .attr('r', (r * (.025 + .035 * next())).toFixed(2)).attr('fill', '#fff4cc').attr('opacity', (.08 + .1 * next()).toFixed(3));
      }
      [[-.36, .22, .075], [.3, -.32, .05]].forEach(([x, y, size]) => {
        g.append('circle').attr('class', 'tau-core-spot').attr('cx', x * r).attr('cy', y * r).attr('r', size * r * 1.8).attr('fill', '#b8621f').attr('opacity', .35);
        g.append('circle').attr('class', 'tau-core-spot').attr('cx', x * r).attr('cy', y * r).attr('r', size * r).attr('fill', '#7a3510').attr('opacity', .6);
      });
      g.append('title').text('Mathlib: the formalised baseline. Subjects and roadmaps lie farther out the more theory must be built before their targets can be stated and proved.');
      if (!this.universe.disk) return;
      // The sun opens the Mathlib disk: a hover a little, a click fully, a second click closes it (setDisk).
      const graph = this;
      g.append('circle').attr('class', 'tau-core-hit').attr('r', r * 2.1).attr('tabindex', 0).attr('role', 'button')
        .on('mouseenter', () => { if (!graph.isCoarse && graph.diskState === 'closed') graph.setDisk('peek'); })
        .on('mouseleave', () => { if (graph.diskState === 'peek') graph.setDisk('closed'); })
        .on('click', () => { d3.event.stopPropagation(); if (Date.now() < graph.suppressClicksUntil) return; graph.toggleDisk(); })
        .on('keydown', () => { if (d3.event.key !== 'Enter' && d3.event.key !== ' ') return; d3.event.preventDefault(); d3.event.stopPropagation(); graph.toggleDisk(); })
        .append('title').text('Mathlib: click to open its key definitions and theorems, each as far from the centre as the Mathlib needed to state and prove it. Click again to close.');
      this.labelCore();
    }

    labelCore() {
      const open = this.diskState === 'open';
      this.layers.core.select('.tau-core-hit').attr('aria-expanded', String(open)).attr('aria-label', open ? 'Close the Mathlib disk' : 'Open the Mathlib disk');
    }

    // ----- the Mathlib disk -------------------------------------------------------
    // Hidden at rest, so the map is the live one. Flat like every mark but the sun: a faint fill, faint rules between
    // its areas, and the rest of Mathlib as dust. Its items are drawn by render, as the camera reaches them.
    drawDisk() {
      const layer = this.layers.disk, disk = this.universe.disk;
      layer.selectAll('*').remove();
      this.diskGroup = null;
      if (this.drawn) this.drawn.disk = null;
      if (!disk) return;
      this.diskState = this.diskState || 'closed';
      const scale = this.diskState === 'open' ? 1 : this.diskState === 'peek' ? DISK_PEEK : 0;
      const g = layer.append('g').attr('class', 'tau-disk').attr('data-state', this.diskState).attr('transform', `scale(${scale})`)
        .attr('opacity', this.diskState === 'peek' ? .75 : 1).attr('display', scale ? null : 'none');
      g.append('circle').attr('class', 'tau-disk-base').attr('r', disk.outer).attr('fill', DISK_FILL).attr('fill-opacity', .045);
      // A rule between neighbouring areas, stronger between categories than between the areas of one.
      const order = disk.sectors.slice().sort((a, b) => a.a0 - b.a0);
      const rules = order.map((s, index) => {
        const before = order[(index + order.length - 1) % order.length], end = index ? before.a1 : before.a1 - Math.PI * 2;
        return { angle: (end + s.a0) / 2, major: !s.code || s.code !== before.code };
      });
      g.selectAll('line.tau-disk-rule').data(rules).enter().append('line').attr('class', 'tau-disk-rule')
        .attr('x1', d => Math.cos(d.angle) * disk.inner).attr('y1', d => Math.sin(d.angle) * disk.inner)
        .attr('x2', d => Math.cos(d.angle) * disk.outer).attr('y2', d => Math.sin(d.angle) * disk.outer)
        .attr('stroke', ACCENT).attr('vector-effect', 'non-scaling-stroke').attr('stroke-width', 1).attr('stroke-opacity', d => d.major ? .14 : .06);
      const dust = g.append('g').attr('class', 'tau-disk-dust');
      [[0, 1, .32], [1, 1.4, .45], [2, 1.9, .62]].forEach(([cls, width, opacity]) => dust.append('path')
        .attr('d', this.speckPath(disk.dust.filter(p => p.cls === cls))).attr('stroke', DUST).attr('stroke-opacity', opacity)
        .attr('vector-effect', 'non-scaling-stroke').attr('stroke-width', width));
      g.append('g').attr('class', 'tau-disk-items');
      this.diskGroup = g;
    }

    // Open ('open'), open a little ('peek') or close ('closed') the disk, growing it out of the sun and back.
    setDisk(state, animate = true) {
      const disk = this.universe && this.universe.disk, g = this.diskGroup;
      if (!disk || !g || !['closed', 'peek', 'open'].includes(state)) return this;
      this.diskState = state;
      const scale = state === 'open' ? 1 : state === 'peek' ? DISK_PEEK : 0;
      const still = !animate || (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
      // An animation ends exactly at its scale (d3 leaves its interpolation's rounding behind).
      const finish = () => { this.diskAnimating = false; g.attr('transform', `scale(${scale})`); if (this.diskState === 'closed') g.attr('display', 'none'); this.scheduleRender(); };
      g.interrupt().attr('data-state', state);
      if (scale) g.attr('display', null);
      this.diskAnimating = !still;
      if (still) { g.attr('transform', `scale(${scale})`).attr('opacity', state === 'peek' ? .75 : 1); finish(); }
      else g.transition().duration(DISK_TIMES[state]).ease(d3.easeCubicOut).attr('transform', `scale(${scale})`).attr('opacity', state === 'peek' ? .75 : 1)
        .on('end', finish).on('interrupt', () => { this.diskAnimating = false; });
      // The rules between the map's sectors start at the disk's rim while it is open.
      const guides = this.universe.guides;
      if (guides) {
        const inner = state === 'open' ? Math.max(guides.inner, disk.outer) : guides.inner;
        const rules = this.layers.field.selectAll('line.tau-sector-rule');
        (still ? rules.interrupt() : rules.transition().duration(DISK_TIMES[state])).attr('x1', d => Math.cos(d.angle) * inner).attr('y1', d => Math.sin(d.angle) * inner);
      }
      this.labelCore();
      this.svg.classed('tau-disk-open', state === 'open');
      this.scheduleRender();
      return this;
    }

    // A click on the sun: open the disk and frame it, or close it and return to the opening view.
    toggleDisk() {
      if (this.diskState === 'open') {
        // A Mathlib item's panel closes with the disk: the item is no longer on the map.
        const selected = this.selectedId && this.universe.byId.get(this.selectedId);
        if (selected && selected.level === 'mathlib') this.select(null, true);
        this.setDisk('closed'); this.fitAll(true);
      }
      else { this.setDisk('open'); this.zoomToDisk(true); }
      return this;
    }

    diskTransform() {
      const disk = this.universe.disk, core = this.universe.core, reserve = this.width < 600 ? 56 : this.height < 400 ? 24 : 0;
      const k = Math.max(.015, Math.min(this.width, this.height - reserve) / (2 * disk.outer * 1.06));
      return d3.zoomIdentity.translate(this.width / 2 - core.x * k, (this.height - reserve) / 2 - core.y * k).scale(k);
    }

    // After the chart changes shape (a panel opening beside it), the point at its centre stays there, at the same scale.
    keepCentreFrom(before) {
      const t = this.transform, cx = (before.width / 2 - t.x) / t.k, cy = (before.height / 2 - t.y) / t.k;
      this.zoomHost.call(this.zoom.transform, d3.zoomIdentity.translate(this.width / 2 - cx * t.k, this.height / 2 - cy * t.k).scale(t.k));
      return this;
    }

    zoomToDisk(animate) { return this.universe && this.universe.disk ? this.travel(this.diskTransform(), animate !== false) : this; }

    // The disk's items the camera can see, and their names: the landmarks once the disk is open, the header items
    // once it overfills the chart; the most important named first, as the label system finds them room.
    collectDisk(k, rect, labels, active, T) {
      const disk = this.universe.disk;
      if (!disk || !this.diskGroup || !this.diskState || this.diskState === 'closed') return [];
      const open = this.diskState === 'open', scale = open ? 1 : DISK_PEEK;
      const fine = open && disk.outer * k >= Math.min(this.width, this.height) * 1.05;
      const inView = d => d.x * scale + 12 / k > rect.x && d.x * scale - 12 / k < rect.x + rect.w && d.y * scale + 12 / k > rect.y && d.y * scale - 12 / k < rect.y + rect.h;
      const items = disk.items.filter(d => (d.tier === 1 || fine || d.id === active) && inView(d));
      if (!open || this.diskAnimating) return items;
      const chart = this.visibleRect(0), centred = (x, y) => x >= chart.x && x <= chart.x + chart.w && y >= chart.y && y <= chart.y + chart.h;
      disk.sectors.forEach(s => {
        // A slice Mathlib has nothing in is not named on the disk.
        if (!s.items) return;
        const middle = (s.a0 + s.a1) / 2;
        if ((s.a1 - s.a0) * disk.outer * .9 * k < (T.small ? 30 : 48)) return;
        const spots = [.95, .88, .8, .7, .6].map(f => ({ x: Math.cos(middle) * disk.outer * f, y: Math.sin(middle) * disk.outer * f + 3.5 / k, above: false, anchor: 'middle' }))
          .filter(spot => centred(spot.x, spot.y));
        if (!spots.length) return;
        // A category is named with its arXiv identifier (math.RA), as on the map; a finer area of one by its name.
        const named = [(s.short || s.label).toUpperCase(), ...(s.sectorId === s.code ? [s.code] : [])];
        labels.push({ id: 'disksector:' + s.id, nodeId: s.id, kind: 'disksector', x: spots[0].x, y: spots[0].y, lines: named,
          font: T.small ? 9 : 10, anchor: 'middle', above: false, priority: 95 + Math.min(20, s.items / 50), active: false, alternatives: spots.slice(1) });
      });
      const chosen = d => d.id === this.selectedId ? 2 : d.id === active ? 1 : 0;
      items.filter(d => centred(d.x, d.y)).sort((a, b) => chosen(b) - chosen(a) || a.tier - b.tier || b.importance - a.importance).slice(0, 180).forEach(d => {
        const font = d.tier === 1 ? 10.5 : 9.5, gap = 5 / k;
        labels.push({ id: 'mathlib:' + d.id, nodeId: d.id, kind: 'mathlib', landmark: d.tier === 1, x: d.x + gap, y: d.y + 3.5 / k, lines: d.tier === 1 ? wrapText(d.title, 28, 2) : [leanLabelOf(d.name)], font,
          anchor: 'start', above: false, priority: (d.tier === 1 ? 30 : 10) + Math.min(9, d.importance) + 150 * chosen(d), active: active === d.id, chosen: chosen(d) > 0,
          alternatives: [{ x: d.x - gap, y: d.y + 3.5 / k, above: false, anchor: 'end' }, { x: d.x, y: d.y + 14 / k, above: false, anchor: 'middle' },
            { x: d.x, y: d.y - 6 / k, above: true, anchor: 'middle' }] });
      });
      return items;
    }

    // Each item a star that keeps its size on screen, growing a little as the camera closes in (DISK_STAR): a landmark
    // brighter the more important it is, a header's item faint. A wide clear stroke round it takes a finger's tap.
    // An item's star depends on its data (fixed), on how much it has grown (diskGrow: the scale against the disk's
    // framing scale, held at 1 below it and at 2.2 from about 4.84 times it), the ring's radius also on the scale, and
    // both on what is highlighted and selected. What the last frame drew the items for is kept (drawn.disk, which
    // paintHighlight keeps up to date and drawDisk empties): the same items for the same scale and highlight (the camera
    // still) are not touched; other items for the same (a pan) are joined, and only the new ones written; a new scale at
    // which the stars have not grown (a zoom where the growth is held) writes only the rings' radius; anything else every
    // item's size and ring, where its value differs (paintDiskItems).
    renderDiskItems(items, k, active) {
      const layer = this.diskGroup ? this.diskGroup.select('g.tau-disk-items') : null;
      if (!layer) return;
      const drawn = this.drawn || (this.drawn = {}), last = drawn.disk, diskK = this.universe.disk ? this.diskTransform().k : null, grow = this.diskGrow(k);
      const now = { items, k, diskK, grow, active, selectedId: this.selectedId, layer: layer.node() };
      const same = !!last && last.layer === now.layer && last.diskK === diskK && last.active === active && last.selectedId === now.selectedId;
      const kept = same && last.k === k, grown = !same || last.grow !== grow;
      drawn.disk = now;
      if (kept && last.items.length === items.length && last.items.every((d, i) => d === items[i])) return;
      const join = layer.selectAll('g.tau-disk-item').data(items, d => d.id);
      join.exit().remove();
      const enter = join.enter().append('g').attr('class', 'tau-disk-item tau-node').attr('data-node-id', d => d.id).attr('data-level', 'mathlib')
        .attr('tabindex', 0).attr('role', 'button').attr('aria-label', d => normalizeText(d.title) + (d.theorem ? '. Mathlib theorem' : '. Mathlib definition'));
      ['tau-disk-hit', 'tau-disk-halo', 'tau-disk-glow', 'tau-disk-core'].forEach(name => enter.append('path').attr('class', name).attr('vector-effect', 'non-scaling-stroke')
        .attr('d', d => `M${d.x.toFixed(2)},${d.y.toFixed(2)}${name === 'tau-disk-hit' ? 'l0.001,0.001' : 'h0'}`));
      enter.select('.tau-disk-hit').attr('stroke-width', 14);
      enter.selectAll('.tau-disk-halo, .tau-disk-glow').attr('stroke', d => DISK_STAR[d.theorem ? 'theorem' : 'definition'].glow);
      enter.select('.tau-disk-core').attr('stroke', d => DISK_STAR[d.theorem ? 'theorem' : 'definition'].core);
      this.bindInteractions(enter);
      this.paintDiskItems(enter, k, active, 'new');
      // Where only the scale changed, only the rings there are (the item highlighted, the one selected) change.
      if (!kept) this.paintDiskItems(grown ? join : join.filter(function () { return this.children.length > 4; }), k, active, grown ? 'size' : 'ring');
    }

    // How much the disk's stars have grown at scale k: from 1 at the disk's framing scale to 2.2.
    diskGrow(k) {
      return this.universe.disk ? Math.max(1, Math.min(2.2, Math.sqrt(k / this.diskTransform().k))) : 1;
    }

    // A disk item's star: its size follows the zoom and the highlight. Its ring (circle.tau-disk-ring, its last child)
    // is there only while the item is highlighted or selected: made when it becomes either, its radius following the
    // scale, and removed when it is neither. What is written: 'new' (an item just made) everything, the opacities too,
    // which follow only the item's tier; 'size' (by default) the widths, and the ring made, sized or removed; 'ring' the
    // ring's radius only (the stars have not grown and the highlight and selection are the same).
    paintDiskItems(all, k, active, part) {
      const grow = this.diskGrow(k), fresh = part === 'new', size = part !== 'ring';
      // A glow that fades: a brighter ring close round the core and a very faint one beyond, as flat strokes.
      const core = d => diskCoreWidth(d, grow, active);
      // Item by item, child by child (hit, halo, glow, core, ring), each element's writes in the order they always had;
      // a value is written only where it differs from the element's (writeAttr), so a new item gets them all.
      const selectedId = this.selectedId;
      all.each(function (d) {
        const [, halo, glow, star] = this.children, landmark = d.tier === 1, width = core(d), shows = d.id === active || d.id === selectedId;
        let ring = this.children[4];
        if (size) {
          writeAttr(star, 'stroke-width', width); if (fresh) writeAttr(star, 'stroke-opacity', landmark ? 1 : .8);
          writeAttr(glow, 'stroke-width', width * 2); if (fresh) writeAttr(glow, 'stroke-opacity', landmark ? .3 : .18);
          writeAttr(halo, 'stroke-width', width * 3.4); if (fresh) writeAttr(halo, 'stroke-opacity', landmark ? .09 : 0);
        }
        if (ring && !shows) { ring.remove(); return; }
        if (!ring && shows) {
          // As the ring every item had: the same attributes, in the same order.
          ring = this.appendChild(document.createElementNS(SVG_NS, 'circle'));
          [['class', 'tau-disk-ring'], ['cx', d.x], ['cy', d.y], ['stroke', ACCENT], ['vector-effect', 'non-scaling-stroke'], ['stroke-width', 1.5]].forEach(([name, value]) => ring.setAttribute(name, value));
        }
        if (ring) { writeAttr(ring, 'r', (width * 1.6 + 3) / k); writeAttr(ring, 'opacity', 1); }
      });
    }

    dustPath(points, radius) {
      return points.map(p => `M${(p.x + radius).toFixed(1)},${p.y.toFixed(1)}a${radius},${radius} 0 1,0 ${-2 * radius},0a${radius},${radius} 0 1,0 ${2 * radius},0`).join('');
    }

    // Specks that keep their size on screen: each a round cap on a stroke of no length.
    speckPath(points) {
      return points.map(p => `M${p.x.toFixed(1)},${p.y.toFixed(1)}h0`).join('');
    }

    drawGalaxies() {
      const galaxies = this.layers.galaxy.selectAll('g.tau-galaxy').data(this.universe.galaxies, d => d.id).enter().append('g')
        .attr('class', 'tau-galaxy').attr('data-node-id', d => d.id);
      galaxies.filter(d => !d.outline).append('ellipse').attr('class', 'tau-galaxy-disc').attr('cx', d => d.x).attr('cy', d => d.y).attr('rx', d => d.rx).attr('ry', d => d.ry)
        .attr('fill', '#9db3c9').attr('opacity', .014);
      // A sector is tinted faintly over its wedge, so that the sectors read as contiguous regions round Mathlib.
      galaxies.filter(d => d.outline).append('path').attr('class', 'tau-galaxy-disc').attr('d', d => d.outline).attr('fill', '#9db3c9').attr('opacity', .022);
      // Two dust fields per area: a coarse one that reads as a galaxy from far
      // away and a fine one that stays as a faint background inside it. Each
      // brightness class is one path, so an area costs six elements, not
      // hundreds. The dust takes the area's progress colour.
      const graph = this;
      galaxies.each(function (galaxy) {
        const g = d3.select(this), far = g.append('g').attr('class', 'tau-dust tau-dust-far'), near = g.append('g').attr('class', 'tau-dust tau-dust-near');
        // A sector's dust is specks of a fixed size on screen (speckPath): as the camera closes in they draw apart
        // round the roadmaps, keeping the sector's progress colours, rather than swell into blots that hide them.
        const farRadius = Math.max(3, Math.max(galaxy.rx, galaxy.ry) * .019), nearRadius = Math.max(.4, Math.max(galaxy.rx, galaxy.ry) * .0018);
        [0, 1, 2].forEach(cls => {
          const points = galaxy.dust.filter(p => p.cls === cls), sparse = points.filter((_, index) => index % 3 === 0);
          if (galaxy.sector) {
            far.append('path').attr('class', 'tau-dust-path tau-dust-speck').attr('data-class', cls).attr('d', graph.speckPath(points)).attr('vector-effect', 'non-scaling-stroke');
            near.append('path').attr('class', 'tau-dust-path tau-dust-speck').attr('data-class', cls).attr('d', graph.speckPath(sparse)).attr('vector-effect', 'non-scaling-stroke');
            return;
          }
          far.append('path').attr('class', 'tau-dust-path').attr('data-class', cls).attr('d', graph.dustPath(points, farRadius * (cls === 2 ? 1.2 : cls === 1 ? .95 : .7)));
          near.append('path').attr('class', 'tau-dust-path').attr('data-class', cls).attr('d', graph.dustPath(sparse, nearRadius * (cls === 2 ? 1.3 : 1)));
        });
      });
      this.paintDust();
      galaxies.filter(d => !d.outline).append('ellipse').attr('class', 'tau-ring tau-galaxy-ring').attr('cx', d => d.x).attr('cy', d => d.y).attr('rx', d => d.rx).attr('ry', d => d.ry)
        .attr('fill', 'none').attr('stroke', ACCENT).attr('vector-effect', 'non-scaling-stroke').attr('stroke-width', 1).attr('opacity', 0);
      galaxies.filter(d => d.outline).append('path').attr('class', 'tau-ring tau-galaxy-ring').attr('d', d => d.outline)
        .attr('fill', 'none').attr('stroke', ACCENT).attr('vector-effect', 'non-scaling-stroke').attr('stroke-width', 1).attr('opacity', 0);
      const routes = this.layers.route.selectAll('path').data(this.universe.routes).enter().append('path').attr('class', 'tau-route tau-sector-route')
        .attr('data-source-area', d => d.source).attr('data-target-area', d => d.target).attr('data-strong', d => String(!!d.strong))
        .attr('d', d => d.path).attr('vector-effect', 'non-scaling-stroke').attr('stroke-width', d => .7 + Math.min(1, Math.log1p(d.dependencies) * .18)).attr('opacity', 0);
      routes.append('title').text(d => `${d.source} ↔ ${d.target}: ${d.dependencies} roadmap prerequisite links`);
      // Each area's group, and the routes at each area, for the highlight (paintHighlight).
      this.galaxyNodes = new Map(); galaxies.each(function (d) { graph.galaxyNodes.set(d.id, this); });
      this.routesByArea = new Map();
      routes.each(function (d) { [d.source, d.target].forEach(id => { const list = graph.routesByArea.get(id); if (!list) graph.routesByArea.set(id, [this]); else if (!list.includes(this)) list.push(this); }); });
    }

    paintDust() {
      this.layers.galaxy.selectAll('g.tau-galaxy').each(function (galaxy) {
        const lit = hasProgress(galaxy), colour = lit ? accentOf(galaxy) : DUST;
        const base = lit ? .4 + .45 * (progressValue(galaxy.progress) / 100) : .34;
        // A speck is a stroke, coloured as the other dust is filled.
        d3.select(this).selectAll('.tau-dust-path').attr('fill', function () { return this.classList.contains('tau-dust-speck') ? 'none' : colour; })
          .attr('stroke', function () { return this.classList.contains('tau-dust-speck') ? colour : null; }).attr('opacity', function () {
          const cls = Number(this.getAttribute('data-class')); return Math.min(.95, base * (cls === 2 ? 1.5 : cls === 1 ? 1 : .5));
        });
      });
    }

    // ----- level of detail ---------------------------------------------------
    // One frame callback draws what changed since the last frame: the whole scene (render) when anything but the
    // highlight changed, else only the highlight (paintHighlight). Pointer, focus and link events ask for the second.
    // The map's SVG and the names' SVG reach a margin (overscan) beyond the chart's box, which clips it. Their viewBox
    // starts at (-left, -top): user unit (0, 0) stays at the box's top-left corner and every calculation in screen space
    // still holds. The margins are the largest that keep each SVG's raster within OVERSCAN_BUDGET times the box's device
    // pixels with no side over OVERSCAN_SIDE device pixels (29% of the box's width and height on each side at 2.5 times),
    // and within OVERSCAN_AREA device pixels in all.
    // On a side where the map at this scale ends within that, the margin reaches just past the map, and a slide that
    // way is not limited: there is nothing more to draw there. When the whole map fits, every side is so, and a pan at
    // this scale never rebases. The SVGs reach beyond the box only while a drag slides (wide): only then are the marks
    // culled with the whole surface (sceneRect, cullRect), so that the margins show what lies there; the names keep their
    // own rules (they are placed on the chart only). Settled, and in any other camera change, the SVGs are the box, as
    // without the overscan: a margin, even empty, made a wheel zoom's frames slower. The margins follow the camera at
    // each render (fitOverscan). A box under 160 pixels either way (the fit case) has no overscan, as before; nor has an
    // engine without overflow: clip.
    setOverscan(on) {
      // clip, not hidden: a box that hides its overflow can still be scrolled, and focusing a mark in the margin (Tab) would
      // scroll it, map and stars and all. Where clip is unknown, the SVGs keep to the box and a pan draws every frame.
      this.overscanOn = !!on && !!(window.CSS && CSS.supports && CSS.supports('overflow', 'clip'));
      const style = this.container.style;
      if (this.overscanOn) style.setProperty('overflow', 'clip');
      else if (this.containerOverflow[0]) style.setProperty('overflow', this.containerOverflow[0], this.containerOverflow[1]); else style.removeProperty('overflow');
      this.fitOverscan();
    }
    // The margins of a wide scene at the present camera (left, right, top, bottom, in pixels), whether each reaches past the
    // map (whole), and whether the box's own raster is over OVERSCAN_AREA (boxOver: then every margin is 0).
    overscanMargins() {
      const W = this.width, H = this.height;
      const ratio = window.devicePixelRatio || 1, side = OVERSCAN_SIDE / ratio, area = OVERSCAN_AREA / (ratio * ratio);
      const f = Math.max(0, Math.min((Math.sqrt(OVERSCAN_BUDGET) - 1) / 2, (side / W - 1) / 2, (side / H - 1) / 2, (Math.sqrt(area / (W * H)) - 1) / 2)), cap = [Math.floor(W * f), Math.floor(W * f), Math.floor(H * f), Math.floor(H * f)];
      // How far the map reaches beyond each side of the box (left, right, top, bottom), in pixels.
      const e = this.mapExtent(), t = this.transform, k = t.k, pad = 64;
      // Rounded up to 128 pixels, so that a zoom does not resize the SVGs at every step.
      const need = e ? [-(e.x0 * k + t.x), e.x1 * k + t.x - W, -(e.y0 * k + t.y), e.y1 * k + t.y - H].map(v => Math.max(0, Math.ceil((v + pad) / 128) * 128)) : null;
      const sw = need ? W + need[0] + need[1] : Infinity, sh = need ? H + need[2] + need[3] : Infinity;
      const sides = need && sw <= side && sh <= side && sw * sh <= OVERSCAN_BUDGET * W * H && sw * sh <= area ? need : cap.map((c, i) => need ? Math.min(c, need[i]) : c);
      return { left: sides[0], right: sides[1], top: sides[2], bottom: sides[3], whole: sides.map((s, i) => !!need && s >= need[i]), boxOver: W * H > area };
    }
    fitOverscan() {
      const W = this.width, H = this.height, m = this.overscanOn && this.wide ? this.overscanMargins() : null;
      this.overscan = m;
      const key = [W, H].concat(m ? [m.left, m.right, m.top, m.bottom] : []).join(), drawn = this.overscanKey;
      if (key === drawn) return;
      this.overscanKey = key;
      const l = m ? m.left : 0, r = m ? m.right : 0, tp = m ? m.top : 0, bt = m ? m.bottom : 0, viewBox = [-l, -tp, W + l + r, H + tp + bt].join(' ');
      this.svg.attr('viewBox', viewBox); this.above.attr('viewBox', viewBox);
      [this.svg, this.above].forEach(surface => m
        ? surface.style('position', 'absolute').style('left', -l + 'px').style('top', -tp + 'px').style('width', W + l + r + 'px').style('height', H + tp + bt + 'px')
        : surface.style('left', surface === this.svg ? null : 0).style('top', surface === this.svg ? null : 0).style('width', '100%').style('height', '100%'));
      // Without margins, each SVG's style is what it was before the overscan (the map's had no position, left or top).
      if (!m) this.svg.style('position', null);
    }
    // Where the map has anything to draw, in its own units: the areas as they are culled (their ellipse 1.2 times and
    // 64 units), the roadmaps, the guides' rings, the disk, Mathlib's corona and the bounds the background is sprinkled in.
    mapExtent() {
      const u = this.universe;
      if (!u) return null;
      if (this.extentOf === u) return this.extent;
      let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
      const add = (x, y, r) => { if (!Number.isFinite(x) || !Number.isFinite(y)) return; r = r || 0; x0 = Math.min(x0, x - r); x1 = Math.max(x1, x + r); y0 = Math.min(y0, y - r); y1 = Math.max(y1, y + r); };
      if (u.bounds) { add(u.bounds.x, u.bounds.y); add(u.bounds.x + u.bounds.w, u.bounds.y + u.bounds.h); }
      u.galaxies.forEach(g => add(g.x, g.y, Math.max(g.rx, g.ry) * 1.2 + 64));
      u.constellations.forEach(c => add(c.x, c.y, c.r));
      if (u.guides) add(0, 0, Math.max(u.guides.outer || 0, ...u.guides.rings.map(ring => ring.radius)));
      if (u.disk) add(0, 0, u.disk.outer);
      if (u.core) add(u.core.x, u.core.y, u.core.r * 3);
      this.extentOf = u; this.extent = Number.isFinite(x0) ? { x0, y0, x1, y1 } : null;
      return this.extent;
    }
    // The part of the map the marks are culled with (cullRect): the view and 15% of it on every side; while a drag slides
    // (wide), the whole surface where its margins reach farther (sceneRect), kept as the scene's cover at each render; once
    // the drag is released and until the map is idle (releasePan), that same cover, so the marks drawn stay as they are.
    cullRect() { return !this.wide ? this.visibleRect(.15) : this.released && this.cover ? this.cover : this.sceneRect(); }
    sceneRect() {
      const r = this.visibleRect(.15), m = this.overscan;
      if (!m) return r;
      const t = this.transform, k = t.k, x0 = Math.min(r.x, (-m.left - t.x) / k), y0 = Math.min(r.y, (-m.top - t.y) / k);
      return { x: x0, y: y0, w: Math.max(r.x + r.w, (this.width + m.right - t.x) / k) - x0, h: Math.max(r.y + r.h, (this.height + m.bottom - t.y) / k) - y0 };
    }
    scheduleRender() { this.renderDue = true; this.settleDue = true; this.queueFrame(); }
    // A render that keeps a released drag's wide scene (render): the release's own, and a click's frames inside its window.
    scheduleReleaseRender() { this.renderDue = true; this.releaseDue = true; this.queueFrame(); }
    scheduleHighlight() { this.queueFrame(); }
    queueFrame() {
      if (this.renderScheduled || this.destroyed) return;
      this.renderScheduled = true;
      requestAnimationFrame(() => {
        this.renderScheduled = false; const full = this.renderDue; this.renderDue = false;
        if (full) { if (this.sliding()) this.rebase(true); this.render(); }
        else if (this.sliding()) this.highlightDeferred = true;  // drawn when the slide ends (rebase)
        else { this.highlightDeferred = false; this.paintHighlight(); }  // unslid (back at offset 0): drawn now
      });
    }

    // ----- sliding pan ------------------------------------------------------------
    // The camera the SVGs were last written for (this.slide: x, y, k) and the CSS offset they are slid by since (dx, dy).
    // A gesture's pan at the same scale slides while the offset stays inside the overscan less a lead for the next step;
    // otherwise, and at a scale change, a pinch (two fingers down, whatever its scale), a programmatic camera, a link
    // card open, the gesture's end, a resize, print, debugState() and exportSVG(), the SVGs are rebased: offset cleared,
    // the camera written, the scene drawn again. A wheel never slides: it always changes the scale.
    // While a gesture slides, the two SVGs are composited layers (will-change), kept through its rebases and dropped at
    // its end. A wheel zoom never gets them: a layer is rastered whole, overscan and all, where the page without one is
    // rastered only where the box shows it.
    // The margins hold the map only while a drag slides (wide): its first pan at an unchanged scale draws the scene once
    // with the whole surface, at once, and slides from there; its rebases draw the whole surface too. Released
    // (releasePan), its scene stays wide until the map has been idle for PAN_IDLE_MS (no press, no wheel, no travel): only
    // the names are placed again at the release; a drag begun meanwhile slides on from there, without a wide render, as
    // far as the marks drawn reach (the cover). Then (settlePan) the scene is drawn once more as it was before, for the
    // view and 15% of it. Settled, and in a wheel zoom, a travel, a key or a pinch, the scene is what it was without the
    // overscan. A press with no move draws nothing more.
    sliding() { return !!(this.slide && (this.slide.dx || this.slide.dy)); }
    slideTo(t, sourceEvent) {
      const base = this.slide, m = this.overscan, written = this.written;
      if (!sourceEvent || sourceEvent.type === 'wheel' || !this.overscanOn || this.selectedLinkId != null || (sourceEvent.touches && sourceEvent.touches.length > 1)) { this.endWide(); return false; }
      if (!this.wide) {
        // A press that moves a few pixels is a click (d3's clickDistance): it draws each frame as without the sliding pan,
        // and is never wide, so its end draws nothing more. Past that distance from where it began, the drag goes wide.
        const at = this.pressAt;
        if (!written || t.k !== written.k || (t.x === written.x && t.y === written.y) || !at || t.k !== at.k || Math.hypot(t.x - at.x, t.y - at.y) <= this.zoom.clickDistance()) return false;
        // Nor does it go wide where it could not slide: a box whose own raster is over OVERSCAN_AREA (no margin, and no
        // layer), or no side with a margin or past the map. Such a drag draws every frame, as without the overscan.
        const fit = this.overscanMargins();
        if (fit.boxOver || !(fit.left || fit.right || fit.top || fit.bottom || fit.whole.some(Boolean))) return false;
        this.wide = true; this.panStats.wide++;
        this.rebase(sourceEvent); this.renderDue = false; this.render();
        return true;
      }
      // A press inside a released drag's window that stays within the click distance is a click: its frames are drawn
      // for the camera, the scene kept wide (the marks culled with the cover, as the release drew them), with no slide
      // and no layers; its end re-arms the idle timer (releasePan). Past that distance it slides on from the cover.
      const at = this.pressAt;
      if (this.released && at && t.k === at.k && Math.hypot(t.x - at.x, t.y - at.y) <= this.zoom.clickDistance()) {
        this.rebase(sourceEvent); if (this.slide) this.slide.loose = true; this.scheduleReleaseRender();
        return true;
      }
      this.released = false;
      if (!base || !m || t.k !== base.k) { this.endWide(); return false; }
      const dx = t.x - base.x, dy = t.y - base.y, stepX = Math.abs(dx - base.dx), stepY = Math.abs(dy - base.dy);
      // A slide to the right shows the left margin, and so on; a margin that reaches past the map has no limit.
      const fits = (d, step, low, high, lowWhole, highWhole) => { if (!d) return true; const margin = d > 0 ? low : high; return (d > 0 ? lowWhole : highWhole) || Math.abs(d) <= margin - Math.min(margin / 2, 2 * step + 8); };
      if (!fits(dx, stepX, m.left, m.right, m.whole[0], m.whole[1]) || !fits(dy, stepY, m.top, m.bottom, m.whole[2], m.whole[3])) return false;
      // From a release's camera (loose: the marks were drawn for an earlier one), the marks drawn must reach as far too:
      // the cover's edges, in pixels beyond the box at the base camera, are the margins; one past the map has no limit.
      if (base.loose) {
        const c = this.cover, e = this.mapExtent(), k = base.k, pad = 64 / k;
        if (!c) return false;
        const L = -(c.x * k + base.x), R = (c.x + c.w) * k + base.x - this.width, T = -(c.y * k + base.y), B = (c.y + c.h) * k + base.y - this.height;
        const past = e ? [c.x <= e.x0 - pad, c.x + c.w >= e.x1 + pad, c.y <= e.y0 - pad, c.y + c.h >= e.y1 + pad] : [false, false, false, false];
        if (!fits(dx, stepX, L, R, past[0], past[1]) || !fits(dy, stepY, T, B, past[2], past[3])) return false;
      }
      // Whole device pixels: no blur while sliding; the error (under half a pixel) goes at the rebase.
      const ratio = window.devicePixelRatio || 1, ox = Math.round(dx * ratio) / ratio, oy = Math.round(dy * ratio) / ratio, css = `translate3d(${ox}px, ${oy}px, 0)`;
      this.layered(true);
      this.svg.node().style.transform = css; this.above.node().style.transform = css; this.slid = true;
      base.dx = dx; base.dy = dy;
      const stats = this.panStats; stats.slides++; stats.maxOffset = Math.max(stats.maxOffset, Math.abs(dx), Math.abs(dy));
      return true;
    }
    layered(on) {
      if (!this.layer === !on) return;
      this.layer = !!on; [this.svg, this.above].forEach(surface => surface.style('will-change', on ? 'transform' : null));
    }
    // The SVGs written for the present camera, unslid. A gesture's camera (not a wheel's) becomes the base for the slides
    // after it. The caller draws the scene; that also draws a highlight deferred while sliding (true is returned when one was).
    rebase(gesture) {
      if (this.sliding()) this.panStats.rebases++;
      if (this.slid) { this.svg.node().style.transform = ''; this.above.node().style.transform = ''; this.slid = false; }
      const t = this.transform;
      this.viewport.attr('transform', t); this.aboveViewport.attr('transform', t); this.written = { x: t.x, y: t.y, k: t.k };
      this.slide = gesture && gesture.type !== 'wheel' && this.overscanOn ? { x: t.x, y: t.y, k: t.k, dx: 0, dy: 0 } : null;
      const deferred = this.highlightDeferred; this.highlightDeferred = false;
      return deferred;
    }
    // Ends any slide: rebased, no longer a layer, and drawn at once (now) or in the next frame, for the view and 15% of it
    // (no longer wide). Drawn at once, the names are placed twice when the first placing measured new text (as the frame
    // after it would), so that debugState() in the middle of a drag reads what it reads once the drag has ended.
    settlePan(now) {
      this.layered(false);
      const wide = this.wide, released = this.released; this.endWide();
      if (!this.slide && !wide) return;
      const moved = this.sliding(), deferred = this.rebase(false);
      if (!moved && !deferred && !wide && !this.renderDue) return;
      if (wide && !released) this.settleNames = true;  // the release's render measures the names left out on estimates (renderLabels)
      if (released) this.panStats.idle++;
      if (!now) { this.scheduleRender(); return; }
      this.renderDue = false; this.render(); if (this.labelsDue) this.render();
    }
    // Also drops the layers: a wheel or a second finger in the middle of a slide ends it there, before the gesture's end.
    endWide() { this.layered(false); this.wide = false; this.released = false; this.cover = null; this.releaseDue = false; clearTimeout(this.idleTimer); this.idleTimer = 0; }
    // A gesture's end (d3's end event, also after a press without a move). A drag that slid wide is released: rebased at
    // its camera, no longer a layer, the scene still wide (the marks drawn, culled with the cover, stay as they are), and
    // drawn in the next frame for the names, which are placed for this camera, the ones left out on an estimated width
    // measured (renderLabels), and for any highlight deferred. Inside the box this is what a settled render shows; only
    // the margins, unseen, still hold marks. The map's scene is drawn narrow (settlePan) once it has been idle for
    // PAN_IDLE_MS; sooner by Tab (tabKey), debugState(), exportSVG(), print, a resize, a lost release (panLost), and by any
    // other full render (render): a wheel, a travel, a pinch, a selection, setUniverse.
    releasePan() {
      if (!this.wide || this.destroyed) { this.settlePan(false); return; }
      this.layered(false);
      const moved = this.sliding(), deferred = this.rebase({ type: 'release' }), fresh = !this.released;
      if (this.slide) this.slide.loose = true;
      this.released = true; this.panStats.released++;
      if (fresh || moved || deferred || this.renderDue) { this.settleNames = true; this.scheduleReleaseRender(); }
      clearTimeout(this.idleTimer);
      this.idleTimer = setTimeout(() => { this.idleTimer = 0; if (this.wide && this.released && !this.destroyed) this.settlePan(false); }, PAN_IDLE_MS);
    }

    // What is highlighted: the object pointed at or focused (or, on a touch screen, the one selected), whose name comes
    // first, whose links are drawn and whose ring shows.
    activeId() { return this.isCoarse ? (this.selectedId || this.hoveredId) : (this.hoveredId || this.selectedId); }
    // The object whose links are drawn: the pinned list's while a link chosen from it is selected, else the selected
    // object's, else the hovered one's; while the hover is a keyboard stop's focus, the active object's (activeId).
    linkOwnerId() {
      if (this.focusHover) return this.activeId();
      if (this.selectedLinkId && this.linkPin != null) return this.linkPin;
      return this.selectedId || this.hoveredId;
    }

    visibleRect(margin) {
      const k = this.transform.k, t = this.transform;
      const x0 = -t.x / k, y0 = -t.y / k, w = this.width / k, h = this.height / k;
      return { x: x0 - w * margin, y: y0 - h * margin, w: w * (1 + 2 * margin), h: h * (1 + 2 * margin) };
    }

    thresholds() {
      // Screen-space sizes at which each level becomes legible. A galaxy's
      // heading is only useful while the galaxy is smaller than the view.
      const small = this.width < 600 || this.height < 300;
      // Fields with several areas open (their areas are named instead of them)
      // once the camera is this many times closer than the overview.
      return { resolve: 18, constellationName: small ? 40 : 44, starName: small ? 46 : 54, system: 26, planetName: small ? 96 : 120, artefactName: small ? 150 : 180, small };
    }

    render() {
      if (!this.universe || this.destroyed) return;
      // Released, a drag's wide scene is drawn again only by the release itself (or a click's frames, slideTo): any other
      // render is a settled one, also when it falls in the same frame as the release's (a click's selection).
      const releasing = this.releaseDue && !this.settleDue; this.releaseDue = this.settleDue = false;
      if (this.wide && this.released && !releasing) { this.panStats.idle++; this.endWide(); this.rebase(false); }
      this.fitOverscan();
      if (this.wide && !this.released) this.cover = this.sceneRect();
      const k = this.transform.k, universe = this.universe;
      this.labelsDue = false;
      // What the frames before drew, layer by layer (this.drawn): a layer whose inputs are what they were is not written
      // again. Emptied when the layers are drawn afresh (setUniverse) and, for the marks, when they are removed (setProgress).
      const drawn = this.drawn || (this.drawn = {});
      // The distance rings' names keep one size on screen.
      if (drawn.ringFont !== k) { drawn.ringFont = k; this.layers.field.selectAll('text.tau-ring-label').attr('font-size', 10 / k); }
      const active = this.activeId();
      const activeNode = universe.byId.get(active) || null;
      const scene = this.collectScene(active);
      this.visible = scene;
      this.renderDiskItems(scene.disk, k, active);
      this.renderConstellations(scene.constellations, k, active);
      this.renderStars(scene.stars, k, active);
      this.renderPlanets(scene.planets, k, active);
      this.renderArtefacts(scene.artefacts, k, active);
      this.renderLabels(scene.labels, k);
      this.renderLinks(universe.byId.get(this.linkOwnerId()) || null, k);
      // The routes and the areas' rings follow only the object highlighted (paintHighlight keeps them up to date too).
      if (!('routes' in drawn) || drawn.routes !== activeNode) { drawn.routes = activeNode; this.paintRoutes(activeNode); }
      const galaxySelection = this.layers.galaxy.selectAll('g.tau-galaxy');
      if (!('galaxies' in drawn) || drawn.galaxies !== active) { drawn.galaxies = active; this.paintGalaxies(galaxySelection, active, activeNode); }
      // Coarse dust is for the far view only; it is gone before a galaxy fills
      // the chart, while the fine dust takes over as a faint background.
      // Each galaxy keeps its coarse dust, which carries its progress colours,
      // until it grows to fill most of the chart, on every screen alike. A
      // short chart (a phone held sideways) counts as 600 pixels, so the map at
      // desktop scale keeps its colours there too.
      const shorter = Math.max(600, Math.min(this.width, this.height)), size = g => g.w * k / shorter;
      // On the sector map the dust follows instead the size on screen of a typical roadmap, 30 units in radius. Its
      // specks never grow, so its colours can stay while the roadmaps are told apart: the coarse dust shrinks from the
      // overview's grain to a fine one as they grow to twelve pixels, and goes as they open into stars; the fine dust
      // stays faintly behind them.
      const radius = 30 * k, grain = 1 + .6 * Math.max(0, Math.min(1, (12 - radius) / 8));
      const farFade = g => g.sector ? Math.max(0, Math.min(1, (22 - radius) / 8)) : Math.max(0, Math.min(1, (1.1 - size(g)) / .6));
      // The fine dust rises before the coarse has faded, so a galaxy never dims in the hand-over.
      const nearFade = g => g.sector ? .34 * Math.max(0, Math.min(1, (radius - 2.5) / 2)) * Math.max(0, Math.min(1, (60 - radius) / 20))
        : .6 * Math.max(0, Math.min(1, (size(g) - .3) / .5)) * Math.max(0, Math.min(1, (9 - k) / 4));
      // The fades follow the scale and the chart's size; the specks' widths only the grain (the fine dust's never change).
      if (drawn.dustK !== k || drawn.dustShorter !== shorter) {
        drawn.dustK = k; drawn.dustShorter = shorter;
        // Most areas' fades are at an end (0 or 1) and stay there while the camera zooms: a value is written where it differs.
        galaxySelection.select('.tau-dust-far').each(function (g) { const fade = farFade(g); writeAttr(this, 'opacity', fade); writeAttr(this, 'display', fade > 0 ? null : 'none'); });
        galaxySelection.select('.tau-dust-near').each(function (g) { const fade = nearFade(g); writeAttr(this, 'opacity', fade); writeAttr(this, 'display', fade > 0 ? null : 'none'); });
      }
      if (drawn.grain !== grain) {
        drawn.grain = grain;
        galaxySelection.select('.tau-dust-far').selectAll('.tau-dust-speck').attr('stroke-width', function () { return [1.2, 1.6, 2][Number(this.getAttribute('data-class'))] * grain; });
      }
      if (!drawn.nearSpecks) { drawn.nearSpecks = true; galaxySelection.select('.tau-dust-near').selectAll('.tau-dust-speck').attr('stroke-width', .9); }
      // The landed pull requests' clouds are dense from far away: half as bright there, so the progress colours
      // still show through, and at full strength once the roadmaps can be told apart. Closer in their stars grow, up
      // to four and a half times, so that a roadmap's cloud stays in view round it as its stars draw apart.
      writeAttr(this.layers.landed.node(), 'opacity', .5 + .5 * Math.max(0, Math.min(1, (radius - 4) / 8)));
      const grow = Math.max(1, Math.min(4.5, Math.sqrt(k / .5)));
      if (grow !== this.landedGrow) {
        this.landedGrow = grow;
        this.layers.landed.selectAll('path').attr('stroke-width', function () { return Number(this.getAttribute('data-width')) * grow; });
      }
      // The open pull requests' stars follow the scale only (drawLive places them again when they change): those the cull
      // reaches that were written for another scale.
      this.positionLive(true);
      this.painted = this.paintedState(active);
    }

    // What the last frame drew from: the highlight, and what else decides the scene (paintHighlight redraws the whole
    // scene when any of that has changed since).
    paintedState(active) {
      const t = this.transform;
      return { active, owner: this.linkOwnerId(), liveRingId: this.liveRingId, hoveredId: this.hoveredId, hoveredLinkId: this.hoveredLinkId, selectedLinkId: this.selectedLinkId,
        scene: [this.universe, t.x, t.y, t.k, this.width, this.height, this.selectedId, this.showReferences, this.diskState, this.diskAnimating] };
    }

    // Only the highlight changed (the object pointed at or focused, the link pointed at or chosen): what render() would
    // change for that, and nothing else. The names are placed again when the highlighted object changed, since it is
    // named first; the marks of the objects highlighted before and now, the link layer, the areas' rings and the routes
    // are drawn again; nothing else in the scene is touched.
    paintHighlight() {
      if (!this.universe || this.destroyed) return;
      const was = this.painted, t = this.transform;
      const scene = was && was.scene, now = [this.universe, t.x, t.y, t.k, this.width, this.height, this.selectedId, this.showReferences, this.diskState, this.diskAnimating];
      if (!scene || scene.some((value, index) => value !== now[index])) { this.render(); return; }
      const active = this.activeId(), hovered = this.hoveredId, k = t.k, labels = this.labelsDue;
      const activeChanged = active !== was.active, hoverChanged = hovered !== was.hoveredId;
      const ringChanged = this.liveRingId !== was.liveRingId;
      if (!activeChanged && !hoverChanged && !labels && !ringChanged && this.hoveredLinkId === was.hoveredLinkId && this.selectedLinkId === was.selectedLinkId && this.linkOwnerId() === was.owner) return;
      this.labelsDue = false;
      const activeNode = this.universe.byId.get(active) || null;
      let diskDrawn = false;
      if (activeChanged || labels) {
        const visible = this.collectScene(active), before = this.visible ? this.visible.disk : [];
        this.visible = visible;
        // The disk draws the item highlighted even where it would not draw it otherwise (collectDisk).
        if (visible.disk.length !== before.length || visible.disk.some((d, i) => d !== before[i])) { this.renderDiskItems(visible.disk, k, active); diskDrawn = true; }
        this.renderLabels(visible.labels, k);
      }
      if (activeChanged || hoverChanged) {
        const ids = new Set([was.active, active, was.hoveredId, hovered].filter(id => id != null));
        const mine = d => ids.has(d.id);
        const constellations = this.layers.constellation.selectAll('g.tau-constellation').filter(mine);
        constellations.classed('is-hovered', d => d.id === this.hoveredId);
        this.paintConstellationHighlight(constellations, k, active, true); this.paintConstellationHighlight(constellations, k, active, false);
        const stars = this.layers.star.selectAll('g.tau-star').filter(mine);
        stars.classed('is-hovered', d => d.id === this.hoveredId);
        this.paintStarHighlight(stars, active);
        const planets = this.layers.planet.selectAll('g.tau-planet').filter(mine);
        planets.classed('is-hovered', d => d.id === this.hoveredId);
        this.paintPlanetHighlight(planets, active);
        const artefacts = this.layers.artefact.selectAll('g.tau-artefact').filter(mine);
        artefacts.classed('is-hovered', d => d.id === this.hoveredId);
        this.paintArtefactHighlight(artefacts, active);
        if (!diskDrawn && this.diskGroup) this.paintDiskItems(this.diskGroup.select('g.tau-disk-items').selectAll('g.tau-disk-item').filter(mine), k, active);
      }
      if (ringChanged) this.paintConstellationHighlight(this.layers.constellation.selectAll('g.tau-constellation').filter(d => d.id === was.liveRingId || d.id === this.liveRingId), k, active, false);
      this.renderLinks(this.universe.byId.get(this.linkOwnerId()) || null, k);
      if (activeChanged) {
        const before = this.universe.byId.get(was.active) || null;
        this.paintRoutes(activeNode, before);
        // The areas whose ring or disc depends on what is highlighted: the area, or a field's areas, before and now.
        const areas = new Set();
        [before, activeNode].forEach(node => { if (!node) return; areas.add(node.id); if (node.level === 'field') node.galaxyIds.forEach(id => areas.add(id)); });
        const galaxies = [];
        areas.forEach(id => { const g = this.galaxyNodes && this.galaxyNodes.get(id); if (g) galaxies.push(g); });
        this.paintGalaxies(d3.selectAll(galaxies), active, activeNode);
      }
      // What this drew is what render() would draw now, so the records of what was drawn (render) now describe this state.
      const drawn = this.drawn || {};
      [drawn.roadmaps, drawn.stars].forEach(record => { if (record) { record.hoveredId = hovered; record.active = active; record.liveRingId = this.liveRingId; } });
      if (drawn.disk) drawn.disk.active = active;
      if ('routes' in drawn) drawn.routes = activeNode;
      if ('galaxies' in drawn) drawn.galaxies = active;
      this.painted = this.paintedState(active);
    }

    // The areas' outlines and tints: the area highlighted, or a field's areas, stand out.
    paintGalaxies(selection, active, activeNode) {
      const activeField = activeNode && activeNode.level === 'field' ? new Set(activeNode.galaxyIds) : null;
      selection.select('.tau-galaxy-ring').attr('opacity', d => active === d.id ? .55 : activeField && activeField.has(d.id) ? .4 : 0);
      selection.select('.tau-galaxy-disc').attr('opacity', d => active === d.id ? .04 : .014);
    }

    // The routes of the area highlighted are shown, and no others. With `before`, the area highlighted before, only
    // the routes of those two areas are set (the others are already hidden).
    paintRoutes(activeNode, before) {
      const on = d => activeNode && activeNode.level === 'galaxy' && (d.source === activeNode.id || d.target === activeNode.id) ? .6 : 0;
      if (before === undefined) { this.layers.route.selectAll('path.tau-route').attr('opacity', on); return; }
      const paths = new Set();
      [before, activeNode].forEach(node => { if (node && node.level === 'galaxy') (this.routesByArea.get(node.id) || []).forEach(path => paths.add(path)); });
      d3.selectAll([...paths]).attr('opacity', on);
    }

    // The objects in view and their names, as render() draws them with `active` highlighted. It changes no element; it
    // marks the objects (resolved, nameVisible, ...) as before.
    collectScene(active) {
      const k = this.transform.k, rect = this.cullRect(), near = this.visibleRect(.15), T = this.thresholds(), universe = this.universe;
      // The marks are culled with cullRect (while a drag slides, the whole surface the SVGs reach; else the view and 15% of
      // it); what decides a name, with the view and 15% of it (near), always: an object beyond that has no name on the
      // chart, so no name, heading or flag of a name changes with the size of the overscan.
      const within = (box, x, y, r) => x + r > box.x && x - r < box.x + box.w && y + r > box.y && y - r < box.y + box.h;
      const intersects = (x, y, r) => within(rect, x, y, r), nearby = (x, y, r) => within(near, x, y, r);
      // On the sector map, where a sector's middle line leaves the chart, when the sector reaches that far: a name
      // waits there, at the edge, pointing the way along its sector.
      const edgeSpots = (angle, outer, inner) => {
        const core = universe.core;
        if (!core || universe.layout !== 'sectors') return [];
        const font = T.small ? 10 : 11, margin = 6, cx = core.x * k + this.transform.x, cy = core.y * k + this.transform.y, dx = Math.cos(angle), dy = Math.sin(angle);
        const exits = [];
        if (Math.abs(dx) > 1e-9) exits.push([((dx > 0 ? this.width - margin : margin) - cx) / dx, dx > 0 ? 'right' : 'left']);
        if (Math.abs(dy) > 1e-9) exits.push([((dy > 0 ? this.height - margin : margin) - cy) / dy, dy > 0 ? 'bottom' : 'top']);
        const [reach, side] = exits.filter(([s]) => s > 0).sort((a, b) => a[0] - b[0])[0] || [];
        if (!(reach > 0) || reach / k > outer) return [];
        // At the edge, then stepping in along the sector a row at a time, so that neighbouring names can stagger.
        // Each spot is marked with its edge and row (edge), which name it from frame to frame while it moves with the chart.
        return [0, 1, 2, 3, 4].map(row => [row, reach - row * 2.6 * (font + 3)]).filter(([, at]) => at > 0 && at / k > inner).map(([row, at]) => {
          const sx = cx + dx * at + (side === 'left' ? 4 : side === 'right' ? -4 : 0), sy = cy + dy * at + (side === 'top' ? font + 4 : side === 'bottom' ? -4 : 0);
          return { x: (sx - this.transform.x) / k, y: (sy - this.transform.y) / k, above: side !== 'top', anchor: side === 'left' ? 'start' : side === 'right' ? 'end' : 'middle', edge: side + row };
        });
      };
      // A name is drawn only for an object whose centre is on the chart: a name
      // beside a disc hidden under the chart's edge would float unexplained.
      const chart = this.visibleRect(0);
      const centred = (x, y) => x >= chart.x && x <= chart.x + chart.w && y >= chart.y && y <= chart.y + chart.h;
      // A galaxy is considered whenever any of its roadmaps could be: the
      // roadmap test below allows its own radius plus a screen margin.
      const galaxies = universe.galaxies.filter(g => intersects(g.x, g.y, Math.max(g.rx, g.ry) * 1.2 + 64 + 40 / k));
      const constellations = [], stars = [], planets = [], artefacts = [], labels = [];
      // A very short chart leaves the centre unnamed so the nearest subjects keep theirs.
      if (universe.core && this.height >= 330 && nearby(universe.core.x, universe.core.y, universe.core.r * 3)) {
        const core = universe.core;
        labels.push({ id: 'core:' + core.id, nodeId: core.id, kind: 'core', x: core.x, y: core.y + core.r * 1.75 + 12 / k, lines: ['Mathlib'], font: T.small ? 11 : 12,
          anchor: 'middle', above: false, priority: 200, active: false, alternatives: [{ x: core.x, y: core.y - core.r * 1.75 - 6 / k, above: true }] });
      }
      // Names come in two tiers, as on a map. A field is named in spaced
      // capitals above its areas, and each area keeps its own name from the
      // overview on, while its colours are in view. A field with one area is
      // named once, as a field. A field's name gives way once the camera is
      // inside the field.
      (universe.fields || []).forEach(field => {
        field.labelVisible = false;
        // A sector is as wide as its arc where most of its roadmaps lie; its name gives way once that fills the chart.
        const wide = field.labelSpots ? (field.a1 - field.a0) * field.hubRadius * k > this.width * 1.2 : field.w * k > this.width * 1.2;
        if (wide || (!field.labelSpots && !nearby(field.x, field.y, Math.max(field.w, field.h) / 2))) return;
        field.labelVisible = true;
        const lines = T.small ? [(field.short || field.label).toUpperCase()]
          : field.caption ? field.caption.map(line => line === field.code ? line : line.toUpperCase()) : wrapText(field.label.toUpperCase(), 28, 2);
        // Above the field, clear of its top area's name; else above one of its
        // areas, largest first; else below the field, or below one of its
        // areas; else beside the field. In the crowded middle of the map every
        // place above can be taken: the analysis field lost its name on
        // 2026-10-12, once Tau Ceti's operator-theory roadmaps joined it.
        const middle = (field.left + field.right) / 2, centre = (field.top + field.bottom) / 2;
        const areas = field.galaxyIds.map(id => universe.byId.get(id)).sort((a, b) => b.count - a.count || a.id.localeCompare(b.id));
        const spots = [{ x: middle, y: field.top - 42 / k, above: true }]
          .concat(areas.map(g => ({ x: g.x, y: g.top - 42 / k, above: true })),
            [{ x: middle, y: field.bottom + 16 / k, above: false }],
            areas.map(g => ({ x: g.x, y: g.bottom + 16 / k, above: false })),
            [{ x: field.right + 10 / k, y: centre, above: false, anchor: 'start' }, { x: field.left - 10 / k, y: centre, above: false, anchor: 'end' }]);
        const along = field.labelSpots ? [...edgeSpots((field.a0 + field.a1) / 2, field.r1, field.r0), ...field.labelSpots] : null;
        labels.push({ id: 'field:' + field.id, nodeId: field.id, kind: 'field', x: (along || spots)[0].x, y: (along || spots)[0].y, lines, font: T.small ? 10 : 11,
          anchor: along ? along[0].anchor : 'middle', above: along ? along[0].above : true,
          priority: 150 + field.count, active: active === field.id, members: new Set(field.galaxyIds), alternatives: (along || spots).slice(1), sector: !!along, edge: along ? along[0].edge : undefined });
      });
      // A sector with no roadmaps yet is named faintly along its middle, with its identifier: Mathlib's disk has
      // material there (the Mathlib-only areas), and roadmaps will come.
      (universe.emptySectors || []).forEach(s => {
        const along = [...edgeSpots((s.a0 + s.a1) / 2, s.spots[0] ? Math.hypot(s.spots[0].x, s.spots[0].y) : 0, 0), ...s.spots].filter(spot => nearby(spot.x, spot.y, 60 / k));
        if (!along.length || (s.a1 - s.a0) * Math.hypot(along[0].x, along[0].y) * k < 18) return;
        const lines = T.small ? [(s.short || s.label).toUpperCase()] : [(s.short || s.label).toUpperCase(), ...(s.code ? [s.code] : [])];
        labels.push({ id: 'empty:' + s.id, nodeId: s.id, kind: 'emptysector', x: along[0].x, y: along[0].y, lines, font: T.small ? 9.5 : 10,
          anchor: along[0].anchor, above: along[0].above, priority: 70, active: false, alternatives: along.slice(1) });
      });
      const framed = new Map();
      galaxies.forEach(galaxy => {
        // A galaxy only the overscan reaches: its marks, none of its names (its flags as they were).
        const close = nearby(galaxy.x, galaxy.y, Math.max(galaxy.rx, galaxy.ry) * 1.2 + 64 + 40 / k);
        const screenW = galaxy.labelSpots ? (galaxy.a1 - galaxy.a0) * galaxy.hubRadius * k : galaxy.w * k;
        // On the sector map an area of a divided category is named once the camera has opened its category,
        // so that the overview names the categories; the area hovered or selected is named anyway.
        const parent = galaxy.labelSpots && galaxy.fieldId ? universe.byId.get(galaxy.fieldId) : null;
        if (parent && !framed.has(parent.id)) framed.set(parent.id, k >= this.transformFor(this.footprint(parent.id)).k * .85 && nearby(parent.x, parent.y, 0));
        const opened = !parent || (parent.a1 - parent.a0) * parent.hubRadius * k > this.width * .5 || active === galaxy.id || active === parent.id || framed.get(parent.id);
        if (close) galaxy.headingVisible = opened && screenW < this.width * 1.6 && (galaxy.labelSpots ? galaxy.labelSpots.some(spot => nearby(spot.x, spot.y, 60 / k)) : nearby(galaxy.x, galaxy.y - galaxy.ry, galaxy.rx));
        if (close && galaxy.headingVisible) {
          const compact = galaxy.w * k < 150 || T.small, field = !galaxy.fieldId;
          const named = compact ? [galaxy.short || wrapText(galaxy.label, 16, 1)[0]] : (galaxy.caption || wrapText(galaxy.label, 21, 2));
          // An arXiv identifier keeps its own case (math.NT) under a heading in capitals.
          const lines = field ? named.map(line => line === galaxy.code ? line : line.toUpperCase()) : named;
          const edge = (value, fallback) => Number.isFinite(value) ? value : fallback;
          const top = edge(galaxy.top, galaxy.y - galaxy.ry) - 8 / k, bottom = edge(galaxy.bottom, galaxy.y + galaxy.ry) + 12 / k;
          const left = edge(galaxy.left, galaxy.x - galaxy.rx) - 6 / k, right = edge(galaxy.right, galaxy.x + galaxy.rx) + 6 / k, middle = galaxy.y + 3.5 / k;
          // Above the galaxy, then below it, then flush with either side of
          // it, then beside it: a heading steps aside rather than vanish.
          const around = [{ x: galaxy.x, y: bottom, above: false }, { x: left + 6 / k, y: top, above: true, anchor: 'start' }, { x: right - 6 / k, y: top, above: true, anchor: 'end' },
            { x: right, y: middle, above: false, anchor: 'start' }, { x: left, y: middle, above: false, anchor: 'end' },
            { x: left + 6 / k, y: bottom, above: false, anchor: 'start' }, { x: right - 6 / k, y: bottom, above: false, anchor: 'end' }];
          // A sector is named along its middle, from its outer end inwards, wherever there is room in view.
          const along = galaxy.labelSpots ? [...edgeSpots((galaxy.a0 + galaxy.a1) / 2, galaxy.r1, galaxy.r0), ...galaxy.labelSpots] : null;
          const first = along ? along[0] : { x: galaxy.x, y: top, above: true, anchor: 'middle' };
          labels.push({ id: 'galaxy:' + galaxy.id, nodeId: galaxy.id, kind: 'galaxy', field, x: first.x, y: first.y, lines, font: T.small ? 10 : 11, anchor: first.anchor, above: first.above,
            priority: (field ? 150 : 100) + galaxy.count, active: active === galaxy.id, alternatives: along ? along.slice(1) : around, sector: !!along && !!field, edge: along ? along[0].edge : undefined });
        }
        galaxy.constellationIds.forEach(id => {
          const c = universe.byId.get(id);
          const screenR = c.r * k;
          if (!intersects(c.x, c.y, c.r + 40 / k)) return;
          const named = nearby(c.x, c.y, c.r + 40 / k);
          c.resolved = screenR >= T.resolve && !c.unmapped;
          if (named) c.nameVisible = (screenR >= 9 && c.spacing * k >= T.constellationName && screenR < Math.min(this.width, this.height) * 1.1) || active === c.id;
          constellations.push(c);
          if (named && c.nameVisible) { const top = c.y - (c.resolved ? c.r * 1.05 : Math.max(c.r, 4 / k)) - 5 / k, bottom = c.y + (c.resolved ? c.r * 1.05 : Math.max(c.r, 4 / k)) + 6 / k;
            labels.push({ id: 'constellation:' + c.id, nodeId: c.id, kind: 'constellation', x: c.x, y: top, lines: wrapText(c.label, 20, 2), font: 11, anchor: 'middle', above: true, priority: 60 + (active === c.id ? 40 : 0), active: active === c.id, alternatives: [{ x: c.x, y: bottom, above: false }] }); }
          if (!c.resolved) return;
          // The papers built on this roadmap, named once it is large on screen.
          (c.artefactIds || []).forEach(artefactId => {
            const a = universe.byId.get(artefactId);
            if (!intersects(a.x, a.y, 20 / k)) return;
            artefacts.push(a);
            if ((c.r * k >= T.artefactName || active === a.id) && centred(a.x, a.y)) labels.push({ id: 'artefact:' + a.id, nodeId: a.id, kind: 'artefact', x: a.x, y: a.y + 16 / k, lines: [a.label], font: 10, anchor: 'middle', above: false,
              priority: 15 + (active === a.id ? 60 : 0), active: active === a.id, alternatives: [{ x: a.x, y: a.y - 10 / k, above: true }, { x: a.x + 10 / k, y: a.y + 3.5 / k, above: false, anchor: 'start' }, { x: a.x - 10 / k, y: a.y + 3.5 / k, above: false, anchor: 'end' }] });
          });
          c.starIds.forEach(starId => {
            const s = universe.byId.get(starId);
            if (!intersects(s.x, s.y, s.room + 30 / k)) return;
            const starNamed = nearby(s.x, s.y, s.room + 30 / k);
            s.systemVisible = s.room * k >= T.system && s.planetIds.length > 0;
            // Whole layers are named before their milestones.
            if (starNamed) s.nameVisible = (s.nearest * k >= T.starName * (s.top === false ? 1 : .7) || active === s.id) && centred(s.x, s.y);
            stars.push(s);
            const side = (s.systemVisible ? s.room : s.r * 1.6) + 5 / k;
            if (starNamed && s.nameVisible) labels.push({ id: 'star:' + s.id, nodeId: s.id, kind: 'star', x: s.x, y: s.systemVisible ? s.y - s.room * 1.02 - 4 / k : s.y + s.r * 1.9 + 11 / k, lines: wrapText(s.label, T.small ? 18 : 24, 2), font: 11, anchor: 'middle', above: s.systemVisible, priority: 40 + (s.top === false ? 0 : 8) + (active === s.id ? 50 : 0), active: active === s.id,
              alternatives: [{ x: s.x, y: s.systemVisible ? s.y + s.room * 1.02 + 11 / k : s.y - s.r * 1.9 - 4 / k, above: !s.systemVisible },
                { x: s.x + side, y: s.y + 3.5 / k, above: false, anchor: 'start' }, { x: s.x - side, y: s.y + 3.5 / k, above: false, anchor: 'end' }] });
            if (!s.systemVisible) return;
            s.planetIds.forEach(planetId => {
              const p = universe.byId.get(planetId), detail = p.r * k;
              // Each planet reveals more as it grows on screen: its name, then
              // its kind and a statement excerpt, then its own structure.
              if (starNamed) p.nameVisible = (detail >= 8 || s.room * k >= T.planetName || active === p.id) && centred(p.x, p.y);
              p.kindVisible = detail >= 14 && (p.refinement || p.showKind !== false);
              p.cardVisible = detail >= 34 && !!p.summary;
              p.moonsVisible = detail >= 60 && p.moons.length > 0;
              p.moonNamesVisible = detail >= 120;
              planets.push(p);
              if (starNamed && p.nameVisible) { const left = p.x < s.x - s.r * .2, right = p.x + p.r * 1.4 + 4 / k, leftX = p.x - p.r * 1.4 - 4 / k, font = detail >= 22 ? 11 : 10, diag = p.r * 1.15 + 3 / k;
                const nameLines = wrapText(p.label, 26, 2);
                // Eight places, tried in order: beside the planet on the side
                // away from its star, the other side, below, above, then the
                // four diagonals. A name that fits nowhere waits for more zoom.
                labels.push({ id: 'planet:' + p.id, nodeId: p.id, kind: 'planet', x: left ? leftX : right, y: p.y + 3.5 / k, lines: nameLines, font, anchor: left ? 'end' : 'start', above: false, priority: 20 + (active === p.id ? 60 : 0), active: active === p.id,
                  alternatives: [{ x: left ? right : leftX, y: p.y + 3.5 / k, above: false, anchor: left ? 'start' : 'end' }, { x: p.x, y: p.y + p.r * 1.6 + 11 / k, above: false, anchor: 'middle' }, { x: p.x, y: p.y - p.r * 1.6 - 4 / k, above: true, anchor: 'middle' },
                    { x: p.x + diag, y: p.y + diag + font / k, above: false, anchor: 'start' }, { x: p.x - diag, y: p.y + diag + font / k, above: false, anchor: 'end' }, { x: p.x + diag, y: p.y - diag, above: true, anchor: 'start' }, { x: p.x - diag, y: p.y - diag, above: true, anchor: 'end' }] });
                // The card hangs directly under the name, wherever the name found room.
                if (p.kindVisible) labels.push({ id: 'card:' + p.id, nodeId: p.id, kind: 'card', follows: 'planet:' + p.id, x: p.x, y: p.y, lines: [(p.refinement ? 'reviewed ' : '') + (p.kind || 'target'), ...(p.cardVisible ? wrapText(p.summary, 40, 3) : [])], font: 9, anchor: 'start', above: false, priority: 15 + (active === p.id ? 60 : 0), active: false });
              }
              if (p.moonsVisible) p.moons.forEach((moon, index) => {
                const angle = index / p.moons.length * Math.PI * 2 - Math.PI / 2, ring = p.r * 1.55;
                moon.x = p.x + Math.cos(angle) * ring; moon.y = p.y + Math.sin(angle) * ring; moon.r = p.r * .12; moon.planetId = p.id; moon.id = p.id + '#moon' + index;
                if (starNamed && p.moonNamesVisible) { const outward = Math.cos(angle) >= 0; labels.push({ id: 'moon:' + moon.id, nodeId: p.id, ownerId: moon.id, kind: 'moon', x: moon.x + (outward ? 1 : -1) * (moon.r + 3 / k), y: moon.y + 3 / k, lines: [wrapText((moon.kind === 'step' ? moon.index + '. ' : moon.kind === 'check' ? 'check: ' : 'if ') + moon.text, 48, 1)[0]], font: 8.5, anchor: outward ? 'start' : 'end', above: false, priority: 10, active: false }); }
              });
            });
          });
        });
      });
      const diskItems = this.collectDisk(k, rect, labels, active, T);
      return { galaxies, constellations, stars, planets, artefacts, labels, disk: diskItems };
    }

    renderConstellations(items, k, active) {
      // A roadmap's mark depends on its data (fixed while it is drawn: setProgress removes the marks), on the scale, and on
      // what is selected, hovered and highlighted. What the last frame drew them for is kept (paintHighlight keeps the
      // highlight up to date): a mark already drawn is written again only for what changed since, and when the same
      // roadmaps are drawn for the same scale and highlight (a pan), nothing is written.
      const drawn = this.drawn || (this.drawn = {}), last = drawn.roadmaps;
      const now = { items, k, coarse: this.isCoarse, selectedId: this.selectedId, hoveredId: this.hoveredId, active, liveRingId: this.liveRingId };
      const scaled = !last || last.k !== k || last.coarse !== now.coarse, lit = !last || last.selectedId !== now.selectedId || last.hoveredId !== now.hoveredId || last.active !== active || last.liveRingId !== now.liveRingId;
      drawn.roadmaps = now;
      if (!scaled && !lit && last.items.length === items.length && last.items.every((d, i) => d === items[i])) return;
      const join = this.layers.constellation.selectAll('g.tau-constellation').data(items, d => d.id);
      join.exit().remove();
      const enter = join.enter().append('g').attr('class', d => 'tau-node tau-constellation' + (d.unmapped ? ' tau-unmapped-node' : '')).attr('data-node-id', d => d.id).attr('data-level', 'constellation')
        .attr('transform', d => `translate(${d.x},${d.y})`).attr('tabindex', 0).attr('role', 'button').attr('aria-label', d => normalizeText(d.label) + (d.unmapped ? '. Area without a roadmap' : '. Roadmap' + (progressDescription(d) ? ', ' + progressDescription(d) : '')));
      enter.append('circle').attr('class', 'tau-hit');
      enter.append('circle').attr('class', 'tau-constellation-disc').attr('fill', '#b9cad9');
      enter.append('circle').attr('class', 'tau-beacon tau-survey-beacon');
      enter.append('circle').attr('class', 'tau-ring tau-select-ring').attr('fill', 'none').attr('stroke', ACCENT).attr('vector-effect', 'non-scaling-stroke').attr('stroke-width', 1.4);
      enter.append('title').text(roadmapTitle);
      this.bindInteractions(enter);
      // Each write goes to the new marks, and to every mark only when what it depends on changed: the data alone (new
      // marks only, or every mark when nothing was recorded), the scale (scaled), the highlight (lit), or both. The writes
      // keep render's order. A new mark gets every write; a mark already drawn is gone through once, child by child (hit,
      // disc, beacon, ring), and gets a write only where the value differs from what the element has (writeAttr).
      const coarse = this.isCoarse, fresh = !last, ringed = this.liveRingId;
      (lit ? enter.merge(join) : enter).classed('is-selected', d => d.id === this.selectedId).classed('is-hovered', d => d.id === this.hoveredId);
      enter.attr('data-progress', d => progressValue(d.progress)).attr('data-resolved', d => String(!!d.resolved));
      // A target never reaches past the midpoint to its nearest neighbour, so
      // a tap lands on the object under the finger and nothing else. A roadmap drawn as a point takes the pointer over
      // the links (roadmapDot, below): its own circle here is then off, and an opened one's disc takes it under them.
      enter.select('circle').attr('class', d => d.resolved ? 'tau-hit' : 'tau-hit-off').attr('r', d => roadmapHitR(d, k, coarse));
      enter.select('.tau-constellation-disc').attr('r', d => d.r * 1.12);
      this.paintConstellationHighlight(enter, k, active, true);
      const beaconFill = d => !d.unmapped && hasProgress(d) ? accentOf(d) : BACKGROUND, beaconStroke = d => d.unmapped ? '#8a99a8' : hasProgress(d) ? accentOf(d) : NO_PROGRESS;
      const beaconWidth = d => roadmapBeaconWidth(d, k), beaconDash = d => d.unmapped ? `${2 / k} ${2 / k}` : null, beaconOpacity = d => d.resolved ? 0 : 1;
      enter.select('.tau-beacon').attr('r', d => roadmapBeaconR(d, k)).attr('fill', beaconFill).attr('stroke', beaconStroke)
        .attr('stroke-width', beaconWidth).attr('stroke-dasharray', beaconDash).attr('opacity', beaconOpacity);
      this.paintConstellationHighlight(enter, k, active, false);
      if (scaled || lit) join.each(function (d) {
        const [hit, disc, beacon, ring] = this.children;
        if (fresh) writeAttr(this, 'data-progress', progressValue(d.progress));
        if (scaled) { writeAttr(this, 'data-resolved', String(!!d.resolved)); writeAttr(hit, 'class', d.resolved ? 'tau-hit' : 'tau-hit-off'); writeAttr(hit, 'r', roadmapHitR(d, k, coarse)); }
        if (fresh) writeAttr(disc, 'r', d.r * 1.12);
        writeAttr(disc, 'opacity', roadmapDiscOpacity(d, active));
        if (scaled) writeAttr(beacon, 'r', roadmapBeaconR(d, k));
        if (fresh) { writeAttr(beacon, 'fill', beaconFill(d)); writeAttr(beacon, 'stroke', beaconStroke(d)); }
        if (scaled) { writeAttr(beacon, 'stroke-width', beaconWidth(d)); writeAttr(beacon, 'stroke-dasharray', beaconDash(d)); writeAttr(beacon, 'opacity', beaconOpacity(d)); }
        writeAttr(ring, 'r', roadmapRingR(d, k)); writeAttr(ring, 'opacity', roadmapRingOpacity(d, active, ringed));
      });
      // A roadmap drawn as a point takes the pointer over the links: its hit circle, or its beacon where that reaches
      // farther, made for every roadmap drawn, in the same order as their marks, and on only while it is a point.
      const dots = this.layers.roadmapDot.selectAll('g.tau-dot').data(items, d => d.id);
      dots.exit().remove();
      const dotEnter = dots.enter().append('g').attr('class', 'tau-proxy tau-dot').attr('data-node-id', d => d.id).attr('data-level', 'constellation')
        .attr('transform', d => `translate(${d.x},${d.y})`);
      dotEnter.append('circle');
      dotEnter.append('title').text(roadmapTitle);
      this.bindProxy(dotEnter, this.layers.constellation);
      (scaled ? dotEnter.merge(dots) : dotEnter).each(function (d) {
        const hit = this.firstChild;
        writeAttr(hit, 'class', d.resolved ? 'tau-hit-off' : 'tau-hit'); writeAttr(hit, 'r', roadmapPointR(d, k, coarse));
      });
      // Constellation figures: the faint shape that makes a roadmap a constellation. A figure's line is fixed while it is
      // drawn (its roadmap's stars do not move), so only new ones are written.
      const figures = [];
      items.filter(d => d.resolved).forEach(d => d.figure.forEach((segment, index) => figures.push({ id: d.id + '#' + index, ...segment, constellation: d })));
      const figureJoin = this.layers.figure.selectAll('path.tau-figure').data(figures, d => d.id);
      figureJoin.exit().remove();
      figureJoin.enter().append('path').attr('class', 'tau-figure').attr('vector-effect', 'non-scaling-stroke')
        .attr('d', d => { const a = this.universe.byId.get(d.source), b = this.universe.byId.get(d.target); return `M${a.x},${a.y}L${b.x},${b.y}`; })
        .attr('stroke-width', d => d.real ? .8 : .6).attr('opacity', d => d.real ? .32 : .14);
    }

    // What of a roadmap's mark follows the highlight, in render's order: the disc's opacity (first), the ring (second).
    paintConstellationHighlight(selection, k, active, disc) {
      if (disc) selection.select('.tau-constellation-disc').attr('opacity', d => roadmapDiscOpacity(d, active));
      else selection.select('.tau-select-ring').attr('r', d => roadmapRingR(d, k)).attr('opacity', d => roadmapRingOpacity(d, active, this.liveRingId));
    }

    renderStars(items, k, active) {
      // As the roadmaps' marks (renderConstellations): a layer's mark depends on its data (fixed while it is drawn:
      // setProgress removes the marks), on the scale (its hit circle) and on the highlight (its classes and ring). What
      // the last frame drew them for is kept (drawn.stars, which paintHighlight keeps up to date), and a mark already drawn
      // is written only for what changed since, where its value differs.
      const drawn = this.drawn || (this.drawn = {}), last = drawn.stars, coarse = this.isCoarse;
      const now = { items, k, coarse, selectedId: this.selectedId, hoveredId: this.hoveredId, active };
      const scaled = !last || last.k !== k || last.coarse !== coarse, lit = !last || last.selectedId !== now.selectedId || last.hoveredId !== now.hoveredId || last.active !== active;
      drawn.stars = now;
      if (!scaled && !lit && last.items.length === items.length && last.items.every((d, i) => d === items[i])) return;
      const join = this.layers.star.selectAll('g.tau-star').data(items, d => d.id);
      join.exit().remove();
      const enter = join.enter().append('g').attr('class', 'tau-node tau-star').attr('data-node-id', d => d.id).attr('data-level', 'star')
        .attr('transform', d => `translate(${d.x},${d.y})`).attr('tabindex', 0).attr('role', 'button').attr('aria-label', d => normalizeText(d.label) + '. Layer' + (progressDescription(d) ? ', ' + progressDescription(d) : ''));
      enter.append('circle').attr('class', 'tau-hit');
      enter.append('circle').attr('class', 'tau-star-core').attr('vector-effect', 'non-scaling-stroke');
      enter.append('circle').attr('class', 'tau-ring tau-select-ring').attr('fill', 'none').attr('stroke', ACCENT).attr('vector-effect', 'non-scaling-stroke').attr('stroke-width', 1.6);
      enter.append('title').text(starTitle);
      this.bindInteractions(enter);
      // The layer's own circle takes the pointer over its dot (starDotR), above the links; its hit beyond that is under
      // them (starArea, below).
      const hitR = d => starHitR(d, k, coarse), dotR = d => starDotR(d, k, coarse);
      const fill = d => hasProgress(d) ? accentOf(d) : '#1a222c', stroke = d => hasProgress(d) ? accentOf(d) : NO_PROGRESS;
      const width = d => hasProgress(d) ? 1 : 1.3, dash = d => hasProgress(d) ? null : '2 2';
      (lit ? enter.merge(join) : enter).classed('is-selected', d => d.id === this.selectedId).classed('is-hovered', d => d.id === this.hoveredId);
      enter.attr('data-progress', d => progressValue(d.progress));
      enter.select('.tau-hit').attr('r', dotR);
      enter.select('.tau-star-core').attr('r', d => d.r).attr('fill', fill).attr('stroke', stroke).attr('stroke-width', width).attr('stroke-dasharray', dash);
      this.paintStarHighlight(enter, active);
      const fresh = !last;
      if (scaled || lit) join.each(function (d) {
        const [hit, core, ring] = this.children;
        if (fresh) writeAttr(this, 'data-progress', progressValue(d.progress));
        if (scaled) writeAttr(hit, 'r', dotR(d));
        if (fresh) { writeAttr(core, 'r', d.r); writeAttr(core, 'fill', fill(d)); writeAttr(core, 'stroke', stroke(d)); writeAttr(core, 'stroke-width', width(d)); writeAttr(core, 'stroke-dasharray', dash(d)); }
        if (fresh) writeAttr(ring, 'r', d.r * 2.2);
        if (lit) writeAttr(ring, 'opacity', active === d.id ? 1 : 0);
      });
      const areas = this.layers.starArea.selectAll('g.tau-area').data(items.filter(d => hitR(d) > dotR(d)), d => d.id);
      areas.exit().remove();
      const areaEnter = areas.enter().append('g').attr('class', 'tau-proxy tau-area').attr('data-node-id', d => d.id).attr('data-level', 'star')
        .attr('transform', d => `translate(${d.x},${d.y})`);
      areaEnter.append('circle').attr('class', 'tau-area-hit');
      areaEnter.append('title').text(starTitle);
      this.bindProxy(areaEnter, this.layers.star);
      (scaled ? areaEnter.merge(areas) : areaEnter).each(function (d) { writeAttr(this.firstChild, 'r', hitR(d)); });
    }

    paintStarHighlight(selection, active) { selection.select('.tau-select-ring').attr('r', d => d.r * 2.2).attr('opacity', d => active === d.id ? 1 : 0); }

    renderPlanets(items, k, active) {
      const graph = this;
      const orbits = [];
      const seen = new Set();
      items.forEach(p => { const key = p.starId + '#' + p.orbit.ring; if (seen.has(key)) return; seen.add(key); const star = this.universe.byId.get(p.starId); orbits.push({ id: key, x: star.x, y: star.y, rx: p.orbit.rx, ry: p.orbit.ry }); });
      const orbitJoin = this.layers.planet.selectAll('ellipse.tau-orbit').data(orbits, d => d.id);
      orbitJoin.exit().remove();
      orbitJoin.enter().append('ellipse').attr('class', 'tau-orbit tau-orbit-path').attr('vector-effect', 'non-scaling-stroke').attr('stroke-width', .7).attr('opacity', .7).merge(orbitJoin)
        .attr('cx', d => d.x).attr('cy', d => d.y).attr('rx', d => d.rx).attr('ry', d => d.ry);
      const join = this.layers.planet.selectAll('g.tau-planet').data(items, d => d.id);
      join.exit().remove();
      const enter = join.enter().append('g').attr('class', 'tau-node tau-planet').attr('data-node-id', d => d.id).attr('data-level', 'planet').attr('data-kind', d => d.kind)
        .attr('transform', d => `translate(${d.x},${d.y})`).attr('tabindex', 0).attr('role', 'button').attr('aria-label', d => normalizeText(d.label) + '. ' + (d.kind || 'target') + (d.refinement ? ', source refinement' : ''));
      enter.append('circle').attr('class', 'tau-hit');
      enter.append('path').attr('class', 'tau-planet-ring tau-ring-far').attr('fill', 'none').attr('stroke', RING).attr('vector-effect', 'non-scaling-stroke').attr('stroke-width', 1.1).attr('transform', `rotate(${RING_TILT})`);
      enter.append('circle').attr('class', 'tau-planet-body').attr('stroke', BACKGROUND).attr('vector-effect', 'non-scaling-stroke').attr('stroke-width', 1);
      enter.append('path').attr('class', 'tau-planet-land').attr('d', LAND_PATH).attr('fill', LAND);
      enter.append('path').attr('class', 'tau-planet-ring tau-ring-near').attr('fill', 'none').attr('stroke', RING).attr('vector-effect', 'non-scaling-stroke').attr('stroke-width', 1.1).attr('transform', `rotate(${RING_TILT})`);
      enter.append('circle').attr('class', 'tau-ring tau-select-ring').attr('fill', 'none').attr('stroke', ACCENT).attr('vector-effect', 'non-scaling-stroke').attr('stroke-width', 1.5);
      enter.append('title').text(d => normalizeText(d.label) + '\n' + (d.kind || 'target') + (d.refinement ? ' · source refinement' : '') + '\nClick to read');
      this.bindInteractions(enter);
      const all = enter.merge(join);
      all.classed('is-selected', d => d.id === this.selectedId).classed('is-hovered', d => d.id === this.hoveredId);
      all.select('.tau-hit').attr('r', d => { const star = graph.universe.byId.get(d.starId); return Math.min(Math.max(d.r * 1.5, (graph.isCoarse ? 12 : 8) / k), (star && star.planetGap ? star.planetGap : d.r * 4) * .48); });
      all.select('.tau-planet-body').attr('r', d => d.r).attr('fill', planetFill).attr('stroke-dasharray', d => d.refinement ? `${1.5 / k} ${1.5 / k}` : null);
      // Land is drawn only once it is large enough to see.
      all.select('.tau-planet-land').attr('transform', d => `rotate(${nameHash(d.id) % 360}) scale(${d.r})`)
        .attr('display', d => isDefinitionKind(d.kind) && d.r * k >= 3 ? null : 'none');
      all.select('.tau-ring-far').attr('d', d => ringArc(d.r, false)).attr('display', d => isDefinitionKind(d.kind) ? 'none' : null);
      all.select('.tau-ring-near').attr('d', d => ringArc(d.r, true)).attr('display', d => isDefinitionKind(d.kind) ? 'none' : null);
      this.paintPlanetHighlight(all, active);
      // Deep zoom: a reviewed refinement shows its hypotheses (open), proof
      // steps (filled) and acceptance checks (accent) as moons, and the
      // prerequisite links among the refinements of the same layer appear.
      const moons = [];
      items.filter(p => p.moonsVisible).forEach(p => p.moons.forEach(moon => moons.push(moon)));
      const moonJoin = this.layers.planet.selectAll('circle.tau-moon').data(moons, d => d.id);
      moonJoin.exit().remove();
      moonJoin.enter().append('circle').attr('class', 'tau-moon').attr('vector-effect', 'non-scaling-stroke').attr('stroke-width', 1).merge(moonJoin)
        .attr('cx', d => d.x).attr('cy', d => d.y).attr('r', d => d.r).attr('data-kind', d => d.kind)
        .attr('fill', d => d.kind === 'hypothesis' ? '#1a222c' : d.kind === 'check' ? ACCENT : '#b9c2cc').attr('stroke', d => d.kind === 'hypothesis' ? '#9aa6b2' : d.kind === 'check' ? ACCENT : '#b9c2cc');
      const stars = new Map(); items.forEach(p => { if (p.kindVisible) stars.set(p.starId, this.universe.byId.get(p.starId)); });
      const internal = [];
      stars.forEach(star => (star.planetEdges || []).forEach((edge, index) => { const a = this.universe.byId.get(edge.source), b = this.universe.byId.get(edge.target); if (a && b) internal.push({ id: star.id + '#' + index, a, b }); }));
      const linkJoin = this.layers.figure.selectAll('path.tau-system-link').data(internal, d => d.id);
      linkJoin.exit().remove();
      linkJoin.enter().append('path').attr('class', 'tau-system-link').attr('vector-effect', 'non-scaling-stroke').attr('stroke-width', .9).attr('opacity', .5).attr('marker-end', 'url(#' + this.id + '-arrow-quiet)').merge(linkJoin)
        .attr('d', d => { const dx = d.b.x - d.a.x, dy = d.b.y - d.a.y, len = Math.max(.001, Math.hypot(dx, dy)), ax = d.a.x + dx / len * d.a.r * 1.3, ay = d.a.y + dy / len * d.a.r * 1.3, bx = d.b.x - dx / len * d.b.r * 1.5, by = d.b.y - dy / len * d.b.r * 1.5; return `M${ax},${ay}L${bx},${by}`; });
    }

    paintPlanetHighlight(selection, active) { selection.select('.tau-select-ring').attr('r', d => d.r * 1.9).attr('opacity', d => active === d.id ? 1 : 0); }

    renderArtefacts(items, k, active) {
      // A paper is a small diamond, the same size on screen at any zoom. It
      // fills from the bottom, in the progress colour, as the layers it needs
      // are formalised, and is full once they all are; once it is unlocked it
      // is solid white with a halo.
      const diamond = s => `M0,${-s}L${s * .72},0L0,${s}L${-s * .72},0Z`, filled = d => Math.max(0, Math.min(100, progressValue(d.progress) || 0));
      // The part of the diamond below a level that rises from its bottom corner (fraction 0) to its top (1).
      const level = (s, f) => {
        if (f <= 0) return null;
        if (f >= 1) return diamond(s);
        const w = s * .72, y = s - 2 * s * f, half = w * (1 - Math.abs(y) / s);
        return y >= 0 ? `M0,${s}L${half},${y}L${-half},${y}Z` : `M0,${s}L${w},0L${half},${y}L${-half},${y}L${-w},0Z`;
      };
      const join = this.layers.artefact.selectAll('g.tau-artefact').data(items, d => d.id);
      join.exit().remove();
      const enter = join.enter().append('g').attr('class', 'tau-node tau-artefact').attr('data-node-id', d => d.id).attr('data-level', 'artefact')
        .attr('tabindex', 0).attr('role', 'button').attr('aria-label', d => normalizeText(d.label) + '. Paper' + (d.progressLabel ? ', ' + d.progressLabel : ''));
      enter.append('circle').attr('class', 'tau-hit').attr('r', this.isCoarse ? 14 : 10);
      enter.append('path').attr('class', 'tau-artefact-halo').attr('d', diamond(9.5)).attr('fill', 'none').attr('stroke', '#ffffff').attr('stroke-width', 1).attr('opacity', .45);
      enter.append('path').attr('class', 'tau-artefact-body').attr('d', diamond(6)).attr('stroke', 'none');
      enter.append('path').attr('class', 'tau-artefact-fill');
      enter.append('path').attr('class', 'tau-artefact-outline').attr('d', diamond(6)).attr('fill', 'none').attr('stroke-width', 1.3);
      enter.append('circle').attr('class', 'tau-ring tau-select-ring').attr('r', 11).attr('fill', 'none').attr('stroke', ACCENT).attr('stroke-width', 1.5);
      enter.append('title');
      this.bindInteractions(enter);
      const all = enter.merge(join);
      all.attr('transform', d => `translate(${d.x},${d.y}) scale(${1 / k})`).classed('is-selected', d => d.id === this.selectedId).classed('is-hovered', d => d.id === this.hoveredId)
        .attr('data-progress', d => progressValue(d.progress)).attr('data-unlocked', d => d.unlocked ? 'true' : 'false');
      all.select('title').text(d => normalizeText(d.label) + (d.progressLabel ? '\n' + d.progressLabel : '') + '\nClick to read about the paper');
      all.select('.tau-artefact-halo').attr('display', d => d.unlocked ? null : 'none');
      all.select('.tau-artefact-body').attr('fill', d => d.unlocked ? '#ffffff' : BACKGROUND);
      all.select('.tau-artefact-fill').attr('d', d => level(6, filled(d) / 100)).attr('fill', d => progressColor(filled(d)))
        .attr('display', d => d.unlocked || !filled(d) ? 'none' : null);
      all.select('.tau-artefact-outline').attr('stroke', d => d.unlocked ? '#ffffff' : progressColor(filled(d)));
      this.paintArtefactHighlight(all, active);
    }

    paintArtefactHighlight(selection, active) { selection.select('.tau-select-ring').attr('opacity', d => active === d.id ? 1 : 0); }

    renderLabels(labels, k) {
      // Greedy placement in screen space: higher priority wins, and no text is
      // drawn over another text. A hidden name reappears once there is room.
      const t = this.transform, placed = [];
      labels.sort((a, b) => b.priority - a.priority);
      // Other galaxies' discs are obstacles for an area heading: a heading
      // that would sit on a neighbouring galaxy is as misleading as an overlap.
      // On the sector map a galaxy is its wedge, not the ellipse round it.
      const discs = (this.visible ? this.visible.galaxies : []).map(g => ({ id: g.id, x: g.x * k + t.x, y: g.y * k + t.y, rx: g.rx * k, ry: g.ry * k, wedge: g.sector ? g : null }));
      const inWedge = (g, sx, sy) => { const x = (sx - t.x) / k, y = (sy - t.y) / k, radius = Math.hypot(x, y); let angle = Math.atan2(y, x);
        while (angle < g.a0) angle += Math.PI * 2; return radius >= g.r0 && radius <= g.r1 && angle <= g.a1; };
      const onDisc = (box, own) => discs.some(g => (own instanceof Set ? !own.has(g.id) : g.id !== own)
        && (g.wedge ? inWedge(g.wedge, box.x + box.w / 2, box.y + box.h / 2) : (((box.x + box.w / 2 - g.x) / g.rx) ** 2 + ((box.y + box.h / 2 - g.y) / g.ry) ** 2) < 1));
      // Planet discs and star cores are solid: text never runs across another
      // object. The zoom buttons and the hint in the chart's corners are
      // solid too, so nothing is drawn behind them.
      const solids = [];
      (this.visible ? this.visible.stars : []).forEach(s => { const r = s.r * k; if (r >= 2.5) solids.push({ owner: s.id, x: s.x * k + t.x, y: s.y * k + t.y, r }); });
      (this.visible ? this.visible.planets : []).forEach(p => { const r = p.r * k; if (r >= 2.5) solids.push({ owner: p.id, x: p.x * k + t.x, y: p.y * k + t.y, r }); });
      // A roadmap drawn as a point, and Mathlib at the centre, are solid too.
      (this.visible ? this.visible.constellations : []).forEach(c => { if (c.resolved) return; const r = Math.max(2.4, Math.min(c.r * k * .9, 2.4 + Math.min(2.4, c.r * k * .1))); solids.push({ owner: c.id, point: true, x: c.x * k + t.x, y: c.y * k + t.y, r: r + 1.5 }); });
      if (this.universe && this.universe.core) { const c = this.universe.core; solids.push({ owner: c.id, x: c.x * k + t.x, y: c.y * k + t.y, r: c.r * k * 1.2 + 1 }); }
      // The disk's dots are solid to the names of its items; the disk's own names (Mathlib, its areas) lie over them, as a
      // galaxy's name lies over its dust, and so does the name of the item selected or pointed at, among its neighbours.
      // A landmark's name lies over the faint dots of the files' headers' items, never over another landmark's: where
      // they crowd, near the rim, the landmarks were left unnamed (the user, 2026-10-28: the class number formula).
      if (this.diskState === 'open') (this.visible && this.visible.disk || []).forEach(d => solids.push({ owner: d.id, disk: true, tier: d.tier, x: d.x * k + t.x, y: d.y * k + t.y, r: d.tier === 1 ? 4 : 3 }));
      const overlays = this.overlayBoxes();
      // A name's box meets a solid only where the solid's square round it meets the box. The solids are filed by the cells
      // of a screen grid that their squares cover, and a box is tested against the solids filed in its own cells, with the
      // same test: the same answers as testing every solid. Only boxes wholly on the chart are tested (onScreen comes first
      // in collides' caller), so a solid is filed only in cells of the chart; one whose square misses the chart, or that
      // is not a number, is in none.
      const CELL = 48, columns = Math.max(1, Math.ceil(this.width / CELL)), rows = Math.max(1, Math.ceil(this.height / CELL));
      const cells = new Array(columns * rows), cellsOf = (x0, x1, y0, y1, visit) => {
        const c0 = Math.max(0, Math.floor(x0 / CELL)), c1 = Math.min(columns - 1, Math.floor(x1 / CELL)), r0 = Math.max(0, Math.floor(y0 / CELL)), r1 = Math.min(rows - 1, Math.floor(y1 / CELL));
        for (let row = r0; row <= r1; row++) for (let column = c0; column <= c1; column++) visit(row * columns + column);
      };
      solids.forEach((s, index) => cellsOf(s.x - s.r, s.x + s.r, s.y - s.r, s.y + s.r, cell => { (cells[cell] || (cells[cell] = [])).push(index); }));
      const seen = new Uint32Array(solids.length);
      let stamp = 0;
      const hitsSolid = (box, own, label, s) => s.owner !== own && !(s.disk && (label.kind === 'core' || label.kind === 'disksector' || label.chosen || (label.landmark && s.tier !== 1))) && Math.hypot(Math.max(box.x, Math.min(s.x, box.x + box.w)) - s.x, Math.max(box.y, Math.min(s.y, box.y + box.h)) - s.y) < s.r - 1;
      const onSolid = (box, own, label) => {
        let hit = false;
        stamp++;
        cellsOf(box.x, box.x + box.w, box.y, box.y + box.h, cell => {
          const list = cells[cell];
          if (hit || !list) return;
          for (let i = 0; i < list.length && !hit; i++) { const index = list[i]; if (seen[index] === stamp) continue; seen[index] = stamp; hit = hitsSolid(box, own, label, solids[index]); }
        });
        return hit || overlays.some(o => Math.min(box.x + box.w, o.x + o.w) - Math.max(box.x, o.x) > 0 && Math.min(box.y + box.h, o.y + o.h) - Math.max(box.y, o.y) > 0);
      };
      const nearName = box => placed.some(other => Math.min(box.x + box.w, other.x + other.w) - Math.max(box.x, other.x) > -2 && Math.min(box.y + box.h, other.y + other.h) - Math.max(box.y, other.y) > -1);
      const onOtherDisc = (box, label) => (label.kind === 'galaxy' && onDisc(box, label.nodeId)) || (label.kind === 'field' && onDisc(box, label.members));
      const collides = (box, label) => nearName(box) || onOtherDisc(box, label) || onSolid(box, label.ownerId || label.nodeId, label);
      // The roadmap points under a box, or -1 when anything else solid is there (the test of onSolid, but counting the
      // points instead of stopping at them), or when there are `limit` points or more: such a box would not be chosen.
      const pointsUnder = (box, own, label, limit) => {
        if (overlays.some(o => Math.min(box.x + box.w, o.x + o.w) - Math.max(box.x, o.x) > 0 && Math.min(box.y + box.h, o.y + o.h) - Math.max(box.y, o.y) > 0)) return -1;
        let points = 0, blocked = false;
        stamp++;
        cellsOf(box.x, box.x + box.w, box.y, box.y + box.h, cell => {
          const list = cells[cell];
          if (blocked || !list) return;
          for (let i = 0; i < list.length && !blocked; i++) { const index = list[i]; if (seen[index] === stamp) continue; seen[index] = stamp;
            if (hitsSolid(box, own, label, solids[index])) { if (!solids[index].point || ++points >= limit) blocked = true; } }
        });
        return blocked ? -1 : points;
      };
      const byId = new Map(labels.map(label => [label.id, label]));
      // A name is drawn only when the whole of it fits the chart; a clipped
      // name reads as a different name.
      const onScreen = box => box.x >= 2 && box.x + box.w <= this.width - 2 && box.y >= 2 && box.y + box.h <= this.height - 2;
      // A spot's box on screen, and the point the name is drawn from there.
      const spotBox = (label, spot, w, h) => {
        const anchor = spot.screen ? 'start' : spot.anchor || label.anchor, sy = spot.screen ? spot.screen.y + label.font : spot.y * k + t.y;
        let sx = spot.screen ? spot.screen.x : spot.x * k + t.x;
        const box = { x: anchor === 'middle' ? sx - w / 2 : anchor === 'end' ? sx - w : sx, y: spot.above ? sy - h + 3 : sy - label.font, w, h };
        // An area heading at the edge of the chart slides inward rather
        // than vanish, by at most half its width, so it stays by its galaxy.
        const shift = label.kind === 'galaxy' || label.kind === 'field' ? Math.max(0, 2 - box.x) - Math.max(0, box.x + box.w - (this.width - 2)) : 0;
        if (shift && Math.abs(shift) <= w / 2) { box.x += shift; sx += shift; }
        return { box, anchor, sx, sy, shift };
      };
      const show = (label, spot, at) => {
        const { box, anchor, sx, sy, shift } = at;
        label.shown = true; label.box = box; label.x = spot.screen || shift ? (sx - t.x) / k : spot.x; label.y = spot.screen ? (sy - t.y) / k : spot.y; label.above = !!spot.above; label.anchor = anchor; placed.push(box);
      };
      // The fallback names of the frames before, only while the reader drags the map (below, at the fallback search).
      if (this.holding) this.heldUsed = true;
      const memory = this.holding ? this.fallbackSpots : null, last = memory && memory.k === k && memory.width === this.width && memory.height === this.height ? memory.spots : null;
      const missed = [];
      // The release of a sliding drag (settleNames) places the names once more after measuring, in one batch, every name it
      // left out while a line of it was still an estimate: drawn at every step of the drag, as before the sliding pan, a
      // name in view on the way had been measured; slid, it may never have been, and an estimate that errs wide would keep
      // it out for good.
      const settleNames = this.settleNames; this.settleNames = false;
      const before = settleNames ? labels.map(label => [label.x, label.y, label.above, label.anchor]) : null;
      const placeNames = () => labels.forEach(label => {
        // Widths come from measured text where a line has been drawn before;
        // otherwise from an estimate that errs wide. A margin keeps neighbours
        // apart even when the measurement is a frame old.
        const measure = (line, index) => this.widthCache.get(label.font + (label.kind === 'card' && index === 0 ? 'u' : 'n') + '|' + line) ?? line.length * label.font * (label.kind === 'card' && index === 0 ? .84 : .62);
        const w = Math.max(...label.lines.map(measure)) + 8, h = label.lines.length * (label.font + 3) + 3;
        // An area heading or a constellation name may step aside rather than
        // vanish: below its object, or to either side, when the place above
        // is taken. Star and planet names keep their single place.
        const spots = [{ x: label.x, y: label.y, above: label.above, anchor: label.anchor, edge: label.edge }];
        if (label.alternatives) label.alternatives.forEach(spot => spots.push(spot));
        label.shown = false; label.fallback = false;
        // A name held during a drag is placed after every other name (below), so that it never takes another's place.
        const held = last && label.sector && last.get(label.id);
        if (held) { missed.push({ label, spots, w, h, held }); label.box = { x: label.x * k + t.x - w / 2, y: label.y * k + t.y - h + 3, w, h }; return; }
        if (label.follows) {
          // A follower hangs under the label it follows, flush with its left
          // or right edge, and disappears with it.
          const lead = byId.get(label.follows);
          if (!lead || !lead.shown) { label.box = { x: 0, y: 0, w: 0, h: 0 }; return; }
          const b = lead.box;
          // Under the name (left- or right-aligned), beside it, or above it.
          spots.length = 0; spots.push({ screen: { x: b.x, y: b.y + b.h + 2 } }, { screen: { x: b.x + b.w - w, y: b.y + b.h + 2 } },
            { screen: { x: b.x + b.w + 6, y: b.y } }, { screen: { x: b.x - w - 6, y: b.y } }, { screen: { x: b.x, y: b.y - h - 2 } }, { screen: { x: b.x + b.w - w, y: b.y - h - 2 } });
        }
        for (const spot of spots) {
          const at = spotBox(label, spot, w, h), box = at.box;
          if (!onScreen(box) || collides(box, label)) { label.box = label.box || box; continue; }
          show(label, spot, at);
          break;
        }
        if (!label.shown && label.sector) missed.push({ label, spots, w, h });
        if (!label.box) { const sx = label.x * k + t.x, sy = label.y * k + t.y; label.box = { x: sx - w / 2, y: sy - h + 3, w, h }; }
      });
      // A sector's name (an arXiv category's, on the sector map) that found no free spot lies over roadmap points rather
      // than vanish (issue #28: Number Theory, the largest sector, went unnamed), as a galaxy's name lies over its dust:
      // at the spot in view under the fewest points, the first such in its order, still clear of every other name, of
      // the other sectors, of Mathlib and of the corner controls and the progress card. Its points stay within reach:
      // such a name takes no pointer (below). The names placed above keep their places, since these come after them.
      // A chart takes one such name for every 90,000 square pixels, and at least three, the largest sectors' first: a
      // phone's three, five or six on a laptop's, a dozen on a large screen's, which names every sector there. More crowd
      // the smaller charts, where every sector meets at Mathlib.
      const rooms = Math.max(3, Math.floor(this.width * this.height / 90000));
      let room = rooms;
      // While the reader drags the map, a name that has lain over points as a fallback is held (this.fallbackSpots: the
      // key of its spot, and the points under it when it was chosen): it keeps that spot, without a search, as long as the
      // spot is in view, clear of the other names, of the other sectors and of anything solid but roadmap points, and
      // under no more than twice its points and four more; it takes the pointer again where the spot has come clear.
      // Only a held name whose spot is lost is placed afresh. Choosing every frame made these names hop between spots and
      // blink out (issue #28's review). Held names come after every other name, and before the other fallback names.
      // Only a frame during a drag reads them (this.holding); the gesture's end lets them go and places the names
      // afresh, once (letGo), and a change of scale, a resize or a new universe lets them go too: the picture at rest
      // is always the fresh choice at that camera. Only while the drag goes on can it differ; a name may move once at
      // the release.
      const spotKey = (label, spot) => spot.edge !== undefined ? 'edge:' + spot.edge : spot.x + ',' + spot.y + ',' + spot.anchor + ',' + !!spot.above;
      const chosen = new Map(), searching = [];
      const take = (label, spot, at, points, since) => {
        show(label, spot, at); label.fallback = points > 0; if (label.fallback) room--;
        chosen.set(label.id, { key: spotKey(label, spot), points: since === undefined ? points : since });
      };
      const holdFallbacks = () => missed.forEach(entry => {
        const { label, spots, w, h, held } = entry;
        if (held) {
          const spot = spots.find(candidate => spotKey(label, candidate) === held.key);
          if (spot && (room || !held.points)) {
            const at = spotBox(label, spot, w, h);
            if (onScreen(at.box) && !nearName(at.box)) {
              const points = pointsUnder(at.box, label.ownerId || label.nodeId, label, held.points * 2 + 5);
              if (points >= 0 && (room || !points) && !onOtherDisc(at.box, label)) { take(label, spot, at, points, held.points); return; }
            }
          }
        }
        searching.push(entry);
      });
      const searchFallbacks = () => searching.forEach(({ label, spots, w, h, held }) => {
        // With no room left, a held name whose spot was lost may still take a spot clear of points, as in the first pass.
        if (!room && !held) return;
        let best = null, fewest = room ? Infinity : 1;
        // The cheap tests first; the other sectors' wedges only for a spot that would be chosen so far. A spot under no
        // point would have been taken by the first pass, so one point is the least there can be, but for a held name.
        for (const spot of spots) {
          const at = spotBox(label, spot, w, h);
          if (!onScreen(at.box) || nearName(at.box)) continue;
          const points = pointsUnder(at.box, label.ownerId || label.nodeId, label, fewest);
          if (points < 0 || onOtherDisc(at.box, label)) continue;
          best = { spot, at }; fewest = points;
          if (points <= (held ? 0 : 1)) break;
        }
        if (best) take(label, best.spot, best.at, fewest);
      });
      // Every name, then the sectors' fallback names, from a clean slate.
      const placeAll = () => { placed.length = 0; missed.length = 0; searching.length = 0; chosen.clear(); room = rooms; placeNames(); holdFallbacks(); searchFallbacks(); };
      placeAll();
      if (settleNames) {
        const started = performance.now(), widths = this.widthCache, keyOf = (label, line, index) => label.font + (label.kind === 'card' && index === 0 ? 'u' : 'n') + '|' + line;
        const unmeasured = labels.filter(label => !label.shown && (!label.follows || (byId.get(label.follows) || {}).shown) && label.lines.some((line, index) => !widths.has(keyOf(label, line, index))));
        if (unmeasured.length) {
          // Written as the names are (renderLabels below), unseen, all of them before the first is measured: one layout.
          const scratch = this.layers.label.append('g').attr('visibility', 'hidden'), spans = [];
          unmeasured.forEach(label => {
            const text = scratch.append('g').attr('class', 'tau-label tau-label-' + label.kind).classed('is-active', !!label.active).classed('is-field', !!label.field).classed('is-landmark', !!label.landmark)
              .attr('transform', `scale(${1 / k})`).append('text').attr('text-anchor', label.anchor).attr('font-size', label.font);
            // Every line, in its order, so that each is styled as it is drawn (a card's first line is its heading); only the
            // lines not measured yet are measured.
            label.lines.forEach((line, index) => { const span = text.append('tspan').attr('x', 0).text(line).node(); if (!widths.has(keyOf(label, line, index))) spans.push([keyOf(label, line, index), span]); });
          });
          spans.forEach(([key, span]) => { if (!widths.has(key)) { try { widths.set(key, span.getComputedTextLength()); } catch (_) { /* detached */ } } });
          scratch.remove();
          labels.forEach((label, index) => { [label.x, label.y, label.above, label.anchor] = before[index]; label.shown = false; label.box = undefined; });
          placeAll();
        }
        const stats = this.panStats; stats.namesMeasured = (stats.namesMeasured || 0) + unmeasured.length; stats.namesMs = (stats.namesMs || 0) + performance.now() - started;
      }
      const shown = labels.filter(label => label.shown);
      const join = this.layers.label.selectAll('g.tau-label').data(shown, d => d.id);
      join.exit().remove();
      const enter = join.enter().append('g').attr('class', d => 'tau-label tau-label-' + d.kind).attr('data-label-for', d => d.nodeId);
      enter.append('rect').attr('class', 'tau-label-hit');
      enter.append('text');
      const graph = this;
      enter.filter(d => d.kind === 'field').on('click', d => { d3.event.stopPropagation(); if (Date.now() < graph.suppressClicksUntil) return; graph.zoomTo(d.nodeId); })
        .on('mouseenter', d => { if (!graph.isCoarse && !graph.pointerResting(d3.event)) { graph.hoveredId = d.nodeId; graph.focusHover = false; graph.scheduleHighlight(); } }).on('mouseleave', () => { if (!graph.isCoarse) { graph.hoveredId = null; graph.focusHover = false; graph.scheduleHighlight(); } });
      enter.filter(d => d.kind === 'mathlib').on('click', d => { d3.event.stopPropagation(); if (Date.now() < graph.suppressClicksUntil) return; graph.choose(graph.universe.byId.get(d.nodeId)); })
        .on('mouseenter', d => { if (!graph.isCoarse && !graph.pointerResting(d3.event)) { graph.hoveredId = d.nodeId; graph.focusHover = false; graph.scheduleHighlight(); } }).on('mouseleave', () => { if (!graph.isCoarse) { graph.hoveredId = null; graph.focusHover = false; graph.scheduleHighlight(); } });
      enter.filter(d => d.kind === 'galaxy').on('click', d => { d3.event.stopPropagation(); if (Date.now() < graph.suppressClicksUntil) return; graph.choose(graph.universe.byId.get(d.nodeId)); })
        .on('mouseenter', d => { if (!graph.isCoarse && !graph.pointerResting(d3.event)) { graph.hoveredId = d.nodeId; graph.focusHover = false; graph.scheduleHighlight(); } }).on('mouseleave', () => { if (!graph.isCoarse) { graph.hoveredId = null; graph.focusHover = false; graph.scheduleHighlight(); } });
      const all = enter.merge(join);
      const cache = this.widthCache, key = (d, line, index) => d.font + (d.kind === 'card' && index === 0 ? 'u' : 'n') + '|' + line;
      // A name is written only when what it shows differs from what was last written to it (or a line of it is still to
      // be measured): placing the names again after a hover leaves most of them where they were.
      // Where it is (its transform) is kept apart from what it shows: a name that only moved, as every name does while the
      // camera zooms, gets its transform and nothing else.
      const place = d => `translate(${d.x},${d.y}) scale(${1 / k})`;
      const look = d => [d.kind, d.active, !!d.field, !!d.landmark, !!d.fallback, d.anchor, d.font, d.above, d.box.w, d.box.h, ...d.lines].join('\u0001');
      const changed = all.filter(function (d) {
        const now = look(d), at = place(d);
        if (this.__tauLabel === now && d.lines.every((line, index) => cache.has(key(d, line, index)))) {
          if (this.__tauPlace !== at) { this.__tauPlace = at; this.setAttribute('transform', at); }
          return false;
        }
        this.__tauLabel = now; this.__tauPlace = at; return true;
      });
      changed.classed('is-active', d => d.active).classed('is-field', d => !!d.field).classed('is-landmark', d => !!d.landmark).classed('is-fallback', d => !!d.fallback).attr('transform', d => `translate(${d.x},${d.y}) scale(${1 / k})`);
      let measured = false;
      changed.select('text').attr('text-anchor', d => d.anchor).attr('font-size', d => d.font).each(function (d) {
        const text = d3.select(this); text.selectAll('tspan').remove();
        d.lines.forEach((line, index) => {
          const span = text.append('tspan').attr('x', 0).attr('y', d.above ? -(d.lines.length - 1 - index) * (d.font + 3) : index * (d.font + 3)).text(line);
          if (!cache.has(key(d, line, index))) { try { cache.set(key(d, line, index), span.node().getComputedTextLength()); measured = true; } catch (_) { /* detached */ } }
        });
      });
      changed.select('rect').attr('x', d => d.anchor === 'middle' ? -d.box.w / 2 : d.anchor === 'end' ? -d.box.w : 0).attr('y', d => d.above ? -d.box.h + 3 : -d.font).attr('width', d => d.box.w).attr('height', d => d.box.h)
        // A sector's name that lies over roadmap points as a fallback takes no pointer, so the points under it are hovered
        // and clicked as anywhere else; its sector is reached through them, or the name once it has room.
        .style('pointer-events', d => (d.kind === 'galaxy' || d.kind === 'field') && !d.fallback ? 'all' : 'none');
      // A frame that measured new text is laid out again with the measured widths: it keeps no held names, so that the
      // next is a fresh choice.
      this.fallbackSpots = measured ? null : { k, width: this.width, height: this.height, spots: chosen };
      if (measured) { this.labelsDue = true; this.queueFrame(); }
    }

    overlayBoxes() {
      // The corner controls and the progress card, in chart coordinates, padded by a few pixels.
      const host = this.container && this.container.parentNode;
      if (!host) return [];
      // The card grows and shrinks with what it reports (src/app.js): a change of its size clears the boxes kept.
      if (!this.overlayWatch && typeof ResizeObserver === 'function') {
        this.overlayWatch = new ResizeObserver(() => { this.overlayCache = null; this.scheduleRender(); });
        host.querySelectorAll('.atlas-progress').forEach(el => this.overlayWatch.observe(el));
      }
      const hint = host.querySelector('.graph-hint'), key = this.width + 'x' + this.height + '|' + (hint ? hint.textContent : '');
      if (this.overlayCache && this.overlayCache.key === key) return this.overlayCache.boxes;
      const base = this.container.getBoundingClientRect();
      const boxes = Array.from(host.querySelectorAll('.graph-tools, .graph-hint, .atlas-progress')).map(el => el.getBoundingClientRect()).filter(b => b.width > 0 && b.height > 0)
        .map(b => ({ x: b.left - base.left - 4, y: b.top - base.top - 4, w: b.width + 8, h: b.height + 8 }));
      this.overlayCache = { key, boxes };
      return boxes;
    }

    renderLinks(activeNode, k) {
      const links = [];
      this.linksFor = activeNode ? activeNode.id : null;
      if (activeNode) {
        const universe = this.universe;
        // A gentle quadratic curve from a to b, and the point halfway along it.
        const curve = (a, b, bend) => {
          const dx = b.x - a.x, dy = b.y - a.y, length = Math.max(1, Math.hypot(dx, dy));
          const mx = (a.x + b.x) / 2 - dy / length * bend, my = (a.y + b.y) / 2 + dx / length * bend;
          return { path: `M${a.x},${a.y}Q${mx},${my} ${b.x},${b.y}`, mid: { x: (a.x + 2 * mx + b.x) / 4, y: (a.y + 2 * my + b.y) / 4 }, ends: [a.x, a.y, mx, my, b.x, b.y] };
        };
        // The edges at the object, in the order of their lists (edgeIndex): a link's id is its edge's place in its list.
        const at = (list, kind) => (this.edgeIndex[kind].get(activeNode.id) || []).map(index => [list[index], index]);
        if (activeNode.level === 'star') at(universe.starEdges, 'star').forEach(([edge, index]) => {
          const a = universe.byId.get(edge.source), b = universe.byId.get(edge.target);
          links.push({ id: 'star:' + index, ...curve(a, b, Math.min(12, Math.hypot(b.x - a.x, b.y - a.y) * .12)), arrow: true, reference: false,
            level: 'star', source: edge.source, target: edge.target });
        });
        if (activeNode.level === 'constellation') {
          at(universe.constellationEdges, 'constellation').forEach(([edge, index]) => {
            const a = universe.byId.get(edge.source), b = universe.byId.get(edge.target);
            links.push({ id: 'roadmap:' + index, ...curve(a, b, Math.min(60, Math.hypot(b.x - a.x, b.y - a.y) * .1)), arrow: true, reference: false,
              level: 'constellation', source: edge.source, target: edge.target, count: edge.count });
          });
          if (this.showReferences) at(universe.relatedEdges, 'related').forEach(([edge, index]) => {
            const a = universe.byId.get(edge.source), b = universe.byId.get(edge.target);
            links.push({ id: 'related:' + index, ...curve(a, b, 0), arrow: false, reference: true, level: 'constellation', source: edge.source, target: edge.target });
          });
        }
        // A paper draws a line from each roadmap it builds on, like the lines between roadmaps,
        // ending at the rim of its diamond (which keeps its size on screen) rather than under it.
        if (activeNode.level === 'artefact') at(universe.artefactEdges || [], 'artefact').forEach(([edge, index]) => {
          const a = universe.byId.get(edge.source), b = universe.byId.get(edge.target);
          if (!a || !b) return;
          const dx = b.x - a.x, dy = b.y - a.y, length = Math.max(1e-6, Math.hypot(dx, dy)), gap = Math.min(length / 2, 11 / k);
          links.push({ id: 'paper:' + index, ...curve(a, { x: b.x - dx / length * gap, y: b.y - dy / length * gap }, Math.min(40, length * .1)), arrow: true,
            reference: false, level: 'artefact', source: edge.source, target: edge.target, count: edge.count, whole: edge.whole });
        });
      }
      // The wide invisible edge that picks a link out keeps clear of an end drawn as a dot, by exactly the dot's hit
      // (roadmapPointR, starDotR): the dots take the pointer over the links, and the link takes it up to their rim. An
      // opened roadmap's disc and a paper do not cut it, so that the link is picked where it runs over the disc. It runs
      // along the same curve, cut at both ends (the curve's blossom gives the piece between).
      const coarse = this.isCoarse, clearance = id => { const node = this.universe && this.universe.byId.get(id);
        if (!node) return 0;
        return node.level === 'constellation' ? roadmapPointR(node, k, coarse) : node.level === 'star' ? starDotR(node, k, coarse) : 0; };
      const blossom = (u, v, a, b, c) => (1 - u) * (1 - v) * a + ((1 - u) * v + u * (1 - v)) * b + u * v * c;
      links.forEach(link => {
        const [x0, y0, x1, y1, x2, y2] = link.ends, length = Math.max(1e-6, Math.hypot(x2 - x0, y2 - y0));
        const s = Math.min(.45, clearance(link.source) / length), t = Math.max(.55, 1 - clearance(link.target) / length);
        link.hit = `M${blossom(s, s, x0, x1, x2)},${blossom(s, s, y0, y1, y2)}Q${blossom(s, t, x0, x1, x2)},${blossom(s, t, y0, y1, y2)} `
          + `${blossom(t, t, x0, x1, x2)},${blossom(t, t, y0, y1, y2)}`;
      });
      if (this.selectedLinkId && !links.some(link => link.id === this.selectedLinkId)) { this.selectedLinkId = null; this.linkPin = null; }
      const chosen = this.selectedLinkId, near = this.hoveredLinkId;
      const join = this.layers.link.selectAll('path.tau-link').data(links, d => d.id);
      join.exit().remove();
      join.enter().append('path').attr('class', d => 'tau-link' + (d.reference ? ' is-reference tau-reference-edge' : '')).attr('vector-effect', 'non-scaling-stroke').merge(join)
        .classed('is-selected', d => d.id === chosen)
        .attr('d', d => d.path).attr('stroke-width', d => d.id === chosen ? 2.4 : d.id === near ? 1.8 : 1.1)
        .attr('opacity', d => d.id === chosen || d.id === near ? 1 : chosen ? .22 : .6).attr('stroke-dasharray', d => d.reference ? '2 6' : null)
        .attr('marker-end', d => d.arrow ? 'url(#' + this.id + '-arrow)' : null);
      // Each link has a wide invisible stroke on top, so that a pointer or a
      // finger can pick it out; selecting it names the two things it joins.
      const graph = this, name = id => { const node = this.universe.byId.get(id); return (node && (node.label || node.title)) || id; };
      const hits = this.layers.link.selectAll('path.tau-link-hit').data(links, d => d.id);
      hits.exit().remove();
      hits.enter().append('path').attr('class', 'tau-link-hit').attr('vector-effect', 'non-scaling-stroke').attr('stroke-width', 14).attr('tabindex', 0).attr('role', 'button')
        // A second click, or Enter, on the selected link rides it (rideLink).
        .on('click', d => { d3.event.stopPropagation(); if (Date.now() < graph.suppressClicksUntil) return; if (graph.selectedLinkId === d.id && graph.rideLink(d.id)) return; graph.chooseLink(graph.selectedLinkId === d.id ? null : d.id); })
        .on('keydown', d => { if (d3.event.key !== 'Enter' && d3.event.key !== ' ') return; d3.event.preventDefault(); if (d3.event.repeat) return; if (graph.selectedLinkId === d.id && graph.rideLink(d.id)) return; graph.chooseLink(d.id); })
        // A link is picked out wherever the pointer is on it: the dots it passes take the pointer over it.
        .on('mousemove', d => {
          if (graph.isCoarse || graph.pointerResting(d3.event)) return;
          if (d.id !== graph.hoveredLinkId) { graph.hoveredLinkId = d.id; graph.scheduleHighlight(); }
        })
        .on('mouseleave', () => { if (!graph.isCoarse) { graph.hoveredLinkId = null; if (!graph.keepsHover(d3.event)) { graph.hoveredId = null; graph.focusHover = false; } graph.scheduleHighlight(); } })
        .merge(hits).attr('d', d => d.hit).attr('data-source', d => d.source).attr('data-target', d => d.target)
        .attr('aria-label', d => `${d.reference ? 'Related plans' : d.level === 'artefact' ? 'Needed by the paper' : 'Prerequisite'}: ${name(d.source)} to ${name(d.target)}`);
      this.renderLinkCard(links.find(link => link.id === chosen), name, k);
      this.linkList = links;
    }

    // The last press was on a map riding a link: it stops that ride (at a touch, before its mouse events).
    stopsRide() { const ride = this.ridePressed; return !!ride && (ride === this.riding || ride === this.rideStopped); }

    // A ride along a link: the camera eases out a little, moves to the link's far end (rideEnd) and eases back in to the
    // scale it had (ridePath, as d3-zoom's interpolator for this one travel), centred on it; there the far end is selected
    // where the camera is (the page's onPick) and the link stays selected: it is in the far end's list too, but for a
    // paper's link, whose list is the paper's and stays pinned to it. A wheel, a press or a touch (the zoom gesture
    // interrupts it) or any key (not a held one's repeats) stops it where it is, the selection unchanged. What stops it does
    // no more than that: not the press's focus or click, an Escape, or an Enter, a Space or a Tab on the map (another
    // object's focus would let the link go). With reduced motion it is done at once. Returns false when there is no such link.
    rideLink(id) {
      const link = (this.linkList || []).find(l => l.id === id), u = this.universe, A = link && u.byId.get(link.source), B = link && u.byId.get(link.target);
      if (!A || !B || !Number.isFinite(A.x) || !Number.isFinite(B.x)) return false;
      const t = this.transform, k = t.k, w = this.width, h = this.height, centre = [(w / 2 - t.x) / k, (h / 2 - t.y) / k];
      const view = { x0: -t.x / k, y0: -t.y / k, x1: (w - t.x) / k, y1: (h - t.y) / k };
      const from = this.selectedId === A.id || this.selectedId === B.id ? this.selectedId : this.linksFor;  // a paper's pinned list, back from the roadmap
      const end = TauGraph.rideEnd([A, B], view, centre, from);
      const target = d3.zoomIdentity.translate(w / 2 - end.x * k, h / 2 - end.y * k).scale(k);
      const arrive = () => {
        if (this.options.onPick) this.options.onPick(end); else this.select(end.id);
        this.selectedLinkId = id; this.linkPin = link.level === 'artefact' ? link.target : null; this.scheduleRender();
      };
      this.zoomHost.interrupt();
      this.pointerAtTravel = this.pointer ? this.pointer.slice() : null;
      if (!this.isCoarse) { this.hoveredId = null; this.focusHover = false; }
      if (window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches) { this.zoomHost.call(this.zoom.transform, target); arrive(); this.scheduleFocus(); return true; }
      const path = TauGraph.ridePath(centre, [end.x, end.y], k, Math.min(w, h)), kept = this.zoom.interpolate();
      const onKey = event => {
        if (event.repeat) return;
        if (event.key === 'Escape' || ['Enter', ' ', 'Tab'].includes(event.key) && (event.target === document.body || this.container.contains(event.target))) { event.stopPropagation(); event.preventDefault(); }
        this.zoomHost.interrupt();
      }, done = () => { document.removeEventListener('keydown', onKey, true); this.zoom.interpolate(kept); this.busy = false; this.riding = null; };
      document.addEventListener('keydown', onKey, true);
      this.busy = true; this.riding = { id, to: end.id, k, duration: path.duration, kMid: path.kMid };
      // d3-zoom reads its interpolator when the transition starts (its tween's set-up); the next tween's set-up, right
      // after, puts the usual one back.
      this.zoom.interpolate(path.interpolate);
      this.zoomHost.transition().duration(path.duration).ease(d3.easeLinear).call(this.zoom.transform, target)
        .tween('ride', () => { this.zoom.interpolate(kept); return null; })
        .on('end.travel', () => { done(); arrive(); this.scheduleFocus(); }).on('interrupt.travel cancel.travel', () => { this.rideStopped = this.riding; done(); });  // cancel: stopped before its first step
      return true;
    }

    // The end of a link to ride to: ends [{ id, x, y }] (map units), the view's rectangle in map units { x0, y0, x1, y1 },
    // its centre [cx, cy], and the object ridden from (owner: the selected one, or the one whose links are shown). Both
    // ends in view: the one that is not the owner (the farther one when neither is); else the one farther from the view's
    // centre.
    static rideEnd(ends, view, centre, owner) {
      const inView = e => e.x >= view.x0 && e.x <= view.x1 && e.y >= view.y0 && e.y <= view.y1;
      const far = (a, b) => Math.hypot(a.x - centre[0], a.y - centre[1]) >= Math.hypot(b.x - centre[0], b.y - centre[1]) ? a : b;
      const [a, b] = ends;
      if (inView(a) && inView(b)) return a.id === owner ? b : b.id === owner ? a : far(a, b);
      return far(a, b);
    }
    // The ride's camera, from the view (centre `from`, scale k) to the far end (`to`, the same k), on a chart whose smaller
    // side is `side` px: the view's width dips mid-way, so that the scale falls to kMid, at most to a quarter of k and only
    // as far as needed to show about 1.2 charts of the ride's length (a short ride hardly zooms out); the centre moves on
    // a cubic ease. Its time: .6 s, and .4 s more for each doubling of the ride's length in charts, at most 1.8 s.
    // interpolate is d3-zoom's (zoom.interpolate): ([cx, cy, w], [cx, cy, w]) -> t -> [cx, cy, w].
    static ridePath(from, to, k, side) {
      const px = Math.hypot(to[0] - from[0], to[1] - from[1]) * k, boxes = px / Math.max(1, side);
      const kMid = k * Math.max(.25, Math.min(1, 1 / Math.max(1e-9, boxes / 1.2)));
      const duration = Math.round(Math.max(600, Math.min(1800, 600 + 400 * Math.log2(1 + boxes))));
      const ease = t => t < .5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
      const interpolate = (a, b) => t => {
        const s = ease(t), dip = Math.pow(k / kMid, Math.sin(Math.PI * t));
        return [a[0] + (b[0] - a[0]) * s, a[1] + (b[1] - a[1]) * s, a[2] * Math.pow(b[2] / a[2], t) * dip];
      };
      return { kMid, duration, interpolate };
    }

    // A link selected (a click, Enter) or let go (null): its list is pinned to the object it was drawn for.
    chooseLink(id) { this.selectedLinkId = id; this.linkPin = id ? this.linksFor : null; this.scheduleHighlight(); }

    // The card of a selected link: what kind of link it is, and its two ends,
    // prerequisite first; either name travels to its end.
    renderLinkCard(link, name, k) {
      const card = this.overlay.selectAll('g.tau-link-card').data(link ? [link] : [], d => d.id);
      card.exit().remove();
      if (!link) return;
      const g = card.enter().append('g').attr('class', 'tau-link-card').merge(card);
      g.selectAll('*').remove();
      const font = this.isCoarse ? 13 : 12, pad = 8, line = font + 7;
      const caption = link.reference ? 'Related plans' : link.level === 'artefact'
        ? 'Needed by the paper · ' + (link.whole ? 'the whole roadmap' : link.count ? `${link.count} layer${link.count === 1 ? '' : 's'}` : 'the roadmap it builds on most')
        : `${link.level === 'star' ? 'Layer' : 'Roadmap'} prerequisite` + (link.count ? ` · ${link.count} layer link${link.count === 1 ? '' : 's'}` : '');
      const ends = [[link.source, link.reference ? '' : ''], [link.target, link.reference ? '↔ ' : '→ ']];
      const box = g.append('rect').attr('class', 'tau-link-card-box').attr('rx', 4);
      g.append('text').attr('class', 'tau-link-card-caption').attr('x', pad).attr('y', pad + 9).attr('font-size', 9).text(caption);
      const graph = this;
      let width = caption.length * 6.2;
      ends.forEach(([id, prefix], index) => {
        const label = prefix + name(id), y = pad + 14 + (index + 1) * line - 6;
        const end = g.append('g').attr('data-end', index ? 'target' : 'source').attr('data-node-id', id)
          .on('click', () => { d3.event.stopPropagation(); graph.selectedLinkId = null; graph.linkPin = null; const node = graph.universe.byId.get(id); if (node) graph.options.onSelect?.(node); });
        const hit = end.append('rect').attr('x', pad - 3).attr('y', y - font).attr('height', line);
        const text = end.append('text').attr('x', pad).attr('y', y).attr('font-size', font).text(label);
        let measured = label.length * font * .6;
        try { measured = text.node().getComputedTextLength(); } catch (_) { /* detached */ }
        hit.attr('width', measured + 6);
        width = Math.max(width, measured);
      });
      const w = Math.ceil(width + pad * 2), h = pad * 2 + 14 + 2 * line - 4;
      box.attr('width', w).attr('height', h);
      // Beside the middle of the link, kept wholly on the chart.
      const t = this.transform, sx = link.mid.x * t.k + t.x, sy = link.mid.y * t.k + t.y;
      const x = Math.max(4, Math.min(this.width - w - 4, sx + 12)), y = Math.max(4, Math.min(this.height - h - 4, sy + 12));
      g.attr('transform', `translate(${x},${y})`);
    }

    // Whether the pointer, leaving for event.relatedTarget, is still on the hovered object or on one of its links. A
    // hovered roadmap's links are drawn above it, and their wide edges start at its dot, or at an opened roadmap's
    // centre: without this the hover would end there, the links go, and the hover begin again.
    keepsHover(event) {
      const to = event && event.relatedTarget, id = this.hoveredId;
      if (!id || !to || !to.closest) return false;
      if (to.classList && to.classList.contains('tau-link-hit')) return to.getAttribute('data-source') === id || to.getAttribute('data-target') === id;
      const owner = to.closest('[data-node-id]');
      return !!owner && owner.getAttribute('data-node-id') === id;
    }


    // True while the pointer has not moved since the camera last travelled.
    pointerResting(event) {
      const at = this.pointerAtTravel;
      return !!(at && event && Math.abs(event.clientX - at[0]) < 1.5 && Math.abs(event.clientY - at[1]) < 1.5);
    }

    // The hit shapes in the layers that only take the pointer (starArea, roadmapDot) act as their marks do for the
    // pointer; a press on one focuses its mark (found in markLayer), as a press on the mark itself does, and nothing
    // else. They get no focus or key handlers: an SVG shape with a focus listener is a Tab stop in Chromium.
    bindProxy(selection, markLayer) {
      this.bindPointer(selection);
      selection.on('mousedown', d => {
        if (this.stopsRide()) return;
        const mark = markLayer.selectAll('g.tau-node').filter(m => m.id === d.id).node();
        if (!mark) return;
        d3.event.preventDefault(); mark.focus({ preventScroll: true });
      });
    }

    bindPointer(selection) {
      const graph = this;
      return selection.on('click', d => { d3.event.stopPropagation(); if (Date.now() < graph.suppressClicksUntil) return; graph.choose(d); })
        .on('mouseenter', d => { if (!graph.isCoarse && !graph.pointerResting(d3.event)) { graph.hoveredId = d.id; graph.focusHover = false; graph.scheduleHighlight(); } })
        .on('mouseleave', () => { if (!graph.isCoarse && !graph.keepsHover(d3.event)) { graph.hoveredId = null; graph.focusHover = false; graph.scheduleHighlight(); } });
    }

    bindInteractions(selection) {
      const graph = this;
      this.bindPointer(selection)
        .on('focus', d => { graph.hoveredId = d.id; graph.focusHover = true; graph.scheduleHighlight(); }).on('blur', () => { graph.hoveredId = null; graph.focusHover = false; graph.scheduleHighlight(); })
        .on('keydown', d => { if (d3.event.key !== 'Enter' && d3.event.key !== ' ') return; d3.event.preventDefault(); d3.event.stopPropagation(); graph.choose(d); });
    }

    // An object chosen on the map (a click, a tap, Enter on its mark; not the link card's ends, which open theirs at once):
    // one not selected is only selected, where the camera is (the page's onPick); the selected one is opened (onSelect:
    // the page travels to it).
    choose(node) {
      if (!node) return;
      if (this.options.onPick && node.id !== this.selectedId) this.options.onPick(node); else this.options.onSelect?.(node);
    }

    // ----- selection ----------------------------------------------------------
    select(id, fromBackground) {
      this.selectedId = this.universe && this.universe.byId.has(id) ? id : null;
      // A Mathlib item is on the disk: selecting one (from the address, say) opens it.
      if (this.selectedId && this.universe.byId.get(this.selectedId).level === 'mathlib' && this.diskState !== 'open') this.setDisk('open', false);
      this.selectedLinkId = null; this.linkPin = null;
      this.scheduleRender();
      if (fromBackground && this.options.onClear) this.options.onClear();
      return this;
    }

    // ----- camera ---------------------------------------------------------------
    footprint(id) {
      const node = this.universe && this.universe.byId.get(id);
      if (!node) return null;
      if (node.level === 'field') return { x: node.left, y: node.top, w: node.w, h: node.h };
      if (node.level === 'galaxy') return { x: node.x - node.rx, y: node.y - node.ry, w: node.rx * 2, h: node.ry * 2 };
      if (node.level === 'constellation') { const r = Math.max(node.r * 1.45, 26); return { x: node.x - r, y: node.y - r * 1.15, w: r * 2, h: r * 2.15 }; }
      if (node.level === 'star') { const r = Math.max(node.room * 1.35, node.r * 9); return { x: node.x - r, y: node.y - r, w: r * 2, h: r * 2 }; }
      if (node.level === 'planet') return this.footprint(node.starId);
      if (node.level === 'artefact') return this.footprint(node.constellationId);
      return null;
    }

    transformFor(rect) {
      // Portrait phones keep the zoom controls clear; a short landscape chart
      // needs its height more than that margin and gets a smaller reserve.
      const reserve = this.width < 600 ? 56 : this.height < 400 ? 24 : 0, usable = this.height - reserve;
      const scale = Math.max(.015, Math.min(900, (this.width - 36) / rect.w, (usable - 36) / rect.h));
      return d3.zoomIdentity.translate(this.width / 2 - (rect.x + rect.w / 2) * scale, usable / 2 - (rect.y + rect.h / 2) * scale).scale(scale);
    }

    travel(transform, animate) {
      this.zoomHost.interrupt();
      this.pointerAtTravel = this.pointer ? this.pointer.slice() : null;
      if (!this.isCoarse) { this.hoveredId = null; this.focusHover = false; }
      if (!animate || (matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches)) { this.zoomHost.call(this.zoom.transform, transform); return this; }
      this.busy = true;
      this.zoomHost.transition().duration(240).ease(d3.easeCubicOut).call(this.zoom.transform, transform)
        .on('end.travel', () => { this.busy = false; this.scheduleFocus(); }).on('interrupt.travel cancel.travel', () => { this.busy = false; });  // cancel: stopped before its first step
      return this;
    }

    // After the chart lost its lower part (it was `height` px high; a panel opened below it): a mark whose middle was in
    // sight and is now past the lower edge, or within 24 px of it, is brought a quarter of the chart's height above that
    // edge (at least 48 px, at most half the height), at the same scale. Any other stays where it is. Not on the open
    // Mathlib disk, where the reader's place is kept another way (keepCentreFrom).
    keepInSight(node, height) {
      const t = this.transform, y = node.y * t.k + t.y;
      if (!Number.isFinite(y) || this.diskState === 'open' || y > height || y <= this.height - 24) return this;
      const above = Math.min(this.height / 2, Math.max(48, this.height / 4));
      return this.travel(d3.zoomIdentity.translate(t.x, t.y + this.height - above - y).scale(t.k), true);
    }

    // Headings and names live in screen pixels, so the room kept for them
    // above a frame is converted from pixels at the scale the frame will get.
    transformWithHeadroom(rect, topPx, bottomPx) {
      const first = this.transformFor(rect).k;
      return this.transformFor({ x: rect.x, y: rect.y - topPx / first, w: rect.w, h: rect.h + (topPx + bottomPx) / first });
    }
    zoomTo(id, animate) {
      const rect = this.footprint(id), node = this.universe && this.universe.byId.get(id);
      if (!rect) return this;
      const headroom = node && (node.level === 'galaxy' || node.level === 'field') ? 44 : node && node.level === 'constellation' ? 36 : 24;
      return this.travel(this.transformWithHeadroom(rect, headroom, 8), animate !== false);
    }
    // The whole universe at the scale a desktop chart gives it. A chart much
    // smaller than that (a phone) keeps the scale instead of shrinking the map,
    // with Mathlib a third of the way across, and the reader pans to see the rest.
    overviewTransform() {
      if (this.universe.layout === 'sectors' && this.universe.core) {
        // At least the scale a desktop window gives it, so a phone shows part of the map as a desktop does, to pan.
        const core = this.universe.core, reserve = this.width < 600 ? 56 : this.height < 400 ? 24 : 0, across = radius => (radius - 48) / (2 * this.universe.overviewRadius);
        const k = Math.max(.02, across(Math.min(this.width, this.height - reserve)), across(Math.min(REFERENCE_CHART.width, REFERENCE_CHART.height)));
        return d3.zoomIdentity.translate(this.width / 2 - core.x * k, (this.height - reserve) / 2 - core.y * k).scale(k);
      }
      const b = this.universe.bounds, rect = { x: b.x - 40, y: b.y, w: b.w + 80, h: b.h };
      const fit = this.transformWithHeadroom(rect, 48, 12);
      const core = this.universe.core;
      if (!core) return fit;
      const reference = (width, height) => {
        const first = Math.min((width - 36) / rect.w, (height - 36) / rect.h);
        return Math.min((width - 36) / rect.w, (height - 36) / (rect.h + 60 / first));
      };
      const k = reference(REFERENCE_CHART.width, REFERENCE_CHART.height);
      // A chart that shows everything at two thirds of that scale or more
      // (a laptop) still shows everything.
      if (fit.k >= k * .65) return fit;
      const reserve = this.width < 600 ? 56 : this.height < 400 ? 24 : 0;
      return d3.zoomIdentity.translate(this.width * .35 - core.x * k, (this.height - reserve) / 2 - core.y * k).scale(k);
    }
    fitAll(animate) { if (!this.universe) return this; return this.travel(this.overviewTransform(), animate !== false); }
    fit(animate) { return this.lastFocus && this.lastFocus.id ? this.zoomTo(this.lastFocus.id, animate) : this.fitAll(animate); }
    // Whether the camera shows (about) the whole universe: its scale is at most
    // the given multiple of the scale that fits everything.
    atOverview(factor) { if (!this.universe) return true; return this.transform.k <= this.overviewTransform().k * (factor || 1.25); }
    zoomIn() { this.zoomHost.transition().duration(140).call(this.zoom.scaleBy, 2.4); return this; }
    zoomOut() { this.zoomHost.transition().duration(140).call(this.zoom.scaleBy, 1 / 2.4); return this; }
    captureCamera() { return { x: this.transform.x, y: this.transform.y, k: this.transform.k, width: this.width, height: this.height }; }
    restoreCamera(camera) {
      if (!camera || ![camera.x, camera.y, camera.k].every(Number.isFinite) || camera.k <= 0) return this;
      const x = camera.x + (this.width - (camera.width || this.width)) / 2, y = camera.y + (this.height - (camera.height || this.height)) / 2;
      this.zoomHost.interrupt(); this.zoomHost.call(this.zoom.transform, d3.zoomIdentity.translate(x, y).scale(camera.k));
      return this;
    }

    // The camera decides what the reader is looking at: the galaxy that fills
    // the view, the constellation under its centre, the star whose system is
    // in front of them. This drives the address bar and breadcrumbs without
    // ever relaying out the scene.
    // How far a point is from a galaxy, in units of its size: within 1 inside it. A sector is measured across its
    // wedge and along it; any other galaxy by its ellipse.
    reachOf(g, x, y) {
      if (!g.sector) return Math.hypot((x - g.x) / g.rx, (y - g.y) / g.ry);
      const off = Math.atan2(y, x) - (g.a0 + g.a1) / 2, across = Math.abs(Math.atan2(Math.sin(off), Math.cos(off))) / Math.max(1e-6, (g.a1 - g.a0) / 2);
      return Math.max(across, Math.abs(Math.hypot(x, y) - (g.r0 + g.r1) / 2) / Math.max(1, (g.r1 - g.r0) / 2));
    }

    focus() {
      if (!this.universe) return { level: 'all', id: null };
      const k = this.transform.k, cx = (this.width / 2 - this.transform.x) / k, cy = (this.height / 2 - this.transform.y) / k;
      if (this.diskState === 'open' && this.universe.disk && Math.hypot(cx, cy) <= this.universe.disk.outer) return { level: 'all', id: null };
      // An object is "in focus" when the camera is at least a good fraction of
      // the scale that fits it and its centre is near the middle of the view.
      const fitScale = id => this.transformFor(this.footprint(id)).k;
      let galaxy = null;
      if (this.universe.layout === 'sectors') {
        let nearest = Infinity;
        this.universe.galaxies.forEach(g => { const reach = this.reachOf(g, cx, cy); if (reach <= 1.2 && reach < nearest && k >= fitScale(g.id) * .6) { nearest = reach; galaxy = g; } });
      } else this.universe.galaxies.forEach(g => { if (((cx - g.x) / (g.rx * 1.2)) ** 2 + ((cy - g.y) / (g.ry * 1.2)) ** 2 <= 1 && k >= fitScale(g.id) * .6) galaxy = g; });
      // Between galaxies, a camera that is still well inside the universe
      // belongs to the nearest galaxy; only a wide view, or empty space far
      // from every galaxy, is the whole universe.
      if (!galaxy && !this.atOverview(2.2)) {
        let nearest = Infinity;
        this.universe.galaxies.forEach(g => { const e = this.reachOf(g, cx, cy); if (e < nearest && e <= 2.5 && k >= fitScale(g.id) * .6) { nearest = e; galaxy = g; } });
      }
      if (!galaxy) return { level: 'all', id: null };
      let constellation = null, best = Infinity;
      galaxy.constellationIds.forEach(id => { const c = this.universe.byId.get(id); const d = Math.hypot(cx - c.x, cy - c.y); if (d < c.r * 1.8 + 30 / k && d < best && k >= fitScale(id) * .5) { best = d; constellation = c; } });
      if (!constellation) return { level: 'galaxy', id: galaxy.id };
      let star = null; best = Infinity;
      constellation.starIds.forEach(id => { const s = this.universe.byId.get(id); const d = Math.hypot(cx - s.x, cy - s.y); if (d < s.room * 1.6 + 12 / k && d < best && k >= fitScale(id) * .5) { best = d; star = s; } });
      if (star) return { level: 'star', id: star.id, constellationId: constellation.id, galaxyId: galaxy.id };
      return { level: 'constellation', id: constellation.id, galaxyId: galaxy.id };
    }

    scheduleFocus() {
      clearTimeout(this.focusTimer);
      this.focusTimer = setTimeout(() => {
        if (this.destroyed || this.busy) return;
        const focus = this.focus();
        if (this.lastFocus && this.lastFocus.level === focus.level && this.lastFocus.id === focus.id) return;
        this.lastFocus = focus;
        this.options.onFocus?.(focus);
      }, 90);
    }

    // ----- export and diagnostics ------------------------------------------------
    exportSVG() {
      this.settlePan(true); this.positionLive();  // every star's circle, as the file holds them all
      const source = this.svg.node(), clone = source.cloneNode(true), names = this.layers.label.node(), card = this.overlay.node();
      // The file is one drawing: the names go back to the top of the map, and the link card after it (the constructor draws
      // them above it). Each is copied on its own, its elements paired with their copies, and laid into the map's copy after.
      const parts = [[source, clone], [names, names.cloneNode(true)], [card, card.cloneNode(true)]];
      const box = { x: -this.transform.x / this.transform.k, y: -this.transform.y / this.transform.k, w: this.width / this.transform.k, h: this.height / this.transform.k };
      const presentation = ['color', 'fill', 'fill-opacity', 'fill-rule', 'stroke', 'stroke-width', 'stroke-opacity', 'stroke-dasharray', 'stroke-dashoffset', 'stroke-linecap', 'stroke-linejoin', 'stroke-miterlimit',
        'opacity', 'font-family', 'font-size', 'font-style', 'font-weight', 'font-variant', 'letter-spacing', 'word-spacing', 'text-anchor', 'dominant-baseline', 'text-decoration', 'paint-order', 'vector-effect', 'visibility', 'display', 'rx', 'ry'];
      const now = this.now(), still = !!(this.reducedMotion && this.reducedMotion.matches), plain = !!(this.plainStars && this.plainStars.matches), look = {};
      parts.forEach(([original, copied]) => { const copies = [copied, ...copied.querySelectorAll('*')]; [original, ...original.querySelectorAll('*')].forEach((element, index) => {
        const copy = copies[index], tag = element.tagName.toLowerCase();
        if (['style', 'title', 'desc', 'defs'].includes(tag) || element.closest(PROXY_LAYERS)) return;
        const computed = window.getComputedStyle(element);
        copy.removeAttribute('style');
        presentation.forEach(property => {
          let value = computed.getPropertyValue(property);
          if (!value || value === 'auto' || value === 'normal' && ['letter-spacing', 'word-spacing'].includes(property)) return;
          if (/url\(/.test(value)) { const fragment = value.match(/#([^"')]+)["']?\)/); if (!fragment || !source.querySelector('[id="' + fragment[1].replace(/"/g, '') + '"]')) return; value = 'url(#' + fragment[1] + ')'; }
          copy.style.setProperty(property, value, 'important');
        });
        // An open pull request's circles are unseen, drawn on the canvas (drawStars): in the file they have the opacity the
        // canvas gives them now, at their nominal size (the twinkle's and the flare's scale is left out).
        if (!plain && tag === 'circle' && element.parentNode.classList.contains('tau-live')) {
          this.starLook(element.parentNode, now, still, look);
          copy.style.setProperty('opacity', String(+look.opacity.toFixed(6)), 'important'); copy.style.setProperty('fill-opacity', '1', 'important');
        }
        copy.removeAttribute('tabindex'); if (copy.getAttribute('role') === 'button') copy.removeAttribute('role'); copy.removeAttribute('aria-pressed');
      }); });
      clone.querySelector('.tau-viewport').appendChild(parts[1][1]); clone.appendChild(parts[2][1]); clone.removeAttribute('aria-owns');
      clone.querySelectorAll('style').forEach(style => style.remove());
      // The layers that only take the pointer draw nothing.
      clone.querySelectorAll(PROXY_LAYERS).forEach(layer => layer.remove());
      clone.querySelectorAll('title').forEach(title => { title.textContent = title.textContent.replace(/\nClick to .*$/, ''); });
      const backdrop = document.createElementNS(SVG_NS, 'rect');
      backdrop.setAttribute('class', 'tau-export-background'); backdrop.setAttribute('x', box.x); backdrop.setAttribute('y', box.y); backdrop.setAttribute('width', box.w); backdrop.setAttribute('height', box.h); backdrop.setAttribute('fill', BACKGROUND);
      clone.insertBefore(backdrop, clone.querySelector('.tau-viewport'));
      clone.setAttribute('xmlns', SVG_NS); clone.setAttribute('width', Math.ceil(this.width)); clone.setAttribute('height', Math.ceil(this.height));
      clone.setAttribute('viewBox', [box.x, box.y, box.w, box.h].join(' ')); clone.setAttribute('role', 'img'); clone.setAttribute('aria-label', 'Tau Ceti mathematics universe');
      clone.style.setProperty('background-color', BACKGROUND);
      clone.querySelector('.tau-viewport').removeAttribute('transform');
      return '<?xml version="1.0" encoding="UTF-8"?>\n' + new XMLSerializer().serializeToString(clone);
    }

    // ----- queries and state ---------------------------------------------------------
    // What the tests (and, later, a second renderer) ask of the map. Points are in CSS pixels of the chart's box, its
    // top-left corner at 0, 0. A box under 160 pixels either way shows the map's this.width by this.height scaled down
    // into it and centred (resize, drawStars): boxFit is that scale and offset, 1 and 0 otherwise.
    boxFit() {
      const [width, height] = this.box || [0, 0];
      if (!(width > 0 && height > 0)) return { fit: 1, x: 0, y: 0 };
      const fit = Math.min(width / this.width, height / this.height);
      return { fit, x: (width - this.width * fit) / 2, y: (height - this.height * fit) / 2 };
    }
    // The chart's box (the container, which has no padding or border) in client coordinates: its left and top added to a
    // point of pick or screenOf give the point on the page, at any size (under 160 pixels too, since those speak the box's
    // pixels). Settled, it is also the map's SVG's rect; while a drag slides, that SVG reaches beyond it.
    chartBox() { const box = this.container.getBoundingClientRect(); return { left: box.left, top: box.top, width: box.width, height: box.height }; }

    // What a pointer at (x, y) would act on in the chart, as the DOM finds it: the topmost element there that takes the
    // pointer, mapped to its object as the click handlers map it (pickOf). A point under something not the chart's (the
    // page's controls over it) acts on nothing in the chart: null. Passed over: the 1-pixel guides that take the pointer
    // but act on nothing (distance rings, sector rules, a system's links). An open pull request's star faded to nothing
    // (a merged one after its flare, a closed one after its fade) takes no pointer. A hit shape in a layer of its own
    // (PROXY_LAYERS) stands for its mark's object. The map's SVG or the box itself is the bare background: null. The point must lie inside
    // the browser's viewport, where elementsFromPoint finds anything (outside it, null). It settles nothing and forces no
    // render: it reads the DOM as the last frame left it.
    pick(x, y) {
      const box = this.container.getBoundingClientRect();
      for (const element of document.elementsFromPoint(box.left + x, box.top + y)) {
        if (!this.container.contains(element)) return null;
        const hit = this.pickOf(element);
        if (hit !== undefined) return hit;
      }
      return null;
    }
    // The object an element of the chart stands for, { id, kind, tier }: null for the background, undefined for an
    // element that acts on nothing. kind is the node's level (or name kind, 'live', 'link', 'core', 'card'); tier is
    // its group (name, card, live, link, core, or the mark's level), which the checks count by. A link's id is its id
    // in selectedLinkId, an open pull request's its key.
    pickOf(element) {
      if (element === this.container || element === this.svg.node()) return null;
      if (element.matches('.tau-distance-ring, .tau-sector-rule, .tau-system-link')) return undefined;
      const label = element.closest('g.tau-label'), end = element.closest('.tau-link-card [data-end]'), live = element.closest('.tau-live-hit, .tau-live'), node = element.closest('.tau-node, .tau-proxy');
      if (label) return label.__data__ ? { id: label.__data__.nodeId, kind: label.__data__.kind, tier: 'name' } : undefined;
      // The selected link's card (it stays in the DOM with any renderer): an end opens its object; the rest of it does nothing.
      if (end) return { id: end.getAttribute('data-node-id'), kind: 'card', tier: 'card' };
      if (element.closest('.tau-link-card')) return { id: null, kind: 'card', tier: 'card' };
      if (live) return live.__data__ ? { id: live.__data__.key, kind: 'live', tier: 'live' } : undefined;  // its hit: not displayed once faded (hideFadedHits)
      if (element.classList.contains('tau-link-hit')) return element.__data__ ? { id: element.__data__.id, kind: 'link', tier: 'link' } : undefined;
      if (element.classList.contains('tau-core-hit')) return { id: this.universe.core.id, kind: 'core', tier: 'core' };
      const d = node && node.__data__, tier = d && { constellation: 'roadmap', star: 'star', planet: 'planet', artefact: 'artefact', mathlib: 'disk' }[d.level];
      return tier ? { id: d.id, kind: d.level, tier } : undefined;
    }

    // The open pull requests' stars' clock: performance.now(), or graph.testClock (set only by checks) when
    // set, a time in ms that the stars' entry, state changes, looks, pick, export, captureState and restoreState read in
    // its place (and no timed frames are asked for). Nothing else reads it: d3's transitions and the camera keep the
    // real clock.
    now() { return this.testClock != null ? this.testClock : performance.now(); }

    // Whether an open pull request's star shows nothing now (starLook: its opacity, or its group's, at 0).
    liveFaded(star) { const look = this.starLook(star, this.now(), !!(this.reducedMotion && this.reducedMotion.matches), {}); return look.opacity <= 0 || look.group <= 0; }
    liveStar(key) { for (const star of this.layers.live.node().children) if (star.__data__ && star.__data__.key === key) return star; return null; }

    // Where an object's mark is drawn now, { x, y, r }: its centre in the box's pixels and its radius there (a roadmap's
    // disc once resolved, else its beacon; a layer's or planet's disc; a paper's diamond, 6 pixels to its points; a disk
    // item's core dot; the sun's disc; an open pull request's halo), from the scene and the camera; null when it is not
    // drawn (outside the scene's cull, or not shown at this scale; a star outside the box by drawStars' reach, or faded to
    // nothing). A disk item is placed at the disk's present scale, read from its group as the transition writes it.
    screenOf(id) {
      const u = this.universe;
      if (!u || id == null) return null;
      const t = this.transform, k = t.k, fit = this.boxFit(), at = (x, y, r) => ({ x: fit.x + (x * k + t.x) * fit.fit, y: fit.y + (y * k + t.y) * fit.fit, r: r * fit.fit });
      if (u.core && id === u.core.id) {
        const c = u.core, rect = this.cullRect(), reach = c.r * 2.1;  // the corona
        return c.x + reach > rect.x && c.x - reach < rect.x + rect.w && c.y + reach > rect.y && c.y - reach < rect.y + rect.h ? at(c.x, c.y, c.r * k) : null;
      }
      const node = u.byId.get(id), visible = this.visible || {}, drawn = list => (list || []).includes(node);
      if (!node) {
        const star = this.liveStar(id);
        if (!star || this.liveFaded(star)) return null;
        const d = star.__data__, grow = this.liveGrow(k), place = at(d.x, d.y, LIVE_HALO * grow), [width, height] = this.box || [0, 0], reach = LIVE_HALO * grow * 2.3 * fit.fit + 2;
        return place.x + reach < 0 || place.y + reach < 0 || place.x - reach > width || place.y - reach > height ? null : place;
      }
      if (node.level === 'constellation') return drawn(visible.constellations) ? at(node.x, node.y, node.resolved ? node.r * 1.12 * k : roadmapBeaconR(node, k) * k) : null;
      if (node.level === 'star') return drawn(visible.stars) ? at(node.x, node.y, node.r * k) : null;
      if (node.level === 'planet') return drawn(visible.planets) ? at(node.x, node.y, node.r * k) : null;
      if (node.level === 'artefact') return drawn(visible.artefacts) ? at(node.x, node.y, 6) : null;
      if (node.level === 'mathlib') {
        if (!drawn(visible.disk) || !this.diskGroup || (this.diskState === 'closed' && !this.diskAnimating)) return null;
        const written = /scale\(([-\d.e]+)/.exec(this.diskGroup.attr('transform') || ''), scale = written ? +written[1] : this.diskState === 'open' ? 1 : DISK_PEEK;
        // The dot is a non-scaling stroke: its width is in the box's pixels at any fit, only its place is fitted.
        // Its place is as written in its paths, to two decimals (renderDiskItems): far in, that is some pixels off node's.
        return { ...at(+node.x.toFixed(2) * scale, +node.y.toFixed(2) * scale, 0), r: diskCoreWidth(node, this.diskGrow(k), this.activeId()) / 2 };
      }
      return null;
    }

    // The objects Tab walks through, in its order (the DOM's: every stop has tabindex 0), with what each is called to
    // assistive technology. It first settles a pan exactly as a Tab keydown does (tabKey: a drag's wide scene is drawn for
    // the view), a deliberate side effect, so that the answer is the order a Tab would walk.
    tabStops() {
      this.tabKey({ key: 'Tab' });
      const stops = [];
      this.container.querySelectorAll('[tabindex]').forEach(element => {
        if (element.tabIndex < 0 || (element.checkVisibility && !element.checkVisibility({ checkVisibilityCSS: true, visibilityProperty: true }))) return;
        const hit = this.pickOf(element);
        if (hit) stops.push({ id: hit.id, kind: hit.kind, label: element.getAttribute('aria-label') });
      });
      return stops;
    }

    // The text the browser shows over an object as its tooltip (its mark's own <title>), or null: only the marks that take
    // the pointer and have one (roadmaps, layers, planets, papers, the sun's hit, open pull requests not faded to nothing),
    // and only while drawn.
    tooltipOf(id) {
      const u = this.universe;
      if (!u || id == null) return null;
      let mark = null;
      if (u.core && id === u.core.id) mark = this.layers.core.select('.tau-core-hit').node();
      else if (!u.byId.has(id)) { mark = this.liveStar(id); if (mark && this.liveFaded(mark)) mark = null; }
      else mark = Array.from(this.viewport.node().querySelectorAll('.tau-node')).find(element => element.__data__ && element.__data__.id === id) || null;
      const title = mark && Array.from(mark.children).find(child => child.tagName.toLowerCase() === 'title');
      return title ? title.textContent : null;
    }

    // The map's state, plain JSON: the camera, what is selected and hovered, the references, the disk, the landed counts
    // and the open pull requests as last given, and for each star its state (liveState), how long it has been in it
    // (age) and how long it has been shown (born, its twinkle's clock), in milliseconds.
    captureState() {
      const now = this.now(), stars = {};
      for (const star of this.layers.live.node().children) { const d = star.__data__; if (d) stars[d.key] = { state: star.__state, age: now - star.__since, born: now - star.__born }; }
      return JSON.parse(JSON.stringify({ camera: this.captureCamera(), selectedId: this.selectedId, selectedLinkId: this.selectedLinkId, hoveredId: this.hoveredId, hoveredLinkId: this.hoveredLinkId,
        linkPin: this.linkPin, focusHover: !!this.focusHover, liveRingKey: this.liveRingKey, showReferences: !!this.showReferences, diskState: this.diskState || null, landed: Object.fromEntries(this.landedCounts), live: this.liveItems, stars }));
    }
    // Applies a captured state at once, with no animation, and draws it. A star in the same state goes on from its age:
    // its twinkle from its clock, and its appearance, flare or fade, which CSS runs (and the canvas reads back, starLook),
    // from the time it entered that state.
    restoreState(state) {
      if (!state || !this.universe) return this;
      this.setLanded(state.landed || {});
      this.showReferences = !!state.showReferences;
      if (state.diskState) this.setDisk(state.diskState, false);
      this.selectedId = this.universe.byId.has(state.selectedId) ? state.selectedId : null;
      // A link's id is its edge's place in its list (renderLinks); an id this universe does not have is dropped.
      const lists = { star: u => u.starEdges, roadmap: u => u.constellationEdges, related: u => u.relatedEdges, paper: u => u.artefactEdges };
      const linkOf = id => { const link = /^(\w+):(\d+)$/.exec(id || ''), edges = link && lists[link[1]] && lists[link[1]](this.universe); return edges && +link[2] < edges.length ? id : null; };
      this.hoveredId = this.universe.byId.has(state.hoveredId) ? state.hoveredId : null; this.hoveredLinkId = linkOf(state.hoveredLinkId);
      this.selectedLinkId = linkOf(state.selectedLinkId);
      // Whose links are drawn (linkOwnerId): the object a selected link's list was pinned to, a keyboard stop's hover.
      this.linkPin = this.selectedLinkId && this.universe.byId.has(state.linkPin) ? state.linkPin : null;
      this.focusHover = !!state.focusHover && this.hoveredId != null;
      this.setLive(state.live || []);
      // The star under the mouse, and the roadmap it rings.
      const under = state.liveRingKey == null ? null : [...this.layers.live.node().children].map(star => star.__data__).find(d => d && d.key === state.liveRingKey);
      this.liveRingKey = under ? under.key : null; this.liveRingId = under ? under.ringId : null;
      // The CSS animations run on the document's timeline, whose time is the frame's (it lags performance.now() while a
      // script runs): their start is set on that clock.
      const now = this.now(), clock = document.timeline && Number.isFinite(document.timeline.currentTime) ? document.timeline.currentTime : performance.now(), saved = state.stars || {};
      for (const star of this.layers.live.node().children) {
        const d = star.__data__, was = d && saved[d.key];
        if (!was || was.state !== star.__state || !Number.isFinite(was.age)) continue;
        star.__since = now - was.age; star.__born = now - (Number.isFinite(was.born) ? was.born : was.age);
        if (star.getAnimations) star.getAnimations({ subtree: true }).forEach(a => { if (a.animationName !== 'tau-live-twinkle') a.startTime = clock - was.age; });
      }
      this.alignTwinkles(); this.hideFadedHits();
      this.restoreCamera(state.camera);
      this.settlePan(false); this.renderDue = false; this.render(); if (this.labelsDue) this.render();
      this.paintStars();
      return this;
    }

    // For tests and benchmarks, not for use per frame: it settles a pan and reads computed styles.
    debugState() {
      this.settlePan(true);
      const universe = this.universe || { galaxies: [], constellations: [], stars: [], planets: [], routes: [] }, visible = this.visible || { galaxies: [], constellations: [], stars: [], planets: [], labels: [] };
      const fit = this.boxFit();
      return {
        layout: 'universe', width: this.width, height: this.height, transform: { x: this.transform.x, y: this.transform.y, k: this.transform.k },
        selectedId: this.selectedId, hoveredId: this.hoveredId, focus: this.focus(), lastFocus: this.lastFocus, busy: this.busy, clicksSuppressed: Date.now() < this.suppressClicksUntil,
        counts: { galaxies: universe.galaxies.length, constellations: universe.constellations.length, stars: universe.stars.length, planets: universe.planets.length, routes: universe.routes.length, strongRoutes: universe.routes.filter(r => r.strong).length },
        visible: { galaxies: visible.galaxies.length, constellations: visible.constellations.length, resolved: visible.constellations.filter(c => c.resolved).length, stars: visible.stars.length, planets: visible.planets.length, artefacts: (visible.artefacts || []).length, labels: visible.labels.filter(l => l.shown).length },
        artefacts: (universe.artefacts || []).map(a => ({ id: a.id, constellationId: a.constellationId, x: a.x, y: a.y, progress: progressValue(a.progress), unlocked: !!a.unlocked })),
        rendered: this.container.querySelectorAll('.tau-layer-constellation g, .tau-layer-star g, .tau-layer-planet g, .tau-layer-label g').length,
        fields: (universe.fields || []).map(f => ({ id: f.id, label: f.label, galaxyIds: f.galaxyIds, labelVisible: !!f.labelVisible })),
        galaxies: universe.galaxies.map(g => ({ id: g.id, label: g.label, fieldId: g.fieldId || null, x: g.x, y: g.y, rx: g.rx, ry: g.ry, count: g.count, headingVisible: !!g.headingVisible })),
        constellations: universe.constellations.map(c => ({ id: c.id, galaxyId: c.galaxyId, x: c.x, y: c.y, r: c.r, stars: c.starIds.length, resolved: !!c.resolved, nameVisible: !!c.nameVisible, progress: progressValue(c.progress), hasProgress: hasProgress(c), accent: accentOf(c), unmapped: !!c.unmapped })),
        stars: universe.stars.map(s => ({ id: s.id, constellationId: s.constellationId, x: s.x, y: s.y, r: s.r, room: s.room, planets: s.planetIds.length, rank: s.rank, dependencyOrderValid: s.dependencyOrderValid, progress: progressValue(s.progress), accent: accentOf(s) })),
        routes: universe.routes.map(({ source, target, dependencies, witnesses, strong }) => ({ source, target, dependencies, witnesses, strong: !!strong })),
        // Each name shown, its box as placed (renderLabels), in the box's pixels (boxFit); and the disk's state.
        labelBoxes: visible.labels.filter(l => l.shown && l.box).map(l => ({ id: l.id, nodeId: l.nodeId, kind: l.kind, lines: l.lines,
          x: fit.x + l.box.x * fit.fit, y: fit.y + l.box.y * fit.fit, w: l.box.w * fit.fit, h: l.box.h * fit.fit, fallback: !!l.fallback })),
        diskState: this.diskState || null,
        // Read-only queries for the checks and a second renderer: the links drawn, the card, the
        // open pull requests' stars drawn now. They read the DOM and the data and draw nothing.
        links: this.linksState(), card: this.cardState(fit), live: this.liveState(fit)
      };
    }
    // The links drawn, in drawn order: { id, source, target, level, reference, arrow, selected, hovered, width (px),
    // opacity, colour ('#rrggbb', the stroke as computed), dash (the dasharray, or null) }.
    linksState() {
      const hex = value => { const m = /rgba?\(([\d.]+),\s*([\d.]+),\s*([\d.]+)/.exec(value || ''); return m ? '#' + [m[1], m[2], m[3]].map(v => Math.round(+v).toString(16).padStart(2, '0')).join('') : value || null; };
      return Array.from(this.layers.link.node().querySelectorAll('path.tau-link')).filter(el => el.__data__).map(el => {
        const d = el.__data__, dash = el.getAttribute('stroke-dasharray');
        return { id: d.id, source: d.source, target: d.target, level: d.level, reference: !!d.reference, arrow: !!d.arrow, selected: d.id === this.selectedLinkId, hovered: d.id === this.hoveredLinkId,
          width: +el.getAttribute('stroke-width'), opacity: +el.getAttribute('opacity'), colour: hex(window.getComputedStyle(el).stroke), dash: dash ? dash.trim().split(/[\s,]+/).map(Number) : null };
      });
    }
    // The selected link's card, in the box's px (boxFit): its place and size, caption, and ends ({ id, prefix, label,
    // box: the end's hit rect }); null when there is none.
    cardState(fit) {
      const card = this.overlay.node().querySelector('g.tau-link-card'), d = card && card.__data__;
      if (!card || !d) return null;
      const place = /translate\(([-\d.e]+)[ ,]+([-\d.e]+)\)/.exec(card.getAttribute('transform') || ''), x = place ? +place[1] : 0, y = place ? +place[2] : 0, box = card.querySelector('.tau-link-card-box');
      const at = (px, py, w, h) => ({ x: fit.x + px * fit.fit, y: fit.y + py * fit.fit, w: w * fit.fit, h: h * fit.fit });
      const ends = Array.from(card.querySelectorAll('[data-end]')).map(end => {
        const rect = end.querySelector('rect'), text = end.querySelector('text').textContent, prefix = /^(→ |↔ )/.exec(text);
        return { id: end.getAttribute('data-node-id'), prefix: prefix ? prefix[1] : '', label: prefix ? text.slice(prefix[1].length) : text,
          box: at(x + +rect.getAttribute('x'), y + +rect.getAttribute('y'), +rect.getAttribute('width'), +rect.getAttribute('height')) };
      });
      return { linkId: d.id, ...at(x, y, +box.getAttribute('width'), +box.getAttribute('height')), caption: card.querySelector('.tau-link-card-caption').textContent, ends };
    }
    // The open pull requests' stars drawn now (drawStars' reach and look, at now()): { key, state, x, y, r (the halo's
    // nominal radius), opacity, scale, group } in the box's px.
    liveState(fit) {
      const out = [], [width, height] = this.box || [0, 0], t = this.transform, k = t.k, grow = this.liveGrow(k), now = this.now(), still = !!(this.reducedMotion && this.reducedMotion.matches), look = {};
      if (!(width > 0 && height > 0) || (this.plainStars && this.plainStars.matches)) return out;
      const reach = LIVE_HALO * grow * 2.3 * fit.fit + 2;
      for (const star of this.layers.live.node().children) {
        const d = star.__data__;
        if (!d) continue;
        const x = fit.x + (d.x * k + t.x) * fit.fit, y = fit.y + (d.y * k + t.y) * fit.fit;
        if (x + reach < 0 || y + reach < 0 || x - reach > width || y - reach > height) continue;
        this.starLook(star, now, still, look);
        if (look.group <= 0 || look.opacity <= 0) continue;
        out.push({ key: d.key, state: star.__state, x, y, r: LIVE_HALO * grow * fit.fit, opacity: look.opacity, scale: look.scale, group: look.group });
      }
      return out;
    }
    // Points along a link's hit curve (its .tau-link-hit, trimmed at both ends) at these fractions of its length, in the
    // box's px: [[x, y], ...], or null with no such link.
    linkPoints(id, fractions) {
      const hit = Array.from(this.layers.link.node().querySelectorAll('path.tau-link-hit')).find(el => el.__data__ && el.__data__.id === id);
      if (!hit) return null;
      const box = this.container.getBoundingClientRect(), m = hit.getScreenCTM(), L = hit.getTotalLength();
      return fractions.map(f => { const p = hit.getPointAtLength(L * f), q = new DOMPoint(p.x, p.y).matrixTransform(m); return [q.x - box.left, q.y - box.top]; });
    }

    destroy() {
      this.destroyed = true; clearTimeout(this.focusTimer); this.endWide(); this.slide = null; this.slid = false; this.highlightDeferred = false;
      if (this.observer) this.observer.disconnect(); else window.removeEventListener('resize', this.resize);
      if (this.overlayWatch) this.overlayWatch.disconnect();
      window.removeEventListener('blur', this.letGo);
      clearTimeout(this.starTimer); if (this.starFrame) cancelAnimationFrame(this.starFrame); this.starTimer = this.starFrame = 0; if (this.unlisten) this.unlisten();
      this.releaseStars(); this.liveContext = this.scratchContext = this.starScratch = null; Object.entries(this.boxListeners).forEach(([type, listener]) => this.container.removeEventListener(type, listener, true));
      ['pointerup', 'pointercancel'].forEach(type => window.removeEventListener(type, this.pressEnded, true));
      // The zoom behaviour's state is on the chart's box, which outlives the graph: a gesture under way (d3 keeps it in
      // __zooming, a mouse's with listeners on the window and text selection turned off, a wheel's with a timer) is
      // dropped without its end, and the camera (__zoom) goes too, so that a graph made later on the same box starts
      // afresh.
      const gesture = this.container.__zooming;
      if (gesture) {
        clearTimeout(gesture.wheel);
        const view = d3.select(window);
        if (view.on('mouseup.zoom')) { view.on('mousemove.zoom mouseup.zoom', null); d3.dragEnable(window); }
      }
      this.zoomHost.interrupt().on('.zoom', null); delete this.container.__zooming; delete this.container.__zoom;
      delete this.container.createSVGPoint; delete this.container.getScreenCTM;
      this.hostStyles.forEach(([name, value, priority]) => value ? this.container.style.setProperty(name, value, priority) : this.container.style.removeProperty(name));
      this.svg.remove(); this.liveCanvas.remove(); this.above.remove();
      if (this.containerPosition !== undefined) this.container.style.position = this.containerPosition;
      if (this.containerOverflow[0]) this.container.style.setProperty('overflow', this.containerOverflow[0], this.containerOverflow[1]); else this.container.style.removeProperty('overflow');
    }

    static progressColor(value) { return progressColor(value); }
  }
  window.TauGraph = TauGraph;
})();
