/* The field's stars (graph.js, drawField): discs of a radius in map units, filled with their own
   opacity, drawn as instanced quads. One draw for all 64. */
(function () {
  'use strict';
  const { CAMERA_GLSL, CAMERA_UNIFORMS, COVERAGE_GLSL } = window.TauGL;

  const VERTEX = `#version 300 es
precision highp float;
${CAMERA_GLSL}
in vec2 a_corner;
in vec4 a_pos;
in float a_radius;
in vec4 a_color;
out vec2 v_local;
flat out float v_radius;
flat out vec4 v_color;
void main() {
  float s = devicePx(), r = a_radius * u_k;
  // The quad reaches the disc's edge and a pixel and a half of antialiasing beyond it (a tiny disc: at least a pixel).
  float reach = max(r, .75 / s) + 1.5 / s;
  v_local = a_corner * reach; v_radius = r; v_color = a_color;
  gl_Position = toClip(toScreen(a_pos) + v_local);
}`;

  const FRAGMENT = `#version 300 es
precision highp float;
${CAMERA_GLSL}
${COVERAGE_GLSL}
in vec2 v_local;
flat in float v_radius;
flat in vec4 v_color;
out vec4 colour;
void main() {
  float s = devicePx(), cover = discCover(length(v_local) * s, v_radius * s);
  if (cover <= 0.) discard;
  colour = v_color * cover;
}`;

  function create(gl) {
    const prog = TauGL.program(gl, 'field', VERTEX, FRAGMENT, ['a_corner', 'a_pos', 'a_radius', 'a_color'], CAMERA_UNIFORMS);
    let mesh = null, count = 0;
    return {
      upload(scene) {
        this.release();
        mesh = TauGL.vertexArray(gl, prog, scene.field, TauGLScene.FIELD_LAYOUT, 1, buffers => TauGL.addQuad(gl, prog, 'a_corner', buffers));
        count = scene.field.length / 9;
      },
      draw(frame) {
        if (!mesh || !count) return 0;
        gl.useProgram(prog.program); TauGL.setCamera(gl, prog, frame);
        gl.bindVertexArray(mesh.vao); gl.drawArraysInstanced(gl.TRIANGLES, 0, 6, count); gl.bindVertexArray(null);
        return 1;
      },
      release() { if (mesh) { gl.deleteVertexArray(mesh.vao); mesh.buffers.forEach(b => gl.deleteBuffer(b)); mesh = null; } },
      destroy() { this.release(); gl.deleteProgram(prog.program); }
    };
  }

  window.TauGLField = { create };
})();
