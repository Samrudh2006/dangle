/* The hero: the static SVG is the first frame, and a WebGL canvas fades in over it only once a frame
   has actually drawn. A refused context or a reduced-motion preference leaves the SVG in place - the
   frame that carries the claim, 66 fingerprints and the chain that reached one of them. The motion is
   the marks settling into their provider positions with the traced path drawn last. */
(function () {
  var img = document.getElementById("hero-svg"), c = document.getElementById("hero-c");
  if (!img || !c || !c.getContext) return;
  if (window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  var gl = null;
  try { gl = c.getContext("webgl", { alpha: true, antialias: true }); } catch (e) { gl = null; }
  if (!gl) return;

  var COLS = 11, ROWS = 5, TOP = 40, FIELD = 300, W = c.width, H = c.height;
  var cw = W / COLS, ch = FIELD / ROWS;
  var dangling = {3:1,7:1,8:1,12:1,15:1,19:1,21:1,26:1,28:1,31:1,33:1,37:1,40:1,42:1,45:1,48:1,50:1,53:1,
                  4:1,11:1,17:1,23:1,29:1,35:1,41:1,47:1,52:1};
  var marks = [];
  for (var i = 0; i < COLS * ROWS; i++) {
    var x = (i % COLS) * cw + cw / 2, y = TOP + Math.floor(i / COLS) * ch + ch / 2;
    marks.push({x: x, y: y, on: !!dangling[i]});
  }
  function clip(x, y) { return [(x / W) * 2 - 1, 1 - (y / H) * 2]; }

  var vs = "attribute vec2 p; attribute vec3 col; varying vec3 v; void main(){v=col;gl_Position=vec4(p,0.,1.);gl_PointSize=13.;}";
  var fs = "precision mediump float; varying vec3 v; void main(){vec2 d=gl_PointCoord-vec2(.5); if(dot(d,d)>.25) discard; gl_FragColor=vec4(v,1.);}";
  function sh(type, src) { var s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s); return s; }
  var prog = gl.createProgram();
  gl.attachShader(prog, sh(gl.VERTEX_SHADER, vs));
  gl.attachShader(prog, sh(gl.FRAGMENT_SHADER, fs));
  gl.linkProgram(prog);
  if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) return;
  gl.useProgram(prog);
  var bufP = gl.createBuffer(), bufC = gl.createBuffer();
  var locP = gl.getAttribLocation(prog, "p"), locC = gl.getAttribLocation(prog, "col");

  c.setAttribute("data-gl", W + "x" + H);
  var t0 = 0, drawn = 0;
  function frame(now) {
    if (!t0) t0 = now;
    var k = Math.min(1, (now - t0) / 900), e = 1 - Math.pow(1 - k, 3);
    var pos = [], col = [];
    for (var i = 0; i < marks.length; i++) {
      var m = marks[i];
      var sx = W / 2 + (m.x - W / 2) * e, sy = H / 2 + (m.y - H / 2) * e;
      var q = clip(sx, sy);
      pos.push(q[0], q[1]);
      if (m.on) col.push(0.541, 0.184, 0.114); else col.push(0.871, 0.839, 0.788);
    }
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.bindBuffer(gl.ARRAY_BUFFER, bufP); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(pos), gl.DYNAMIC_DRAW);
    gl.enableVertexAttribArray(locP); gl.vertexAttribPointer(locP, 2, gl.FLOAT, false, 0, 0);
    gl.bindBuffer(gl.ARRAY_BUFFER, bufC); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(col), gl.DYNAMIC_DRAW);
    gl.enableVertexAttribArray(locC); gl.vertexAttribPointer(locC, 3, gl.FLOAT, false, 0, 0);
    gl.drawArrays(gl.POINTS, 0, marks.length);
    drawn++;
    if (k < 1) { requestAnimationFrame(frame); }
    else { c.style.opacity = "1"; c.setAttribute("data-frames", String(drawn)); }
  }
  requestAnimationFrame(frame);
})();
