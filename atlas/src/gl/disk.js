/* The Mathlib disk's state for the GL renderer: its group's scale and opacity as they move
   (graph.js, setDisk: a d3 transition of the group's transform and opacity, easeCubicOut), the sector rules' inner end
   (graph.js: its own transition, d3's default easeCubic), the items drawn in a frame (graph.js, collectDisk) and the
   rings round the active and selected items (graph.js, paintDiskItems). Pure: numbers in, numbers out, no DOM, so that
   the Node tests replay it (gl-disk.test.mjs). */
(function () {
  'use strict';
  const DISK_PEEK = .42, DISK_TIMES = { peek: 250, open: 450, closed: 350 };
  // d3's easeCubicOut and easeCubic (easeCubicInOut), copied.
  const cubicOut = t => --t * t * t + 1;
  const cubicInOut = t => ((t *= 2) <= 1 ? t * t * t : (t -= 2) * t * t + 2) / 2;
  // A state's resting look: scale and opacity of the group (graph.js, setDisk).
  const look = state => ({ s: state === 'open' ? 1 : state === 'peek' ? DISK_PEEK : 0, o: state === 'peek' ? .75 : 1 });

  // A tween of the group from what was drawn last (from: { s, o }) to the state's look, from start, for its time; none
  // (null) when still (reduced motion, restoreState, a selection opening it at once).
  function tween(from, state, start, still) {
    if (still) return null;
    return { from: { s: from.s, o: from.o }, to: look(state), start, duration: DISK_TIMES[state] };
  }
  // The group's look at time now: { s, o, done } (done: the tween has reached its end, or there is none).
  function at(state, tw, now, out) {
    out = out || {};
    if (!tw) { const l = look(state); out.s = l.s; out.o = l.o; out.done = true; return out; }
    const t = Math.min(1, Math.max(0, (now - tw.start) / tw.duration)), e = cubicOut(t);
    // An animation ends exactly at its look (graph.js's finish writes it).
    if (t >= 1) { out.s = tw.to.s; out.o = tw.to.o; out.done = true; return out; }
    out.s = tw.from.s + (tw.to.s - tw.from.s) * e; out.o = tw.from.o + (tw.to.o - tw.from.o) * e; out.done = false;
    return out;
  }
  // The sector rules' inner end at now: settled, or along its tween (d3's default easing).
  function ruleAt(settled, tw, now) {
    if (!tw) return settled;
    const t = Math.min(1, Math.max(0, (now - tw.start) / tw.duration));
    return tw.from + (tw.to - tw.from) * cubicInOut(t);
  }

  // The disk's names' fade in (graph-gl.js, diskNameFade): their opacity NAME_FADE_MS after the opening's end (start),
  // linear from 0 to 1; 1 with no fade (start null).
  const NAME_FADE_MS = 180;
  const nameFade = (start, now) => start == null ? 1 : Math.min(1, Math.max(0, (now - start) / NAME_FADE_MS));

  window.TauGLDisk = { DISK_PEEK, DISK_TIMES, look, tween, at, ruleAt, cubicOut, cubicInOut, NAME_FADE_MS, nameFade };
})();
