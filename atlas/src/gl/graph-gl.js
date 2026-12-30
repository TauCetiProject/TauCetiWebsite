/* TauGraphGL: the map drawn with WebGL2, behind the same surface as TauGraph, chosen with #renderer=gl in the address
   (app.js). It has: the context, its size and its loss, frames on demand, the camera and its gestures, the background
   (the field and the sector map's guides and areas), and export, print and the fallback through the SVG renderer. The rest of the surface exists and keeps its state.

   The renderer never writes onto the universe's objects: its own records (progress, the stars' clocks) are kept
   here, so that an SVG graph built beside it, or after it, shares the universe safely. */
(function () {
  'use strict';
  const { DISK_PEEK, DISK_TIMES } = window.TauGLCamera;
  const BACKGROUND = [11 / 255, 16 / 255, 22 / 255];
  const LABEL = 'Interactive mathematics universe. Tab to an object and press Enter to open it.';
  const SVG_NS = 'http://www.w3.org/2000/svg';
  // A context lost for longer than this is given up for the SVG renderer.
  const LOSS_GRACE_MS = 2000;
  const hasProgress = node => TauGLScene.progressValue(node.progress) !== null;
  const accentOf = node => TauGLScene.progressColor(node.progress) || '#6f7f8c';
  // What graph.js writes onto the universe's objects (keepUniverse), and the universes a hidden SVG graph is drawing on.
  // The state an open pull request's star shows (graph.js, liveState).
  const liveState = d => d.state === 'merged' ? 'merged' : d.state === 'closed' ? 'closed' : d.fresh ? 'new' : 'open';
  const SCENE_KEYS = ['labelVisible', 'headingVisible', 'resolved', 'nameVisible', 'systemVisible', 'kindVisible', 'cardVisible', 'moonsVisible', 'moonNamesVisible', 'progress', 'progressLabel', 'unlocked'];
  const MOON_KEYS = ['x', 'y', 'r', 'planetId', 'id'], PROGRESS_KEYS = ['progress', 'progressLabel', 'unlocked'];
  const KEPT = new WeakMap();
  // The marks' looks as drawn: the beacons' radius, the strokes' width, the routes' and roadmap discs' opacity, the
  // figure lines' opacity, the layers' stars' size and the papers' size, each times 1. The checks set graph.testLooks to
  // other factors (any left out are 1) to prove that a small change of look is caught (validate_gl_browser.py, marks).
  const LOOKS = new Float32Array([1, 1, 1, 1, 1, 1]);

  class TauGraphGL {
    constructor(container, options) {
      if (!window.d3) throw new Error('The local graph library did not load. Keep the vendor folder beside the explorer.');
      if (typeof container === 'string') container = document.querySelector(container);
      if (!container) throw new Error('Graph container is missing.');
      // The context first: without one nothing is attached to the page, and the page builds the SVG renderer instead.
      const canvas = document.createElement('canvas'), gl = TauGL.createContext(canvas);
      if (!gl) throw new Error('TauGraphGL: no WebGL2 context');
      this.canvas = canvas; this.gl = gl;
      this.container = container; this.options = options || {};
      this.universe = null; this.selectedId = null; this.hoveredId = null; this.transform = d3.zoomIdentity; this.destroyed = false;
      this.isCoarse = !!(window.matchMedia && window.matchMedia('(pointer: coarse)').matches);
      this.showReferences = false; this.lastFocus = null; this.busy = false;
      this.selectedLinkId = null; this.hoveredLinkId = null; this.diskAnimating = false;
      this.liveItems = []; this.liveClocks = new Map(); this.landedCounts = new Map(); this.landedOwners = new Map(); this.progressValues = new Map();
      this.frames = 0; this.draws = 0; this.lastFrameMs = 0; this.lost = false; this.failed = null;
      this.loop = new TauGL.FrameLoop(part => this.render(part));
      // Whatever fails from here on, the box is left as it was and the context let go, for the SVG renderer.
      try { this.build(container, canvas); } catch (error) { this.destroy(); throw error; }
    }
    build(container, canvas) {
      // Compiled before anything is attached, for the same reason.
      this.buildPrograms();

      if (window.getComputedStyle(container).position === 'static') { this.containerPosition = container.style.position; container.style.position = 'relative'; }
      // The canvas, on whole device pixels, may reach past the box by a few device pixels (sizeCanvas): the box clips it.
      // overflow: clip, which no scrolling can move (focus, a selection's drag, scrollIntoView); where a browser lacks it,
      // hidden, whose scroll offsets each frame puts back to 0 (render).
      if (window.getComputedStyle(container).overflow === 'visible') {
        const clip = !!(window.CSS && CSS.supports && CSS.supports('overflow', 'clip'));
        this.containerOverflow = container.style.overflow; container.style.overflow = clip ? 'clip' : 'hidden'; this.unscroll = !clip;
      }
      // The canvas is the map: its role and name are the SVG map's. It covers the box, on whole device pixels (sizeCanvas);
      // under 160 pixels either way the map is drawn scaled down into it (frameCamera), as the SVG's viewBox does.
      canvas.className = 'tau-graph-gl';
      canvas.setAttribute('role', 'group'); canvas.setAttribute('aria-label', LABEL);
      Object.assign(canvas.style, { display: 'block', position: 'relative', left: '0px', top: '0px', width: '100%', height: '100%', touchAction: 'none' });
      container.appendChild(canvas);
      // d3 reads a pointer on a box under 160 pixels in the map's units through an SVG's conversion (graph.js, resize):
      // an empty, unseen SVG of the map's size lends it.
      this.scale = document.createElementNS(SVG_NS, 'svg');
      this.scale.setAttribute('aria-hidden', 'true');
      Object.assign(this.scale.style, { position: 'absolute', left: 0, top: 0, width: '100%', height: '100%', visibility: 'hidden', pointerEvents: 'none' });
      container.appendChild(this.scale);
      this.stopsStats = { count: 0, refreshes: 0, ms: null }; this.listsVersion = 0;

      TauGLCamera.bindZoom(this);
      this.listen();
      this.width = 800; this.height = 600;
      this.alignCanvas = this.options.alignCanvas !== false;
      this.resize = () => this.fitBox();
      this.resize();
      if (window.ResizeObserver) {
        this.observer = new ResizeObserver(this.resize); this.observer.observe(container);
        // The canvas's size in device pixels as the browser lays it out, where it can tell it (sizeCanvas). A browser
        // without this box type refuses it, and the size worked out from the box's position stands alone.
        this.onDevicePixels = entries => this.devicePixels(entries[entries.length - 1]);
        try { this.pixelObserver = new ResizeObserver(this.onDevicePixels); this.pixelObserver.observe(canvas, { box: 'device-pixel-content-box' }); }
        catch (error) { if (this.pixelObserver) this.pixelObserver.disconnect(); this.pixelObserver = null; }
      }
      // A box that moves without changing its size (the page's layout above it) takes the canvas off whole device pixels,
      // and no observer tells: the window's resize places it again, as every frame does (render).
      window.addEventListener('resize', this.resize);
    }

    // ----- the context and its resources ----------------------------------------
    buildPrograms() {
      const gl = this.gl;
      // The texture the speck passes draw into (context.js), made with the context's other resources; the map texture
      // and its copy, drawn again at the next frame.
      if (this.mapTex) this.mapTex.release();
      this.mapTex = TauGL.mapTarget(gl); this.mapCopy = TauGL.mapCopy(gl); this.mapValid = false;
      this.programs = { field: TauGLField.create(gl), polar: TauGLPolar.create(gl) };
      this.table = null; this.tableKey = null; this.state = null;
      if (this.scene) this.upload();
    }
    upload() {
      Object.values(this.programs).forEach(p => p.upload(this.scene));
      this.tableKey = null;
    }
    // The galaxies' table (scene.js, galaxyTable) for what is highlighted now and the progress known now.
    galaxyTable() {
      const active = this.activeId(), key = active + '|' + this.progressVersion;
      if (this.table && this.tableKey === key) return this.table;
      const gl = this.gl, activeNode = (this.universe && this.universe.byId.get(active)) || null, { data, width } = this.scene.galaxyTable(active, activeNode);
      if (this.table) gl.deleteTexture(this.table);
      this.table = TauGL.tableTexture(gl, width, 2, data); this.tableKey = key;
      return this.table;
    }

    // Window and canvas listeners: the context's loss and return, forced colours, the pixel ratio, the pointer.
    listen() {
      const canvas = this.canvas, listen = (query, handler, on) => query && (query.addEventListener ? query[on ? 'addEventListener' : 'removeEventListener']('change', handler) : query[on ? 'addListener' : 'removeListener'](handler));
      this.onLost = event => {
        if (this.destroyed) return;
        event.preventDefault();  // asks the browser to give the context back when it can
        this.lost = true; this.loop.stop(); this.held = null;
        // An eased wheel stops where it is drawn: d3-zoom's camera is put back to it.
        if (this.wheelEase) this.settleWheel();
        clearTimeout(this.lostTimer);
        this.lostTimer = setTimeout(() => { if (this.lost && !this.destroyed) this.fail('context lost'); }, LOSS_GRACE_MS);
      };
      this.onRestored = () => {
        if (this.destroyed) return;
        clearTimeout(this.lostTimer); this.lost = false;
        // Every resource of the old context is gone: programs and buffers are made again from the packed scene (if that fails, the SVG renderer).
        try { this.buildPrograms(); } catch (error) { this.fail('context lost'); return; } this.loop.start(); this.render();
      };
      canvas.addEventListener('webglcontextlost', this.onLost);
      canvas.addEventListener('webglcontextrestored', this.onRestored);
      // Forced colours remap the SVG's colours, not a canvas's: the SVG renderer then.
      this.forcedColours = window.matchMedia ? window.matchMedia('(forced-colors: active)') : null;
      this.forcedChanged = () => { if (this.forcedColours.matches) this.fail('forced colours'); };
      listen(this.forcedColours, this.forcedChanged, true);
      // A range round the present ratio (graph.js): on a change the canvas is sized again for it.
      const watchRatio = () => {
        if (this.destroyed || !window.matchMedia) return;
        const ratio = window.devicePixelRatio || 1, low = ratio - .005, high = ratio + .005;
        const query = window.matchMedia(`(min-resolution: ${low}dppx) and (max-resolution: ${high}dppx), (-webkit-min-device-pixel-ratio: ${low}) and (-webkit-max-device-pixel-ratio: ${high})`);
        const changed = () => { listen(query, changed, false); if (this.sizeCanvas()) this.render(); watchRatio(); };
        listen(query, changed, true); this.unwatchRatio = () => listen(query, changed, false);
      };
      watchRatio();
      this.gestureTouches = 0; this.suppressClicksUntil = 0; this.pointer = null; this.pointerAtTravel = null;
      this.onBeforePrint = () => this.printStart(); this.onAfterPrint = () => this.printEnd();
      window.addEventListener('beforeprint', this.onBeforePrint); window.addEventListener('afterprint', this.onAfterPrint);
      // A scroll of the page or of any box round the chart, or of the visual viewport (a pinch-zoomed page), can move the
      // box off whole device pixels without a resize: a frame then places the canvas again (render). Only a scroll that
      // moved the box does (any other, of a list or a panel elsewhere on the page, leaves the map idle).
      // The frame's place of the box (frameRect) is what the pointer's events are placed through: a scroll that moved the
      // box draws a frame, which places it again and tests the resting mouse's hover there (hoverFrame), as Chrome does.
      this.onScroll = () => {
        if (this.renderScheduled || !(this.placedAt || this.frameRect)) return;
        const rect = this.container.getBoundingClientRect(), placed = this.placedAt, was = this.frameRect;
        if ((placed && (rect.left !== placed[0] || rect.top !== placed[1] || (window.devicePixelRatio || 1) !== placed[2])) || (was && (rect.left !== was.left || rect.top !== was.top))) this.scheduleRender();
      };
      const viewport = window.visualViewport;
      window.addEventListener('scroll', this.onScroll, { passive: true, capture: true });
      if (viewport) { viewport.addEventListener('scroll', this.onScroll, { passive: true }); viewport.addEventListener('resize', this.onScroll, { passive: true }); }
      this.unlisten = () => {
        window.removeEventListener('scroll', this.onScroll, { capture: true });
        if (viewport) { viewport.removeEventListener('scroll', this.onScroll); viewport.removeEventListener('resize', this.onScroll); }
        canvas.removeEventListener('webglcontextlost', this.onLost); canvas.removeEventListener('webglcontextrestored', this.onRestored);
        window.removeEventListener('beforeprint', this.onBeforePrint); window.removeEventListener('afterprint', this.onAfterPrint);
        listen(this.forcedColours, this.forcedChanged, false); if (this.unwatchRatio) this.unwatchRatio();
      };
    }

    // The renderer cannot go on (a context lost for good, forced colours): the page is told, once for each reason (a lost
    // context after forced colours, whose swap may be waiting for a gesture's end), and builds the SVG renderer in its
    // place (app.js). Until then this one stays as it is.
    fail(reason) {
      if (this.destroyed || this.failed === reason || (this.failed && reason !== 'context lost')) return;
      this.failed = reason;
      if (this.options.onFail) this.options.onFail(reason);
    }

    // A camera gesture under way (d3-zoom keeps it on the box until its end event): a drag, a wheel's run, a pinch, a travel.
    gesturing() { return !!this.container.__zooming; }
    // The camera moving by the reader's hand: a gesture, or an eased wheel still easing after d3-zoom's gesture ended
    // (camera.js, stepWheel). The page's swap to SVG (app.js, fallBack) waits on gesturing() alone, as it waits for
    // d3-zoom's end event.
    moving() { return !!this.container.__zooming || !!this.wheelEase; }

    // ----- size ------------------------------------------------------------------
    // The chart's size, as the SVG renderer takes it (graph.js, resize): at least 160 by 160 (a smaller box shows the map
    // scaled down into it), the zoom's extent, the canvas's drawing buffer; then the first fit, or the aspect change.
    fitBox() {
      if (this.destroyed) return;
      this.relaid = null;
      const box = this.container.getBoundingClientRect(), previousWidth = this.width, previousHeight = this.height;
      this.width = Math.max(160, box.width || 800); this.height = Math.max(160, box.height || 600); this.box = [box.width, box.height];
      const container = this.container, scale = this.scale, fits = box.width >= 160 && box.height >= 160;
      scale.setAttribute('viewBox', `0 0 ${this.width} ${this.height}`);
      if (this.card) this.card.view(this.width, this.height);
      if (fits) { delete container.createSVGPoint; delete container.getScreenCTM; }
      else { container.createSVGPoint = () => scale.createSVGPoint(); container.getScreenCTM = () => scale.getScreenCTM(); }
      this.zoom.extent([[0, 0], [this.width, this.height]]);
      if (this.overlays) this.overlaysChanged();
      const sized = this.sizeCanvas(box);
      if (this.awaitingFit && box.width > 0 && box.height > 0) { this.awaitingFit = false; this.fitAll(false); this.render(); return; }
      const aspectBefore = previousWidth / previousHeight, aspectAfter = this.width / this.height;
      if (this.universe && Math.abs(aspectAfter / aspectBefore - 1) > .25 && this.options.onAspectChange) this.options.onAspectChange({ width: previousWidth, height: previousHeight });
      // A canvas given a new size is blank until drawn: drawn now, before the browser paints (this runs after layout).
      if (sized) this.render(); else this.scheduleRender();
    }
    // The box's size in CSS pixels: the chart's, except under 160 pixels, where the map (this.width by this.height) is
    // shown scaled into the smaller box. With no box (hidden), the chart's.
    viewSize() { const [width, height] = this.box || [0, 0]; return width > 0 && height > 0 ? [width, height] : [this.width, this.height]; }
    // The canvas's place in the box and its drawing buffer, for the box's size and position and the device pixel ratio;
    // true if the buffer changed (and so was cleared). It stays within the largest texture too, which the speck passes'
    // texture must hold it in (context.js, scratch).
    // The canvas lies on whole device pixels, one buffer pixel to each: otherwise, at a fractional ratio (1.25: a box at
    // 137 CSS px starts at 171.25 device px), the browser resamples the whole canvas and every mark blurs. Layout keeps
    // lengths in 64ths of a pixel, of a CSS pixel where the ratio is emulated (DevTools) and of a device pixel where the
    // browser zooms for it: so the canvas's edges are put on device pixels that are also 64ths of a CSS pixel (at 1.25
    // every fifth device pixel, at 1.5 every third, at 1 and 2 every one), out from the box's edges to the nearest such
    // pixel, and the box clips what lies outside it. frameCamera moves the camera with the canvas: every map point stays
    // where it lies in the box. The browser's own count of the canvas's device pixels (devicePixels), where it gives a
    // plausible one, is taken for the buffer when it differs. Where the buffer must be smaller than the ratio asks (the
    // size limit) or with no box, the canvas fills the box as an image.
    // rect: the box's getBoundingClientRect() (fitBox), read again if not given.
    sizeCanvas(rect) {
      const gl = this.gl, ratio = window.devicePixelRatio || 1, [w, h] = this.viewSize(), style = this.canvas.style;
      const limit = Math.min(gl.getParameter(gl.MAX_RENDERBUFFER_SIZE) || 4096, gl.getParameter(gl.MAX_TEXTURE_SIZE) || 4096);
      const fits = this.box && this.box[0] > 0 && this.box[1] > 0;
      // The step between device pixels that are 64ths of a CSS pixel (none within 16 for a ratio such as 1.1111...: then
      // every device pixel, right where the browser zooms for the ratio).
      let step = 1;
      while (step <= 16 && Math.abs(step / ratio * 64 - Math.round(step / ratio * 64)) > 1e-6) step++;
      if (step > 16) step = 1;
      let width, height, place;
      if (this.alignCanvas && fits && Math.max(w, h) * ratio + 2 * step <= limit) {
        rect = rect || this.container.getBoundingClientRect();
        // The box's content corner (CSS pixels, as layout placed it), and the stepped device pixels round the box.
        const left = rect.left + this.container.clientLeft, top = rect.top + this.container.clientTop;
        const down = v => Math.floor(v / step + 1e-6) * step, up = v => Math.ceil(v / step - 1e-6) * step;
        const x0 = down(left * ratio), y0 = down(top * ratio), x1 = up((left + w) * ratio), y1 = up((top + h) * ratio);
        width = Math.max(1, x1 - x0); height = Math.max(1, y1 - y0);
        const x = x0 / ratio - left, y = y0 / ratio - top;
        // CSS lengths a 256th of a device pixel further from 0, so that layout, which may cut a length's last fraction of
        // a 64th off, lands on the mark and not a 64th short of it (the offsets are never above 0).
        const css = (v, sign) => v + sign / (256 * ratio) + 'px';
        place = { left: css(x, -1), top: css(y, -1), width: css(width / ratio, 1), height: css(height / ratio, 1) };
        this.canvasBox = { x, y, width: width / ratio, height: height / ratio, laid: [width / ratio, height / ratio] }; this.placedAt = [rect.left, rect.top, ratio];
      } else {
        const scale = Math.min(ratio, limit / w, limit / h);
        width = Math.max(1, Math.round(w * scale)); height = Math.max(1, Math.round(h * scale));
        place = { left: '0px', top: '0px', width: '100%', height: '100%' };
        this.canvasBox = { x: 0, y: 0, width: w, height: h, laid: [w, h] }; this.placedAt = null;
      }
      const key = [place.left, place.top, place.width, place.height].join(' ');
      if (key !== this.placed) { Object.assign(style, place); this.placed = key; }
      // The browser counted another size for this very placement, by a pixel at most (an emulated ratio counts CSS
      // pixels: not taken): its count is the size the canvas is shown at, one buffer pixel to each device pixel from the
      // canvas's corner, so the frame's screen is that many device pixels wide (frameCamera: px is then the ratio).
      else if (place.width !== '100%' && this.counted && this.counted.key === key) {
        const [cw, ch] = this.counted.size;
        if (Math.abs(cw - width) <= 1 && Math.abs(ch - height) <= 1) { width = cw; height = ch; this.canvasBox.width = cw / ratio; this.canvasBox.height = ch / ratio; }
      }
      if (this.canvas.width === width && this.canvas.height === height) return false;
      this.canvas.width = width; this.canvas.height = height;
      return true;
    }
    // The canvas's size in device pixels as the browser lays it out (a ResizeObserver's device-pixel-content-box): kept
    // for the placement it was counted for, and the canvas placed again when it differs from the buffer (a new ratio, a
    // move of the box, or the browser's count against sizeCanvas's). A count made for an earlier placement (its CSS size
    // is not the canvas's now) is left for the one that follows.
    devicePixels(entry) {
      const size = entry && entry.devicePixelContentBoxSize && entry.devicePixelContentBoxSize[0];
      if (!size || this.destroyed) return;
      const box = this.canvasBox, rect = entry.contentRect;
      if (!box || Math.abs(rect.width - box.laid[0]) > .02 || Math.abs(rect.height - box.laid[1]) > .02) return;
      const before = this.counted;
      this.counted = { key: this.placed, size: [size.inlineSize, size.blockSize] };
      if (before && before.key === this.placed && before.size[0] === size.inlineSize && before.size[1] === size.blockSize) return;
      if (size.inlineSize !== this.canvas.width || size.blockSize !== this.canvas.height) this.fitBox();
    }

    // ----- frames ----------------------------------------------------------------
    scheduleRender() { if (!this.destroyed) this.loop.request(); }
    get renderScheduled() { return this.loop.pending; }
    activeId() { return this.isCoarse ? (this.selectedId || this.hoveredId) : (this.hoveredId || this.selectedId); }

    // The camera of this frame, worked out once in double precision and split for the shaders. The shaders work in
    // the box's CSS pixels: under 160 pixels the map's scale is the camera's times the box's fit (boxFit) and the box's
    // centre is the map's (the SVG renderer's viewBox does the same). Strokes and specks keep their pixel sizes there, as
    // non-scaling strokes do. k: the scale on screen; scale: the camera's own, which the looks that follow the scale use.
    // The canvas may reach a few device pixels past the box (sizeCanvas): the screen is the canvas's, width by height CSS
    // pixels, and the camera's centre the map point at the canvas's centre, so that every map point is drawn where it
    // lies in the box.
    frameCamera(now) {
      const t = this.transform, [boxWidth, boxHeight] = this.viewSize(), kk = t.k * this.boxFit().fit;
      const c = this.canvasBox || { x: 0, y: 0, width: boxWidth, height: boxHeight }, width = c.width, height = c.height;
      const ox = (this.width / 2 - t.x) / t.k + (c.x + width / 2 - boxWidth / 2) / kk, oy = (this.height / 2 - t.y) / t.k + (c.y + height / 2 - boxHeight / 2) / kk;
      const N = Math.hypot(ox, oy), split = v => [TauGL.high(v), TauGL.low(v)];
      const gl = this.gl, buffer = [gl.drawingBufferWidth, gl.drawingBufferHeight];
      return {
        k: kk, scale: t.k, width, height, buffer, px: [buffer[0] / width, buffer[1] / height], strictPoints: !!this.testPointsOnly, spread: !!this.speckSpread, looks: this.testLooks ? Float32Array.from(LOOKS, (one, i) => this.testLooks[i] === undefined ? one : this.testLooks[i]) : LOOKS,
        camHi: [TauGL.high(ox), TauGL.high(oy)], camLo: [TauGL.low(ox), TauGL.low(oy)],
        polar: { N: split(N), theta: split(Math.atan2(oy, ox)), er: N > 0 ? [ox / N, oy / N] : [1, 0], twoPi: split(Math.PI * 2), ruleInner: split(this.ruleInnerAt(now)) }
      };
    }

    // Draws the frame now, in two parts. The map part, when the map changed (a 'map' request, or
    // a direct call): the field (its stars, rings, rules), the sun, then each area's tint, dust far and near, and
    // outline, then the landed clouds (graph.js, drawField, drawCore, drawGalaxies, drawLanded), then the routes,
    // roadmaps, figures, links, layers and papers (render), into the map texture M (mapTarget). The top part, every
    // frame: M copied onto the canvas 1:1, then the open pull requests' stars, then the names. A top-only frame (a
    // 'top' request: the stars' twinkle) draws no map, so it costs the copy and the stars. graph.testNoMapCache (checks
    // only) draws the map part straight onto the canvas, as without the map texture (every frame a map frame); graph.testCopy:
    // 'quad' (the default), 'blit' or 'linear' (a control), the copy's method. Each mark's look follows the scale uniform and the
    // pass's flags; nothing here animates by itself.
    render(part) {
      const gl = this.gl, direct = !!this.testNoMapCache;
      // The map part runs for a direct call, a map request, an M not yet drawn (made again, or after a direct draw).
      const mapPart = part !== 'top' || this.loop.map || !this.mapValid || direct;
      this.loop.drawn(mapPart);
      // A frame that returns before drawing the map leaves M as it was: the next frame draws it (mapValid false), as a
      // map request it used up would have.
      if (this.destroyed || this.lost) { this.mapValid = false; return; }
      // A top-only frame of a renderer that failed (it waits for the page to swap) draws nothing more.
      if (!mapPart && this.failed) return;
      // A buffer with no pixels (a box with no size) draws nothing; before a universe comes the map is the page's
      // background, not the canvas's black.
      if (!(gl.drawingBufferWidth > 0 && gl.drawingBufferHeight > 0)) { this.mapValid = false; return; }
      const started = performance.now();
      let frame = this.lastFrame, draws = 0;
      if (mapPart) {
        // The box moved on the page without changing its size (the layout above it, which no observer reports): the canvas
        // is placed on whole device pixels again before it is drawn. Layout is clean in a frame, so the read is cheap.
        if (this.unscroll && (this.container.scrollLeft || this.container.scrollTop)) { this.container.scrollLeft = 0; this.container.scrollTop = 0; }
        // The box's place this frame (layout is clean in a frame): the pointer's events are placed through it (pickClient).
        const rect = this.container.getBoundingClientRect();
        this.frameRect = { left: rect.left, top: rect.top };
        if (this.placedAt) {
          const [left, top, ratio] = this.placedAt;
          if (rect.left !== left || rect.top !== top || (window.devicePixelRatio || 1) !== ratio) this.sizeCanvas(rect);
        }
      }
      // M follows the drawing buffer's size (after the placement, before the clear): made again, it must be drawn.
      const buffer = [gl.drawingBufferWidth, gl.drawingBufferHeight];
      if (!direct && this.mapTex.ensure(buffer[0], buffer[1])) { this.mapValid = false; if (!mapPart) { this.render('map'); return; } }
      if (!this.universe || !this.scene) {
        gl.bindFramebuffer(gl.FRAMEBUFFER, null);
        gl.viewport(0, 0, buffer[0], buffer[1]);
        gl.clearColor(BACKGROUND[0], BACKGROUND[1], BACKGROUND[2], 1); gl.clear(gl.COLOR_BUFFER_BIT);
        this.mapValid = false;
        return;
      }
      const p = this.programs;
      if (mapPart) {
        frame = this.frameCamera(this.now());
        // The map's target: M, or the canvas (testNoMapCache). The speck passes draw into their scratch texture and come
        // back to it (frame.target). testSpeckNull (a control): they come back to the canvas instead.
        const target = direct ? null : this.mapTex.fbo;
        frame.target = this.testSpeckNull ? null : target;
        gl.disable(gl.DITHER);
        gl.bindFramebuffer(gl.FRAMEBUFFER, target);
        gl.viewport(0, 0, buffer[0], buffer[1]);
        gl.clearColor(BACKGROUND[0], BACKGROUND[1], BACKGROUND[2], 1); gl.clear(gl.COLOR_BUFFER_BIT);
        // Premultiplied colours, painter's order.
        gl.enable(gl.BLEND); gl.blendEquation(gl.FUNC_ADD); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
        const table = this.galaxyTable();
        this.diskPass(frame);
        draws += p.field.draw(frame);
        draws += p.polar.draw(frame, 'guides', table);
        draws += p.polar.draw(frame, 'tints', table);
        draws += p.polar.draw(frame, 'outlines', table);
        this.lastFrame = frame; this.mapValid = !direct;
        this.frames++;
      }
      // The top part: M copied (unless the map was drawn onto the canvas itself), then the stars and the names. Both
      // framebuffer bindings are left on the canvas, so that readPixels after render() reads it.
      if (!direct) { gl.viewport(0, 0, gl.drawingBufferWidth, gl.drawingBufferHeight); this.copyMethod = this.mapCopy.copy(this.mapTex, this.testCopy); }
      gl.bindFramebuffer(gl.READ_FRAMEBUFFER, null); gl.bindFramebuffer(gl.DRAW_FRAMEBUFFER, null);
      gl.viewport(0, 0, buffer[0], buffer[1]);
      gl.enable(gl.BLEND); gl.blendEquation(gl.FUNC_ADD); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
      draws += this.topPass(frame);
      this.topFrames = (this.topFrames || 0) + 1;
      if (mapPart) { this.draws = draws; this.lastFrameMs = performance.now() - started; } else this.topMs = performance.now() - started;
      if (!mapPart) return;
      // The sector rules' inner end follows the disk while it opens or closes (setDisk): a frame each until it is there
      // (none asked for under a test clock: a check moves the clock and draws).
      const clock = this.now();
      if (this.ruleTween && clock < this.ruleTween.start + this.ruleTween.duration) { if (this.testClock == null) this.loop.request(); }
      else this.ruleTween = null;
    }
    topPass(frame) {
      let draws = 0;
      return draws;
    }
    seedWidths(graph, widths) {
    }
    // ----- data ------------------------------------------------------------------
    setUniverse(universe, settings) {
      settings = settings || {};
      // Progress given for another universe's objects does not carry over: the SVG renderer writes it onto the objects
      // themselves, so a new universe starts from its own (the same universe given again keeps it).
      if (universe !== this.universe) this.progressValues.clear();
      this.universe = universe; this.busy = false;
      // Every mark is made afresh: what was under the mouse is gone without a leave, and the next frame enters what
      // is there.
      this.selectedId = universe.byId.has(settings.selectedId) ? settings.selectedId : null;
      this.showReferences = !!settings.showReferences;
      this.progressVersion = (this.progressVersion || 0) + 1;
      if (universe.disk) this.diskState = this.diskState || 'closed';
      this.scene = null; this.nameMemory = null; this.solveKey = null;
      // The sector rules start where this universe's guides and the disk's state put them, without a tween.
      const guides = universe.guides;
      // Its item places too: a list of the last universe's indices is not this one's.
      this.ruleTween = null; this.diskTween = null; this.diskKey = null; this.diskCount = 0; this.diskPrewarm = null; this.diskWhere = null;
      this.diskDrawn = universe.disk ? TauGLDisk.look(this.diskState || 'closed') : null;
      this.ruleInner = guides ? (this.diskState === 'open' && universe.disk ? Math.max(guides.inner, universe.disk.outer) : guides.inner) : undefined;
      this.scene = TauGLScene.pack(universe, node => this.progressOf(node));
      this.placeLive();
      if (!this.lost) this.upload();
      if (settings.camera) this.restoreCamera(settings.camera);
      else if (settings.keepCamera && this.transform !== d3.zoomIdentity) this.scheduleRender();
      else { this.awaitingFit = true; this.resize(); }
      this.scheduleRender();
      return this;
    }

    // Progress kept here as given (a value, or { progress, progressLabel, unlocked }), not on the universe's nodes;
    // the areas' dust takes its colour from it, and the page hands it on if the SVG renderer takes over (app.js).
    setProgress(values) {
      if (!this.universe) return this;
      const progress = values instanceof Map ? values : new Map(Object.entries(values || {}));
      progress.forEach((value, id) => { if (this.universe.byId.has(id)) this.progressValues.set(id, value); });
      this.progressVersion++;
      this.scheduleRender();
      return this;
    }

    setReferences(show) { this.showReferences = !!show; this.scheduleRender(); return this; }
    setLanded(counts) {
      this.landedCounts = counts instanceof Map ? counts : new Map(Object.entries(counts || {}));
      this.scheduleRender();
      return this;
    }
    // An empty list after an empty list changes nothing drawn: no frame (live.js publishes on its timers, a pull request's
    // linger and prune, whether or not anything changed; with no stars a quiet map stays without frames).
    setLive(items) {
      items = items || [];
      if (!items.length && Array.isArray(this.liveItems) && !this.liveItems.length) return this;
      this.liveItems = items; this.placeLive(); return this;
    }
    // When each open pull request entered its present state and when it first appeared (graph.js, drawLive), kept although no
    // star is drawn here yet: captureState hands them to the SVG renderer (the fallback, export and print), whose closed or
    // merged star then goes on with its fade instead of starting it again.
    placeLive() {
      if (!this.universe) return;
      const now = this.now(), clocks = new Map();
      this.liveItems.forEach(item => {
        if (!this.universe.byId.has(item.roadmapId)) return;
        const was = this.liveClocks.get(item.key), state = liveState(item);
        clocks.set(item.key, { state, since: was && was.state === state ? was.since : now, born: was ? was.born : now });
      });
      this.liveClocks = clocks;
    }

    select(id, fromBackground) {
      this.selectedId = this.universe && this.universe.byId.has(id) ? id : null;
      if (this.selectedId && this.universe.byId.get(this.selectedId).level === 'mathlib' && this.diskState !== 'open') this.setDisk('open', false);
      this.selectedLinkId = null; this.linkPin = null;
      this.scheduleRender();
      if (fromBackground && this.options.onClear) this.options.onClear();
      return this;
    }

    // ----- the Mathlib disk -------------------------------------------------------------------------------------
    // Open ('open'), open a little ('peek') or close ('closed') the disk (graph.js, setDisk): its group's scale and
    // opacity move from what the last frame drew to the state's look (disk.js, tween; easeCubicOut, 250 / 450 / 350
    // ms), at once with animate false or reduced motion. Every map frame reads them at now() (diskPass); the first frame
    // at or past the tween's end clears diskAnimating (the names, hidden while it is set, are placed again then). A
    // setDisk to the state it is in starts its tween again, as graph.js's does. The sector rules start at the disk's rim
    // while it is open, moving there with d3's default easing (graph.js, setDisk). Both on now(), the
    // test clock when set (no frames are asked for then: a check moves the clock and draws).
    setDisk(state, animate = true) {
      const disk = this.universe && this.universe.disk;
      if (!disk || !['closed', 'peek', 'open'].includes(state)) return this;
      const now = this.now(), still = !animate || !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
      const drawn = this.diskDrawn || TauGLDisk.look(this.diskState || 'closed');
      this.diskState = state;
      this.diskTween = TauGLDisk.tween(drawn, state, now, still);
      this.diskAnimating = !still;
      const guides = this.universe.guides;
      if (guides) {
        const to = state === 'open' ? Math.max(guides.inner, disk.outer) : guides.inner, from = this.ruleInnerAt(now);
        this.ruleTween = still || from === to ? null : { from, to, start: now, duration: TauGLDisk.DISK_TIMES[state] };
        this.ruleInner = to;
      }
      this.scheduleRender();
      return this;
    }
    ruleInnerAt(now) {
      const guides = this.universe && this.universe.guides;
      if (!guides) return 0;
      return TauGLDisk.ruleAt(this.ruleInner === undefined ? guides.inner : this.ruleInner, this.ruleTween, now);
    }
    // The disk of this frame: its look at now() (the tween ended here: diskAnimating cleared,
    // or the next frame asked for while it runs), and the items drawn, for the state it goes to (disk.js, list), made
    // again when the camera, the view, the state or the item highlighted changed; diskVersion counts changes of the
    // list's content (the index buffer, the names, the stops). frame.disk: { s, o, grow, active, selected (item
    // indices or -1), and the checks' looks (graph.testDisk: base, rules, dust, core, ring; hidden: none of it drawn) }, or
    // null without a disk.
    diskPass(frame) {
      const disk = this.scene && this.scene.disk;
      frame.disk = null;
      // A fade of the names (diskNameFade) only while the disk stays open and still.
      if (this.nameFadeAt != null && (this.diskState !== 'open' || this.diskAnimating || !disk)) this.nameFadeAt = null;
      // No disk drawn (a universe without one, or without the sun it is packed round): no tween either, so none is left
      // under way (a switch mid-animation kept diskAnimating, which hides the names).
      if (!disk) { this.diskCount = 0; this.diskTween = null; this.diskAnimating = false; if (this.programs && this.programs.disk) this.programs.disk.layerRelease(); return; }
    }

    // ----- queries and state (the surface TauGraph's checks read) ---------------------------
    // A box under 160 pixels shows the map scaled into it and centred (resize): that scale and offset, else 1 and 0.
    boxFit() {
      const [width, height] = this.box || [0, 0];
      if (!(width > 0 && height > 0)) return { fit: 1, x: 0, y: 0 };
      const fit = Math.min(width / this.width, height / this.height);
      return { fit, x: (width - this.width * fit) / 2, y: (height - this.height * fit) / 2 };
    }
    chartBox() { const box = this.container.getBoundingClientRect(); return { left: box.left, top: box.top, width: box.width, height: box.height }; }
    // The same shape as TauGraph's captureState (graph.js): camera, selection, hover, references, disk, landed counts,
    // open pull requests and each star's state, age and time shown.
    // The open pull requests' stars' clock: graph.testClock (checks only) when set, else
    // performance.now(), as graph.js's now(). Every reader of the stars' clocks uses it; nothing else does.
    now() { return this.testClock != null ? this.testClock : performance.now(); }
    captureState() {
      const now = this.now(), stars = {};
      this.liveClocks.forEach((clock, key) => { stars[key] = { state: clock.state, age: now - clock.since, born: now - clock.born }; });
      return JSON.parse(JSON.stringify({ camera: this.captureCamera(), selectedId: this.selectedId, selectedLinkId: this.selectedLinkId, hoveredId: this.hoveredId, hoveredLinkId: this.hoveredLinkId,
        linkPin: this.linkPin || null, focusHover: !!this.focusHover, liveRingKey: this.liveHoverKey || null, showReferences: !!this.showReferences, diskState: this.diskState || null, landed: Object.fromEntries(this.landedCounts), live: this.liveItems, stars }));
    }
    restoreState(state) {
      if (!state || !this.universe) return this;
      this.setLanded(state.landed || {});
      this.showReferences = !!state.showReferences;
      if (state.diskState) this.setDisk(state.diskState, false);
      this.selectedId = this.universe.byId.has(state.selectedId) ? state.selectedId : null;
      const lists = { star: u => u.starEdges, roadmap: u => u.constellationEdges, related: u => u.relatedEdges, paper: u => u.artefactEdges };
      const linkOf = id => { const link = /^(\w+):(\d+)$/.exec(id || ''), edges = link && lists[link[1]] && lists[link[1]](this.universe); return edges && +link[2] < edges.length ? id : null; };
      this.hoveredId = this.universe.byId.has(state.hoveredId) ? state.hoveredId : null; this.hoveredLinkId = linkOf(state.hoveredLinkId);
      this.selectedLinkId = linkOf(state.selectedLinkId);
      // Whose links are drawn, and the star under the mouse (graph.js's restoreState).
      this.linkPin = this.selectedLinkId && this.universe.byId.has(state.linkPin) ? state.linkPin : null;
      this.focusHover = !!state.focusHover && this.hoveredId != null;
      this.setLive(state.live || []);
      this.liveHoverKey = state.liveRingKey != null && this.liveClocks.has(state.liveRingKey) ? state.liveRingKey : null;
      const now = this.now(), saved = state.stars || {};
      this.liveClocks.forEach((clock, key) => {
        const was = saved[key];
        if (!was || was.state !== clock.state || !Number.isFinite(was.age)) return;
        clock.since = now - was.age; clock.born = now - (Number.isFinite(was.born) ? was.born : was.age);
      });
      this.restoreCamera(state.camera);
      this.render();
      return this;
    }

    // TauGraph's debugState, from the last frame drawn (a frame due, or names not yet placed for the camera, are drawn
    // first: labelBoxes). gl: the renderer's own figures (frames drawn, draw calls in the last, its time in ms).
    debugState(options) {
      const universe = this.universe || { galaxies: [], constellations: [], stars: [], planets: [], routes: [] }, k = this.transform.k;
      // What the last frame's pass drew (pass.js); its lists are indices into the scene's marks.
      const labelBoxes = [];
      const seen = this.visibleMarks || { areas: [], roadmaps: [], resolved: [], stars: [], artefacts: [] };
      // The names' flags as graph.js writes them onto the universe (names.js keeps them in arrays).
      const st = this.nameState, roadmapIndex = new Map(), flag = (list, i) => !!(list && i !== undefined && list[i]);
      // graph.js's resolved flags as written onto the universe: kept by the pass (pass.js) for a roadmap out of the cull.
      const resolvedKept = null;
      const out = {
        layout: 'universe', width: this.width, height: this.height, transform: { x: this.transform.x, y: this.transform.y, k },
        selectedId: this.selectedId, hoveredId: this.hoveredId, focus: this.focus(), lastFocus: this.lastFocus, busy: this.busy, clicksSuppressed: Date.now() < this.suppressClicksUntil,
        counts: { galaxies: universe.galaxies.length, constellations: universe.constellations.length, stars: universe.stars.length, planets: universe.planets.length, routes: universe.routes.length, strongRoutes: universe.routes.filter(r => r.strong).length },
        visible: { galaxies: seen.areas.length, constellations: seen.roadmaps.length, resolved: seen.resolved.length, stars: seen.stars.length, planets: 0, artefacts: seen.artefacts.length, labels: labelBoxes.length },
        artefacts: (universe.artefacts || []).map(a => ({ id: a.id, constellationId: a.constellationId, x: a.x, y: a.y, progress: TauGLScene.progressValue(this.progressOf(a)), unlocked: this.unlockedOf(a) })),
        rendered: 0,
        fields: (universe.fields || []).map((f, i) => ({ id: f.id, label: f.label, galaxyIds: f.galaxyIds, labelVisible: flag(st && st.labelVisible, i) })),
        galaxies: universe.galaxies.map((g, i) => ({ id: g.id, label: g.label, fieldId: g.fieldId || null, x: g.x, y: g.y, rx: g.rx, ry: g.ry, count: g.count, headingVisible: flag(st && st.headingVisible, i) })),
        constellations: universe.constellations.map(c => { const progress = this.progressOf(c), node = { progress };
          return { id: c.id, galaxyId: c.galaxyId, x: c.x, y: c.y, r: c.r, stars: c.starIds.length, resolved: flag(resolvedKept, roadmapIndex.get(c.id)), nameVisible: flag(st && st.nameVisible, roadmapIndex.get(c.id)), progress: TauGLScene.progressValue(progress), hasProgress: hasProgress(node), accent: accentOf(node), unmapped: !!c.unmapped }; }),
        stars: universe.stars.map(s => { const progress = this.progressOf(s), node = { progress };
          return { id: s.id, constellationId: s.constellationId, x: s.x, y: s.y, r: s.r, room: s.room, planets: s.planetIds.length, rank: s.rank, dependencyOrderValid: s.dependencyOrderValid, progress: TauGLScene.progressValue(progress), accent: accentOf(node) }; }),
        routes: universe.routes.map(({ source, target, dependencies, witnesses, strong }) => ({ source, target, dependencies, witnesses, strong: !!strong })),
        labelBoxes,
        diskState: this.diskState || null,
        // The links drawn, the card, the open pull requests' stars.
        links: [], card: this.card ? this.card.state(this.boxFit()) : null,
        live: [],
        gl: { live: this.liveStats ? { ...this.liveStats } : null, topFrames: this.topFrames || 0, topMs: this.topMs === undefined ? null : this.topMs, copy: this.copyMethod || null,
          memory: { mapTexture: this.mapTex ? this.mapTex.bytes : 0, scratch: this.scratch ? this.scratch.bytes : 0, links: this.programs && this.programs.links ? this.programs.links.bytes() : 0, live: this.programs && this.programs.live ? this.programs.live.bytes() : 0,
            atlasTexels: this.nameStats ? this.nameStats.texels : null, disk: this.programs && this.programs.disk ? this.programs.disk.bytes : 0 },
          frames: this.frames, draws: this.draws, frameMs: this.lastFrameMs, passMs: this.passMs === undefined ? null : this.passMs, lost: this.lost, failed: this.failed, buffer: [this.gl.drawingBufferWidth, this.gl.drawingBufferHeight], twinMs: this.twinMs === undefined ? null : this.twinMs, twinLabelsDue: this.twinLabelsDue === undefined ? null : this.twinLabelsDue, routeMs: this.programs && this.programs.strokes ? this.programs.strokes.buildMs : null, keepMs: this.keepMs === undefined ? null : this.keepMs, names: this.nameStats || null, tooltip: this.tooltip ? this.tooltip.state() : null, stops: { count: this.stopsStats.count, pending: !!this.stopsPending, refreshes: this.stopsStats.refreshes, ms: this.stopsStats.ms }, pick: { ms: this.moveMs === undefined ? null : this.moveMs, pickMs: this.pickMs === undefined ? null : this.pickMs, version: this.pickVersion || 0 } }
      };
      return out;
    }
    progressOf(node) {
      if (!this.progressValues.has(node.id)) return node.progress;
      const value = this.progressValues.get(node.id);
      return value && typeof value === 'object' ? value.progress : value;
    }
    // A paper's unlocked flag as given with its progress ({ progress, progressLabel, unlocked }), else its own.
    unlockedOf(node) {
      const value = this.progressValues.get(node.id);
      return !!(value && typeof value === 'object' && 'unlocked' in value ? value.unlocked : node.unlocked);
    }

    // ----- export and print through the SVG renderer -----------------------------------------------------------------
    // A TauGraph in a hidden box beside this one's, of its size and at its place (its code reads computed styles, measures
    // text and reads the page's controls over the map), handed this renderer's state and progress as a renderer switch
    // hands them (app.js, fallBack), and drawn at once until its names are settled. It shares the universe: this
    // renderer keeps nothing on the universe's objects. { graph, box, destroy() }, or null with no universe or once
    // this renderer is destroyed.
    svgTwin() {
      const host = this.container.parentNode, mine = this.container;
      if (this.destroyed || !host || !this.universe || !window.TauGraph) return null;
      const box = document.createElement('div');
      box.className = 'tau-gl-twin'; box.setAttribute('aria-hidden', 'true');
      // Placed as the box is: as a share of the containing block when they share it (#graph in .graph-shell), so that a
      // print layout sizes both alike; else in pixels.
      const own = mine.getBoundingClientRect(), outer = host.getBoundingClientRect(), style = window.getComputedStyle(host);
      if (mine.offsetParent === host) {
        const left = outer.left + parseFloat(style.borderLeftWidth), top = outer.top + parseFloat(style.borderTopWidth);
        const width = outer.width - parseFloat(style.borderLeftWidth) - parseFloat(style.borderRightWidth), height = outer.height - parseFloat(style.borderTopWidth) - parseFloat(style.borderBottomWidth);
        const share = (value, whole) => (whole > 0 ? value / whole * 100 : 0) + '%';
        Object.assign(box.style, { left: share(own.left - left, width), top: share(own.top - top, height), width: share(own.width, width), height: share(own.height, height) });
      }
      else Object.assign(box.style, { left: mine.offsetLeft + 'px', top: mine.offsetTop + 'px', width: own.width + 'px', height: own.height + 'px' });
      // Hidden, not undisplayed, so that it has a size; before the box in the page, so that the box (positioned) lies over
      // it and takes the pointer.
      Object.assign(box.style, { position: 'absolute', visibility: 'hidden', pointerEvents: 'none' });
      host.insertBefore(box, mine);
      let graph = null;
      const restore = this.keepUniverse();
      try {
        graph = new TauGraph(box, {});
        // Seeded with this renderer's widths of the names: the twin places the names as the screen shows them.
        this.seedWidths(graph);
        // The twin's clock held at this renderer's moment of capture (graph.js reads its test clock where it reads the
        // time: the twinkle in starLook, restoreState's stamps), so that its export shows the stars as they are now on
        // this page, as the SVG page's own export does at its call; its making (names settled again, settleTwin) takes
        // long enough to move a twinkle (.97 written as .83). It also asks for no star frames (paintStars).
        const at = this.now(), state = this.captureState();
        graph.testClock = at;
        graph.setUniverse(this.universe, { selectedId: state.selectedId, showReferences: state.showReferences, camera: state.camera });
        if (this.progressValues.size) graph.setProgress(this.progressValues);
        graph.restoreState(state);
        this.settleTwin(graph);
      } catch (error) { try { if (graph) graph.destroy(); } finally { box.remove(); restore(); } throw error; }
      // Each step of the clean-up runs whatever the one before it did.
      return { graph, box, destroy: () => { try { graph.destroy(); } finally { try { box.remove(); } finally { restore(); } } } };
    }
    // Names measured for the first time move others: the hidden graph is drawn again until none is (graph.js does it in
    // later frames, which a print does not wait for: it rasterises as soon as beforeprint returns), at most 16 times.
    // twinLabelsDue (debugState): whether names were still to settle after that (never seen; the checks hold it false).
    settleTwin(graph) {
      for (let i = 0; i < 16 && graph.labelsDue; i++) graph.render();
      this.twinLabelsDue = !!graph.labelsDue;
    }
    // The SVG renderer writes onto the universe's objects (graph.js, by grep for writes onto them: setProgress's progress,
    // progressLabel and unlocked on the objects given; collectScene's labelVisible on fields, headingVisible on
    // galaxies, resolved and nameVisible on roadmaps, systemVisible and nameVisible on layers, nameVisible, kindVisible,
    // cardVisible, moonsVisible and moonNamesVisible on planets, x, y, r, planetId and id on their moons; collectDisk's
    // __named on disk items), which this renderer and a later fallback would then read. Those fields of those objects
    // are kept before a hidden SVG graph is made, and the returned function puts back those that differ when it goes
    // (a field that was absent is removed): the universe is left as it was found. Fields nobody else writes are
    // not rewound. Two hidden graphs on one universe (a page with two renderers printing): only the first keeps and
    // only the last puts back, so the order they go in does not matter. keepMs: the cost of keeping and putting back.
    keepUniverse() {
      const u = this.universe, holder = KEPT.get(u);
      if (holder) { holder.count++; return () => { if (--holder.count === 0) { KEPT.delete(u); holder.restore(); } }; }
      const started = performance.now(), objects = [], own = Object.prototype.hasOwnProperty;
      const add = (list, keys) => (list || []).forEach(o => { if (o) objects.push([o, keys]); });
      add(u.fields, SCENE_KEYS); add(u.galaxies, SCENE_KEYS); add(u.constellations, SCENE_KEYS); add(u.stars, SCENE_KEYS); add(u.planets, SCENE_KEYS);
      (u.planets || []).forEach(planet => add(planet.moons, MOON_KEYS));
      if (u.disk) add(u.disk.items, ['__named']);
      this.progressValues.forEach((value, id) => add([u.byId.get(id)], PROGRESS_KEYS));
      add(u.artefacts, PROGRESS_KEYS);
      const kept = objects.map(([o, keys]) => [o, keys, keys.map(key => own.call(o, key) ? [true, o[key]] : [false])]);
      const entry = {
        count: 1,
        restore: () => {
          const back = performance.now();
          kept.forEach(([o, keys, was]) => keys.forEach((key, index) => {
            const [had, value] = was[index];
            if (had && o[key] !== value) o[key] = value;
            else if (!had && own.call(o, key)) delete o[key];
          }));
          this.keepMs = (this.keepMs || 0) + performance.now() - back;
        }
      };
      KEPT.set(u, entry);
      this.keepMs = performance.now() - started;
      return () => { if (--entry.count === 0) { KEPT.delete(u); entry.restore(); } };
    }
    // The file the SVG renderer would give for this state (graph.js, exportSVG), from a hidden SVG graph made for it and
    // destroyed at once. twinMs: what that took, in ms.
    exportSVG() {
      const started = performance.now(), twin = this.svgTwin();
      if (!twin) return null;
      // The file takes each element's computed look: the box is shown while it is written (in this one task, so never on
      // screen), or every element would be written as hidden.
      try { twin.box.style.visibility = 'visible'; return twin.graph.exportSVG(); } finally { twin.destroy(); this.twinMs = performance.now() - started; }
    }
    // Print (beforeprint, afterprint): the same hidden SVG graph, made at once, with what its own print step writes
    // (graph.js, beforePrint); a print-only style shows it and hides the canvas. Both go when printing ends.
    printStart() {
      if (this.destroyed || this.printTwin) return;
      const started = performance.now(), twin = this.svgTwin();
      if (!twin) return;
      let style = null;
      try {
        twin.graph.beforePrint(); this.settleTwin(twin.graph);
        style = document.createElement('style');
        style.className = 'tau-gl-print';
        // The link card (card.js) too: the twin draws its own (restored with the selected link), the only one printed.
        style.textContent = '@media print { canvas.tau-graph-gl { display: none !important; } svg.tau-gl-card { display: none !important; } .tau-gl-twin { visibility: visible !important; } }';
        document.head.appendChild(style);
      } catch (error) { if (style) style.remove(); twin.destroy(); throw error; }  // nothing is left half made
      this.printTwin = twin; this.printStyle = style; this.twinMs = performance.now() - started;
    }
    printEnd() {
      const twin = this.printTwin, style = this.printStyle;
      this.printTwin = null; this.printStyle = null;
      try { if (twin) twin.destroy(); } finally { if (style) style.remove(); }
    }

    // Also undoes a constructor that failed part-way: each step is undone only if it was made.
    destroy() {
      if (this.destroyed) return;
      this.destroyed = true; this.loop.stop(); cancelAnimationFrame(this.revealJob);
      clearTimeout(this.focusTimer); clearTimeout(this.lostTimer); clearTimeout(this.diskTimer); clearTimeout(this.pressTimer); clearTimeout(this.stopsTimer); clearTimeout(this.liveTimer);
      if (this.stopsIdle && window.cancelIdleCallback) window.cancelIdleCallback(this.stopsIdle);
      if (this.idleNamesJob) { if (this.idleNamesTimer) clearTimeout(this.idleNamesJob); else if (window.cancelIdleCallback) window.cancelIdleCallback(this.idleNamesJob); }
      if (this.observer) this.observer.disconnect();
      if (this.pixelObserver) this.pixelObserver.disconnect();
      if (this.overlayWatch) this.overlayWatch.disconnect();
      if (this.overlayMutations) this.overlayMutations.disconnect();
      if (this.resize) window.removeEventListener('resize', this.resize);
      if (this.unlisten) this.unlisten();
      this.printEnd();
      if (this.zoomHost) TauGLCamera.unbindZoom(this);
      const gl = this.gl;
      if (!gl.isContextLost()) {
        if (this.programs) Object.values(this.programs).forEach(p => p.destroy());
        if (this.scratch) this.scratch.release();
        if (this.mapTex) this.mapTex.release();
        if (this.mapCopy) this.mapCopy.destroy();
        if (this.textAtlas) this.textAtlas.destroy();
        if (this.table) gl.deleteTexture(this.table);
        if (this.state) this.state.release();
        // The browser keeps only so many contexts: this one is given back now rather than when it is collected. Its
        // loss event finds no listener (unlisten) and the renderer destroyed.
        const lose = gl.getExtension('WEBGL_lose_context');
        if (lose) lose.loseContext();
      }
      this.table = null; this.state = null; this.scene = null;
      this.canvas.remove(); if (this.scale) this.scale.remove(); if (this.stops) this.stops.destroy(); if (this.card) this.card.destroy(); if (this.tooltip) this.tooltip.destroy();
      if (this.containerPosition !== undefined) this.container.style.position = this.containerPosition;
      if (this.containerOverflow !== undefined) this.container.style.overflow = this.containerOverflow;
    }

    static progressColor(value) { return TauGLScene.progressColor(value); }
  }
  Object.assign(TauGraphGL.prototype, TauGLCamera.methods);
  window.TauGraphGL = TauGraphGL;
})();
