/* The GL renderer's drawing surface: a WebGL2 context on a canvas that fills the chart's box,
   its size in device pixels, the loss and return of the context, frames on demand, and what the programs share (the
   camera, coverage, the speck passes' texture). Plain WebGL2, no library. Loaded before the programs and graph-gl.js. */
(function () {
  'use strict';

  // The page draws opaque (the map's background is filled every frame), with no depth or stencil: marks are drawn in
  // painter's order and their edges are antialiased by coverage in the fragment shaders, so the canvas needs no
  // multisampling either. preserveDrawingBuffer stays off: a frame is drawn whole every time.
  const ATTRIBUTES = { alpha: false, antialias: false, depth: false, stencil: false, premultipliedAlpha: true, preserveDrawingBuffer: false, powerPreference: 'default' };

  // A context, or null where WebGL2 is not available (no driver, blocked, or the page asked for it to fail).
  function createContext(canvas) {
    try { return canvas.getContext('webgl2', ATTRIBUTES) || null; } catch (error) { return null; }
  }

  function compile(gl, type, source, name) {
    const shader = gl.createShader(type);
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS) && !gl.isContextLost()) {
      const log = gl.getShaderInfoLog(shader);
      gl.deleteShader(shader);
      throw new Error('TauGraphGL: the ' + name + ' shader did not compile: ' + log);
    }
    return shader;
  }

  // A program from two template strings, with its attributes bound to fixed locations (so one vertex array layout
  // serves it whatever the driver would choose) and its uniforms looked up once.
  function program(gl, name, vertex, fragment, attributes, uniforms) {
    const p = gl.createProgram(), vs = compile(gl, gl.VERTEX_SHADER, vertex, name + ' vertex'), fs = compile(gl, gl.FRAGMENT_SHADER, fragment, name + ' fragment');
    gl.attachShader(p, vs); gl.attachShader(p, fs);
    attributes.forEach((attribute, index) => gl.bindAttribLocation(p, index, attribute));
    gl.linkProgram(p);
    gl.deleteShader(vs); gl.deleteShader(fs);
    if (!gl.getProgramParameter(p, gl.LINK_STATUS) && !gl.isContextLost()) throw new Error('TauGraphGL: the ' + name + ' program did not link: ' + gl.getProgramInfoLog(p));
    const where = {};
    uniforms.forEach(uniform => { where[uniform] = gl.getUniformLocation(p, uniform); });
    return { program: p, uniforms: where, attributes };
  }

  // A static buffer of floats, and the layout of its attributes: [name, size] in order, all floats, interleaved.
  // divisor 1 makes them per instance.
  function vertexArray(gl, prog, data, layout, divisor, extra) {
    const vao = gl.createVertexArray();
    gl.bindVertexArray(vao);
    const buffer = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
    gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW);
    const stride = layout.reduce((total, [, size]) => total + size, 0) * 4;
    let offset = 0;
    layout.forEach(([name, size]) => {
      const location = prog.attributes.indexOf(name);
      if (location < 0) throw new Error('TauGraphGL: no attribute ' + name);
      gl.enableVertexAttribArray(location);
      gl.vertexAttribPointer(location, size, gl.FLOAT, false, stride, offset);
      gl.vertexAttribDivisor(location, divisor || 0);
      offset += size * 4;
    });
    const buffers = [buffer];
    // More attributes in the same vertex array (the instanced quad's corners), their buffers kept with it.
    if (extra) extra(buffers);
    gl.bindVertexArray(null);
    return { vao, buffers };
  }

  // The unit quad every instanced mark is drawn on: two triangles, corners at -1 and 1.
  const QUAD = new Float32Array([-1, -1, 1, -1, 1, 1, -1, -1, 1, 1, -1, 1]);
  function addQuad(gl, prog, name, into) {
    const buffer = gl.createBuffer(), location = prog.attributes.indexOf(name);
    gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
    gl.bufferData(gl.ARRAY_BUFFER, QUAD, gl.STATIC_DRAW);
    gl.enableVertexAttribArray(location);
    gl.vertexAttribPointer(location, 2, gl.FLOAT, false, 0, 0);
    gl.vertexAttribDivisor(location, 0);
    into.push(buffer);
  }

  // A float texture read with texelFetch (no filtering): small tables the shaders index, such as each galaxy's colours.
  function tableTexture(gl, width, height, data) {
    const texture = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, texture);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.NEAREST);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.NEAREST);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA32F, Math.max(1, width), Math.max(1, height), 0, gl.RGBA, gl.FLOAT, data);
    return texture;
  }

  // A double split into two floats whose sum is the double to about 48 bits: the shaders subtract the camera
  // from each part separately, so a point at zone 10 seen at scale 900 keeps sub-pixel precision.
  const high = value => Math.fround(value);
  const low = value => value - Math.fround(value);

  // Frames on demand: request() asks for one animation frame however often it is called before that frame comes;
  // the frame calls draw() only if something asked since the last draw. Nothing runs while nothing changes.
  // Two kinds of request: 'map' (the default: every change of the map, its camera, state, hover,
  // size, names, links, card) asks for the map part and the top part; 'top' (the open pull requests' stars) the top
  // part only. The frame's draw is told 'map' if a map request is pending, else 'top'; a top-only frame never clears a
  // pending map request, so one that comes while a top frame is queued is drawn in that same callback.
  class FrameLoop {
    constructor(draw) { this.draw = draw; this.handle = 0; this.map = false; this.top = false; this.stopped = false; }
    request(kind) {
      if (kind === 'top') this.top = true; else { this.map = true; this.top = true; }
      if (this.handle || this.stopped) return;
      this.handle = requestAnimationFrame(() => { this.handle = 0; if ((this.map || this.top) && !this.stopped) this.draw(this.map ? 'map' : 'top'); });
    }
    get pending() { return !!this.handle; }
    get dirty() { return this.map || this.top; }
    // A draw made outside the loop (a resize, a test calling render()) satisfies the frame already asked for; a top-only
    // draw (map false) leaves a map request standing.
    drawn(map) { if (map !== false) this.map = false; this.top = false; }
    stop() { this.stopped = true; if (this.handle) cancelAnimationFrame(this.handle); this.handle = 0; this.map = this.top = false; }
    start() { this.stopped = false; }
  }

  // The map's layers drawn into a texture only when they change: one RGBA8 texture of the drawing
  // buffer's size (NEAREST, CLAMP_TO_EDGE) and its framebuffer. Every mark is antialiased by coverage in its shader and
  // the context has no multisampling, so the map drawn here with the same viewport, blending and clear is the same
  // bytes as drawn into the canvas; each frame copies it 1:1 (copy). ensure(width, height): true when it was made
  // (again), its content then undefined.
  function mapTarget(gl) {
    let texture = null, fbo = null, width = 0, height = 0;
    return {
      ensure(w, h) {
        if (texture && w === width && h === height) return false;
        this.release();
        texture = gl.createTexture();
        gl.bindTexture(gl.TEXTURE_2D, texture);
        [gl.TEXTURE_MIN_FILTER, gl.TEXTURE_MAG_FILTER].forEach(p => gl.texParameteri(gl.TEXTURE_2D, p, gl.NEAREST));
        [gl.TEXTURE_WRAP_S, gl.TEXTURE_WRAP_T].forEach(p => gl.texParameteri(gl.TEXTURE_2D, p, gl.CLAMP_TO_EDGE));
        gl.texStorage2D(gl.TEXTURE_2D, 1, gl.RGBA8, w, h);
        fbo = gl.createFramebuffer();
        gl.bindFramebuffer(gl.FRAMEBUFFER, fbo);
        gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, texture, 0);
        gl.bindFramebuffer(gl.FRAMEBUFFER, null);
        width = w; height = h;
        return true;
      },
      get fbo() { return fbo; }, get texture() { return texture; }, get width() { return width; }, get height() { return height; },
      get bytes() { return width * height * 4; },
      release() { if (fbo) gl.deleteFramebuffer(fbo); if (texture) gl.deleteTexture(texture); fbo = texture = null; width = height = 0; }
    };
  }
  // The copy of the map texture onto the canvas, 1:1: a full-screen triangle whose fragment shader takes the texel under
  // it (texelFetch, blending off), on every platform. blitFramebuffer (same rectangle, NEAREST) is exact too, but only
  // a check's option now: on Chrome over ANGLE/Direct3D 11 (Windows, RTX 2070 Super) the blit onto the canvas copied
  // nothing on the top-only frames, with no error, so the frame showed only the stars and names on black. how: 'quad'
  // (or nothing), 'blit', or 'linear' (a control: the quad sampling with LINEAR filtering half a texel off). Returns
  // the method used ('refused' where the blit was asked for and the driver refused it: nothing copied).
  function mapCopy(gl) {
    const prog = program(gl, 'map copy', `#version 300 es
in vec2 a_pos;
void main() { gl_Position = vec4(a_pos, 0., 1.); }`, `#version 300 es
precision highp float;
uniform highp sampler2D u_map;
uniform vec2 u_size;
uniform float u_linear;
out vec4 colour;
void main() { colour = u_linear > .5 ? texture(u_map, (gl_FragCoord.xy + .5) / u_size) : texelFetch(u_map, ivec2(gl_FragCoord.xy), 0); }`, ['a_pos'], ['u_map', 'u_size', 'u_linear']);
    const vao = gl.createVertexArray(), buffer = gl.createBuffer();
    gl.bindVertexArray(vao); gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
    gl.bindVertexArray(null);
    let refused = false, tried = false;
    return {
      copy(target, how) {
        const w = target.width, h = target.height;
        if (how === 'blit' && !refused) {
          // Before the first blit, errors left by earlier calls are drained, so that the one read after it is the blit's
          // own (an earlier error is not taken for a refusal, nor does it hide one). At most a few: one per flag.
          if (!tried) for (let n = 0; n < 8 && gl.getError() !== gl.NO_ERROR; n++) { /* drained */ }
          gl.bindFramebuffer(gl.READ_FRAMEBUFFER, target.fbo); gl.bindFramebuffer(gl.DRAW_FRAMEBUFFER, null);
          gl.blitFramebuffer(0, 0, w, h, 0, 0, w, h, gl.COLOR_BUFFER_BIT, gl.NEAREST);
          // A driver that refuses the blit says so once (INVALID_OPERATION).
          if (!tried) { tried = true; if (gl.getError() === gl.INVALID_OPERATION) refused = true; }
          gl.bindFramebuffer(gl.READ_FRAMEBUFFER, null); return refused ? 'refused' : 'blit';
        }
        if (how === 'blit') return 'refused';
        gl.bindFramebuffer(gl.FRAMEBUFFER, null);
        const linear = how === 'linear';
        gl.disable(gl.BLEND);
        gl.useProgram(prog.program);
        gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, target.texture);
        if (linear) [gl.TEXTURE_MIN_FILTER, gl.TEXTURE_MAG_FILTER].forEach(p => gl.texParameteri(gl.TEXTURE_2D, p, gl.LINEAR));
        gl.uniform1i(prog.uniforms.u_map, 0); gl.uniform2f(prog.uniforms.u_size, w, h); gl.uniform1f(prog.uniforms.u_linear, linear ? 1 : 0);
        gl.bindVertexArray(vao); gl.drawArrays(gl.TRIANGLES, 0, 3); gl.bindVertexArray(null);
        if (linear) [gl.TEXTURE_MIN_FILTER, gl.TEXTURE_MAG_FILTER].forEach(p => gl.texParameteri(gl.TEXTURE_2D, p, gl.NEAREST));
        gl.enable(gl.BLEND);
        return 'quad';
      },
      destroy() { gl.deleteVertexArray(vao); gl.deleteBuffer(buffer); gl.deleteProgram(prog.program); }
    };
  }

  // The camera every vertex shader uses. u_camHi + u_camLo is the map point at the chart's centre, in two parts; a
  // position in two parts minus it, part by part, is small and exact near the view whatever the scale, and only then
  // multiplied by the scale. Screen positions are CSS pixels of the chart (this.width by this.height, top-left 0, 0);
  // u_px is device pixels per CSS pixel (the drawing buffer over the chart's size).
  const CAMERA_GLSL = `
uniform vec2 u_camHi;
uniform vec2 u_camLo;
uniform float u_k;
uniform vec2 u_view;
uniform vec2 u_px;
vec2 toScreen(vec4 pos) { return ((pos.xy - u_camHi) + (pos.zw - u_camLo)) * u_k + u_view * .5; }
vec4 toClip(vec2 screen) { return vec4(screen.x / u_view.x * 2. - 1., 1. - screen.y / u_view.y * 2., 0., 1.); }
float devicePx() { return .5 * (u_px.x + u_px.y); }
`;
  const CAMERA_UNIFORMS = ['u_camHi', 'u_camLo', 'u_k', 'u_view', 'u_px'];
  // The camera of one frame (frameCamera in graph-gl.js) given to a program.
  function setCamera(gl, prog, frame) {
    const u = prog.uniforms;
    gl.uniform2f(u.u_camHi, frame.camHi[0], frame.camHi[1]); gl.uniform2f(u.u_camLo, frame.camLo[0], frame.camLo[1]);
    gl.uniform1f(u.u_k, frame.k); gl.uniform2f(u.u_view, frame.width, frame.height); gl.uniform2f(u.u_px, frame.px[0], frame.px[1]);
  }
  // Coverage helpers for fragment shaders, in device pixels: a box filter across an edge (inside distance d), across a
  // stroke of width w centred at distance d, and a disc of radius r at distance d. A disc keeps its area exactly: a
  // ramp one pixel wide centred at radius e covers π(e² + 1/12), so the ramp sits at √(e² − 1/12); a disc under a
  // pixel is spread over at least one (e = .75), its strength reduced to match. Specks of a pixel or two are then as
  // bright in sum as they should be (the SVG renderer's come out within about 10% of that, its caps being polygons).
  const COVERAGE_GLSL = `
float edgeCover(float d) { return clamp(d + .5, 0., 1.); }
float strokeCover(float d, float w) { return clamp(min(d + w * .5, .5) - max(d - w * .5, -.5), 0., 1.); }
float discCover(float d, float r) { float e = max(r, .75); return clamp(sqrt(e * e - 1. / 12.) - d + .5, 0., 1.) * (r * r) / (e * e); }
`;


  window.TauGL = { createContext, program, vertexArray, addQuad, tableTexture, high, low, FrameLoop, mapTarget, mapCopy, CAMERA_GLSL, CAMERA_UNIFORMS, COVERAGE_GLSL, setCamera };
})();
