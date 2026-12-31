/* The sector map's circles and rays round Mathlib: the distance rings and the sector
   rules (1 px strokes in ACCENT), each area's tint (a filled wedge) and its outline (a 1 px stroke round the wedge, seen
   while the area or its field is highlighted).

   Why polar: these marks are hundreds of thousands of pixels across at zone 10 and scale 900, so a pixel's distance to
   a ring or a rule cannot be found from the ring's centre or the rule's ends in single precision. The camera's place is
   given in polar form instead, its distance from Mathlib N and its angle θ, each in two parts; the vertex shader takes
   each mark's radius and angle (also in two parts) from them, which is exact where it matters (the two are close
   exactly when the mark is in view), and the fragment shader adds the pixel's small offset from the chart's centre.
   Distances are signed CSS pixels: for a circle of radius R, positive outside; for a ray at angle α, positive on the
   side of growing angle. Coverage is a box filter across them in device pixels. */
(function () {
  'use strict';
  const { CAMERA_GLSL, CAMERA_UNIFORMS, COVERAGE_GLSL } = window.TauGL;

  const POLAR_GLSL = `
uniform vec2 u_N;        // the camera's distance from Mathlib (the centre of the view), map units, two parts
uniform vec2 u_theta;    // its angle, radians, two parts
uniform vec2 u_er;       // the unit vector from Mathlib towards the camera
uniform vec2 u_twoPi;    // 2π in two parts
uniform vec2 u_ruleInner;// where the sector rules start now (the open disk's rim moves it), two parts
uniform vec4 u_disk;     // the Mathlib disk's scale and opacity this frame, and the checks' factors on its base's and rules' alpha
uniform float u_one;     // 1: keeps the compiler from simplifying the two-sums (twoSum)
const float PI = 3.141592653589793;
`;

  const VERTEX = `#version 300 es
precision highp float;
${CAMERA_GLSL}
${POLAR_GLSL}
uniform highp sampler2D u_galaxies;
uniform vec3 u_accent;
uniform vec3 u_tint;
uniform vec3 u_diskFill;
in vec4 a_pos;
in vec4 a_off;
in vec4 a_radii;
in vec4 a_angles;
in vec4 a_info;
flat out vec4 v_a;
flat out vec4 v_b;
flat out vec4 v_colour;
flat out ivec2 v_kind;

// (camera distance − r) in CSS px: exact when the two are close, as their parts are subtracted separately.
float radial(vec2 r) { return ((u_N.x - r.x) + (u_N.y - r.y)) * u_k; }
// a + b and its rounding error, exactly (Knuth's two-sum). Each step is multiplied by u_one (1, a uniform) so that a
// compiler allowed to re-associate floats cannot see that (a + b) − a is b and drop the error.
vec2 twoSum(float a, float b) {
  float s = (a + b) * u_one, v = (s - a) * u_one;
  return vec2(s, (a - (s - v)) + (b - v));
}
// θ − α in (−π, π], from their parts. Where the two lie either side of ±π, θ − α is near ±2π and its high parts' sum
// is not exact: its rounding error (up to 2.4e-7 rad, a pixel or two at zone 10 and scale 900) is kept in the low
// part, as is that of each turn by 2π.
float turn(vec2 a) {
  vec2 d = twoSum(u_theta.x, -a.x);
  float h = d.x, l = d.y + (u_theta.y - a.y);
  for (int i = 0; i < 3; i++) if (h + l > PI) { d = twoSum(h, -u_twoPi.x); h = d.x; l += d.y - u_twoPi.y; }
  for (int i = 0; i < 3; i++) if (h + l <= -PI) { d = twoSum(h, u_twoPi.x); h = d.x; l += d.y + u_twoPi.y; }
  return h + l;
}
// (sin d, 1 − cos d), by series near 0 where the built-ins are not precise enough (their error is multiplied by N·k).
vec2 sinVersine(float d) {
  if (abs(d) < .5) {
    float d2 = d * d, h = .5 * d, h2 = h * h;
    float s = d * (1. - d2 / 6. * (1. - d2 / 20. * (1. - d2 / 42. * (1. - d2 / 72.))));
    float sh = h * (1. - h2 / 6. * (1. - h2 / 20. * (1. - h2 / 42.)));
    return vec2(s, 2. * sh * sh);
  }
  return vec2(sin(d), 1. - cos(d));
}

void main() {
  int kind = int(a_info.x + .5), piece = int(a_info.y + .5), galaxy = int(a_info.z + .5);
  float alpha = a_info.w;
  vec3 rgb = u_accent;
  // The disk's base (4) and rules (5): at the disk's opacity (graph.js, the group's), scaled about Mathlib.
  float scale = kind >= 4 ? u_disk.x : 1.;
  if (kind >= 4) { alpha *= u_disk.y * (kind == 4 ? u_disk.z : u_disk.w); if (kind == 4) rgb = u_diskFill; }
  else if (kind >= 2) {
    vec4 row = texelFetch(u_galaxies, ivec2(galaxy, 1), 0);
    alpha = kind == 2 ? row.x : row.y;
    if (kind == 2) rgb = u_tint;
  }
  v_kind = ivec2(kind, piece);
  v_colour = vec4(rgb * alpha, alpha);
  if (alpha <= 0.) { gl_Position = vec4(2., 2., 2., 1.); return; }  // not seen: nothing to rasterise
  float Nk = (u_N.x + u_N.y) * u_k;
  if (kind == 0) v_a = vec4(radial(a_radii.xy), 0., 0., 0.);
  else if (kind == 1 || kind == 5) {
    vec2 sv = sinVersine(turn(a_angles.xy));
    // How far past the rule's inner end and its outer end the camera's foot on the rule lies, in px.
    vec2 inner = kind == 1 ? u_ruleInner : a_radii.xy * scale;
    v_a = vec4(sv.x, 1. - sv.y, radial(inner) - Nk * sv.y, radial(a_radii.zw * scale) - Nk * sv.y);
  } else if (kind == 4) v_a = vec4(0., radial(a_radii.zw * scale), 0., 0.);
  else {
    vec2 s0 = sinVersine(turn(a_angles.xy)), s1 = sinVersine(turn(a_angles.zw));
    float span = (a_angles.z - a_angles.x) + (a_angles.w - a_angles.y);
    v_a = vec4(radial(a_radii.xy), radial(a_radii.zw), span > PI ? 1. : 0., 0.);
    v_b = vec4(s0.x, 1. - s0.y, s1.x, 1. - s1.y);
  }
  // The bounding triangles: the base point pushed along the radius and across it by a margin (and, outwards from an
  // arc, by its chords' sagitta at this scale), so that every pixel the mark covers is inside them.
  vec2 base = toScreen(a_pos * scale), dir = length(a_pos.xy) > 0. ? normalize(a_pos.xy) : vec2(1., 0.), across = vec2(-dir.y, dir.x);
  float margin = kind == 1 || kind == 5 || piece >= 2 ? 3.5 : 2.5;
  gl_Position = toClip(base + dir * a_off.x * (margin + a_off.z * scale * u_k) + across * a_off.y * margin);
}`;

  const FRAGMENT = `#version 300 es
precision highp float;
${CAMERA_GLSL}
${POLAR_GLSL}
${COVERAGE_GLSL}
flat in vec4 v_a;
flat in vec4 v_b;
flat in vec4 v_colour;
flat in ivec2 v_kind;
out vec4 colour;
void main() {
  float s = devicePx();
  // The pixel's offset from the chart's centre, CSS px, along and across the camera's radius.
  vec2 q = vec2(gl_FragCoord.x / u_px.x - u_view.x * .5, u_view.y * .5 - gl_FragCoord.y / u_px.y);
  vec2 er = u_er, et = vec2(-er.y, er.x);
  float qr = dot(q, er), qt = dot(q, et), Nk = (u_N.x + u_N.y) * u_k;
  float a = Nk + qr, b = qt, rho = sqrt(a * a + b * b);
  // The pixel's distance from Mathlib minus the camera's, without subtracting two large numbers where they are large.
  float out_ = a > 0. ? qr + b * b / (rho + a) : rho - Nk;
  float cover;
  if (v_kind.x == 0) cover = strokeCover((v_a.x + out_) * s, s);
  else if (v_kind.x == 4) cover = edgeCover(-(v_a.y + out_) * s);
  else if (v_kind.x == 1 || v_kind.x == 5) {
    float across = a * v_a.x + b * v_a.y, along = qr * v_a.y - b * v_a.x;
    cover = strokeCover(across * s, s) * edgeCover((v_a.z + along) * s) * edgeCover(-(v_a.w + along) * s);
  } else {
    // Inside distances: beyond the inner arc, within the outer arc, past the first ray, before the last.
    float i0 = v_a.x + out_, i1 = -(v_a.y + out_);
    float i2 = a * v_b.x + b * v_b.y, i3 = -(a * v_b.z + b * v_b.w);
    float angular = v_a.z > .5 ? max(i2, i3) : min(i2, i3), inside = min(min(i0, i1), angular);
    if (v_kind.x == 2) cover = edgeCover(inside * s);
    else {
      // The outline is drawn in four pieces whose bounds overlap at the corners: each pixel is drawn by the piece of
      // the boundary nearest it (the smallest inside distance), so none is drawn twice. Of the two rays, that is the
      // one whose distance makes the angular one: the nearer for a wedge up to π wide, the farther for a wider one
      // (where a pixel near one ray can lie far on the outer side of the other ray's line).
      int ray = (v_a.z > .5 ? i2 >= i3 : i2 <= i3) ? 2 : 3;
      int nearest = i0 <= i1 && i0 <= angular ? 0 : i1 <= angular ? 1 : ray;
      if (nearest != v_kind.y) discard;
      cover = strokeCover(inside * s, s);
    }
  }
  if (cover <= 0.) discard;
  colour = v_colour * cover;
}`;

  function create(gl) {
    const uniforms = [...CAMERA_UNIFORMS, 'u_N', 'u_theta', 'u_er', 'u_twoPi', 'u_ruleInner', 'u_one', 'u_galaxies', 'u_accent', 'u_tint', 'u_disk', 'u_diskFill'];
    const prog = TauGL.program(gl, 'polar', VERTEX, FRAGMENT, TauGLScene.POLAR_LAYOUT.map(([name]) => name), uniforms);
    const accent = TauGLScene.rgb(TauGLScene.colours.ACCENT), tint = TauGLScene.rgb(TauGLScene.colours.TINT), diskFill = TauGLScene.rgb('#9fb3c8');
    let mesh = null, ranges = null;
    return {
      upload(scene) {
        this.release();
        ranges = scene.polar.ranges;
        if (scene.polar.data.length) mesh = TauGL.vertexArray(gl, prog, scene.polar.data, TauGLScene.POLAR_LAYOUT, 0);
      },
      // part: 'guides', 'tints', 'outlines' or 'disk'; table: the galaxies' table texture (graph-gl.js). The disk's
      // look (frame.disk: s, o, and the checks' base and rules factors): nothing is drawn while its scale is 0.
      draw(frame, part, table) {
        const range = ranges && ranges[part], disk = frame.disk;
        if (!mesh || !range || !range[1] || (part === 'disk' && !(disk && disk.s > 0 && disk.o > 0))) return 0;
        gl.useProgram(prog.program); TauGL.setCamera(gl, prog, frame);
        const u = prog.uniforms, p = frame.polar;
        gl.uniform2f(u.u_N, p.N[0], p.N[1]); gl.uniform2f(u.u_theta, p.theta[0], p.theta[1]); gl.uniform2f(u.u_er, p.er[0], p.er[1]);
        gl.uniform2f(u.u_twoPi, p.twoPi[0], p.twoPi[1]); gl.uniform2f(u.u_ruleInner, p.ruleInner[0], p.ruleInner[1]); gl.uniform1f(u.u_one, 1);
        gl.uniform3f(u.u_accent, accent[0], accent[1], accent[2]); gl.uniform3f(u.u_tint, tint[0], tint[1], tint[2]);
        gl.uniform3f(u.u_diskFill, diskFill[0], diskFill[1], diskFill[2]);
        gl.uniform4f(u.u_disk, disk ? disk.s : 0, disk ? disk.o : 0, disk && disk.base !== undefined ? disk.base : 1, disk && disk.rules !== undefined ? disk.rules : 1);
        gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, table); gl.uniform1i(u.u_galaxies, 0);
        gl.bindVertexArray(mesh.vao); gl.drawArrays(gl.TRIANGLES, range[0], range[1]); gl.bindVertexArray(null);
        return 1;
      },
      release() { if (mesh) { gl.deleteVertexArray(mesh.vao); mesh.buffers.forEach(b => gl.deleteBuffer(b)); mesh = null; } },
      destroy() { this.release(); gl.deleteProgram(prog.program); }
    };
  }

  window.TauGLPolar = { create };
})();
