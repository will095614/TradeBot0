/* The picture behind the page: sky, chart and glass on one canvas, drawn by the graphics card.
 *
 * Layers draw backdrops and boxes. The result is blurred once, for all panes together, and each
 * pane then bends and frosts what lies behind it. So glass costs the same whether there is one
 * pane or thirteen, and nothing at all while the picture stays the same.
 * Without a graphics card the same layers are drawn in flat colours. */
'use strict';

/* '#RRGGBB' or '#RRGGBBAA' as numbers from 0 to 1, and a colour on the way from one to another */
const inks = new Map();
function rgba(hex) { if (!inks.has(hex)) inks.set(hex, [1, 3, 5, 7].map((i) => parseInt(hex.slice(i, i + 2) || 'ff', 16) / 255)); return inks.get(hex); }
const blend = (a, b, share) => rgba(a).map((v, i) => v + (rgba(b)[i] - v) * share);
const css = ([r, g, b, a], share = 1) => `rgba(${[r, g, b].map((v) => Math.round(v * 255))},${a * share})`;

const picture = (() => {
  const HEAD = `#version 300 es
    precision highp float; uniform vec2 size; uniform float sharp; out vec4 color;
    vec2 here() { return vec2(gl_FragCoord.x, size.y * sharp - gl_FragCoord.y) / sharp; }
    vec4 ramp(float t, vec4 c[4], vec4 at) { vec4 v = c[0]; for (int i = 1; i < 4; i++) v = mix(v, c[i], clamp((t - at[i - 1]) / (at[i] - at[i - 1]), 0., 1.)); return v; }
    vec3 screen(vec3 a, vec3 b) { return 1. - (1. - a) * (1. - b); }
    float cover(float inside) { return clamp(inside * sharp + .5, 0., 1.); }
    float outside(vec2 p, vec2 half_, float r) { vec2 q = abs(p) - half_ + r; return min(max(q.x, q.y), 0.) + length(max(q, 0.)) - r; }
    /* Slope of the water: many waves, each bending the next ones a little */
    vec2 waves(vec2 p, float time) {
      vec2 slope = vec2(0); float turn = .35, often = 1., tall = 1., all = 0.;
      for (int i = 0; i < 10; i++) {
        vec2 way = vec2(sin(turn) * .8, cos(turn)); float x = dot(way, p) * often + time * sqrt(often) * 1.2, rise = exp(sin(x) - 1.), dx = -rise * cos(x);
        slope += way * dx * tall; p += way * dx * tall * .14; all += tall; tall *= .84; often *= 1.32; turn += 2.399;
      }
      return slope / all;
    }
    /* The path of light on the water: brightest where a wave stands just right to show the sun itself.
     * aside: distance from the sun in radii, near: 0 at the horizon and 1 at the viewer */
    vec3 shine(vec3 w, float aside, float near, vec2 slope, vec3 core, vec3 gold, float strong) {
      float wide = 1.1 + near * 4.2, path = exp(-aside * aside / (wide * wide)), miss = length(vec2(aside / wide * .8 + slope.x * 3.2, slope.y * 3.2 + near * .85));
      float spark = smoothstep(1. - near * .16, .16, miss) * smoothstep(0., .3, path);
      w = mix(w, gold, path * mix(.36, .12, near) * strong);
      return mix(w, mix(gold, core, spark * (1. - near * .45)), spark * mix(1., .8, near) * strong);
    }
    /* On that path lies a chart: its time runs from the horizon to the viewer and its price sideways,
     * so every candle is a bar of light that floats on the waves. deep: height of the sea in radii of
     * the sun, r: that radius. day: open, close, high and low from -1 to 1. trail: how many of the
     * candles shine, how much of them shows, and the time. */
    uniform sampler2D day; uniform vec3 trail;
    vec3 candles(vec3 w, float aside, float near, float deep, float r, vec2 slope, vec3 core, vec3 gold) {
      if (trail.y <= 0.) return w;
      float many = float(textureSize(day, 0).x), at = floor(pow(near, .54) * many);
      vec2 p = vec2(aside, near * deep) + slope * vec2(1.1, .5) * (.05 + near * .75);
      for (float i = max(0., at - 1.); i <= min(many - 1., at + 1.); i++) {
        int k = int(i); float mid = pow((i + .6) / many, 1.85), wide = .8 + mid * 3.3, thick = .014 + mid * .085, lit = trail.y * mix(.1, 1., smoothstep(0., 1.5, trail.x * (many + 1.5) - i));
        float open = texelFetch(day, ivec2(k, 0), 0).r * wide, close = texelFetch(day, ivec2(k, 1), 0).r * wide, high = texelFetch(day, ivec2(k, 2), 0).r * wide, low = texelFetch(day, ivec2(k, 3), 0).r * wide;
        vec2 q = p - vec2(sin(trail.z * .5 + i * 1.3) * .03 * wide, mid * deep + sin(trail.z * 1.1 + i * 2.1) * thick * .7);
        float e = r * min(outside(q - vec2((open + close) / 2., 0), vec2(max(abs(close - open) / 2., thick * 1.4), thick), thick * .7), outside(q - vec2((high + low) / 2., 0), vec2((high - low) / 2., max(thick * .15, .45 / r)), .4 / r));
        /* Bright in the middle and coloured at the edge, like something that glows */
        vec3 tone = mix(gold, close > open ? vec3(.42, .93, .76) : vec3(1, .58, .44), .62); lit *= .84 + .16 * sin(trail.z * 2.3 + i * 4.7);
        vec3 ink = mix(tone, core, .25 + .6 * smoothstep(0., .8, -e / (r * thick))) * (1. + slope.y * .25);
        w = mix(screen(w, tone * lit * (.55 * exp(-max(e, 0.) / (r * (thick + .03)) * 1.5) + .2 * exp(-max(e, 0.) / (r * (thick + .14))))), ink, lit * .96 * cover(-e));
      }
      return w;
    }
    /* Less than one step of grey, so that wide gradients show no stripes */
    vec3 grain() { return vec3((fract(sin(dot(gl_FragCoord.xy, vec2(12.9898, 78.233))) * 43758.5453) + fract(sin(dot(gl_FragCoord.xy, vec2(39.346, 11.135))) * 24634.6345) - 1.) / 255.); }`;
  const WHOLE = `#version 300 es
    void main() { gl_Position = vec4(gl_VertexID == 1 ? 3 : -1, gl_VertexID == 2 ? 3 : -1, 0, 1); }`;

  /* Rectangles with round corners, dashed ones, words, and soft lights. more: radius, kind, place on the sheet of words */
  const BOX = [`#version 300 es
    layout(location = 0) in vec4 box; layout(location = 1) in vec4 tint; layout(location = 2) in vec4 more;
    uniform vec2 size; out vec2 at; flat out vec4 ink, form; flat out vec2 from;
    void main() {
      vec2 half_ = box.zw / 2.; at = (vec2(gl_VertexID & 1, gl_VertexID >> 1) * 2. - 1.) * (half_ + 1.);
      ink = tint; form = vec4(half_, more.xy); from = more.zw;
      gl_Position = vec4(((box.xy + half_ + at) / size * 2. - 1.) * vec2(1, -1), 0, 1);
    }`, `uniform sampler2D sheet; in vec2 at; flat in vec4 ink, form; flat in vec2 from;
    void main() {
      vec2 p = at + form.xy; float a = cover(-outside(at, form.xy, form.z));
      if (form.w == 1.) a *= step(mod(p.x, 12.), 7.);
      if (form.w == 2.) a = all(lessThan(abs(at), form.xy)) ? texelFetch(sheet, ivec2(from + p * sharp), 0).r : 0.;
      if (form.w == 3.) { vec2 q = at / form.xy; a = max(0., exp(-dot(q, q) * 4.5) - .011); }
      color = vec4(ink.rgb, form.w == 3. ? .35 : 1.) * ink.a * a;
    }`];

  /* A pane: a slab of glass with a round rim. The rim bends what is behind it, the middle is lightly
   * frosted, the edge catches the sun, and a soft shadow lies below. lens: corner radius, width of
   * the rim, thickness, frost. */
  const PANE = [`#version 300 es
    layout(location = 0) in vec4 box; layout(location = 1) in vec4 tint; layout(location = 2) in vec4 more; layout(location = 3) in float share;
    uniform vec2 size; out vec2 at; flat out vec4 ink, lens; flat out vec2 half_; flat out float shown;
    void main() {
      half_ = box.zw / 2.; at = (vec2(gl_VertexID & 1, gl_VertexID >> 1) * 2. - 1.) * (half_ + 44.);
      ink = tint; lens = more; shown = share;
      gl_Position = vec4(((box.xy + half_ + at) / size * 2. - 1.) * vec2(1, -1), 0, 1);
    }`, `uniform sampler2D scene; in vec2 at; flat in vec4 ink, lens; flat in vec2 half_; flat in float shown;
    uniform vec2 glare; uniform vec3 gild; // where the sun stands, and its colour
    /* How far aside a ray ends behind the rim, bent as glass bends it (Snell, 1.5). depth: from the edge
     * inward. The rim is as wide as bezel and passes into the flat middle there. */
    float bent(float depth, float bezel) {
      float s = 1. - clamp(depth / bezel, 0., 1.), s3 = s * s * s, rise = pow(max(1. - s3 * s, 1e-4), .25), tilt = lens.z / bezel * s3 / (rise * rise * rise);
      float after = tilt / sqrt(2.25 + 1.25 * tilt * tilt);
      return (rise + .5) * lens.z * (tilt - after) / (1. + tilt * after);
    }
    /* One step of the scene's mip chain, smoothed so that its coarse pixels cannot be seen */
    vec3 coarse(vec2 uv, float step_) {
      vec2 n = vec2(textureSize(scene, int(step_))), p = uv * n - .5, f = fract(p); p -= f;
      vec2 a = (1. - f) * (1. - f) * (1. - f), b = 4. + f * f * (3. * f - 6.), d = f * f * f, l = a + b, r = 6. - l;
      vec2 x = (p - .5 + b / l) / n, y = (p + 1.5 + d / r) / n;
      return (l.y * (l.x * textureLod(scene, x, step_).rgb + r.x * textureLod(scene, vec2(y.x, x.y), step_).rgb)
        + r.y * (l.x * textureLod(scene, vec2(x.x, y.y), step_).rgb + r.x * textureLod(scene, y, step_).rgb)) / 36.;
    }
    /* The scene as frosted glass shows it. step_ may lie between two steps. */
    vec3 frosted(vec2 uv, float step_) { float whole = floor(step_); return mix(coarse(uv, whole), coarse(uv, whole + 1.), step_ - whole); }
    /* Nearly the same with half the work, good enough where the glass bends */
    vec3 soft(vec2 uv, float step_) {
      vec2 t = .5 * exp2(step_) / (size * sharp), u = vec2(t.x, -t.y);
      return (textureLod(scene, uv + t, step_).rgb + textureLod(scene, uv - t, step_).rgb + textureLod(scene, uv + u, step_).rgb + textureLod(scene, uv - u, step_).rgb) * .25;
    }
    float under(vec2 p, vec2 h, float r, float soft) { return 1. - smoothstep(-soft, soft, outside(p, h, r)); }
    void main() {
      float d = outside(at, half_, lens.x), body = cover(-d);
      float shade = 1. - (1. - .62 * under(at - vec2(0, 22), half_ - 22., max(lens.x - 22., 1.), 41.)) * (1. - .16 * under(at - vec2(0, 2), half_, lens.x, 7.5));
      vec4 below = vec4(vec3(.008, .047, .078) * shade, shade);
      if (body == 0.) { color = below * shown; return; }
      vec2 q = max(abs(at) - half_ + lens.x, 0.);
      float far = length(q), depth = max(lens.x - far, 0.), bezel = min(lens.y, lens.x), s = 1. - min(depth / bezel, 1.);
      vec2 out_ = sign(at) * q / max(far, 1e-3), uv = gl_FragCoord.xy / (size * sharp);
      /* The rim bends more and more toward the edge and becomes clearer on the way, but never so clear that single lines of the
       * chart could be made out: squeezed together they are hard corners. What is squeezed most is smoothed most, and nothing
       * begins or ends all at once. Red is bent a little less than blue. */
      float blur = max(0., log2(lens.w * sharp / .645)); vec3 glass = vec3(0);
      if (s < .3) glass = frosted(uv - out_ * bent(depth, bezel) * vec2(1, -1) / size, blur);
      if (s > 0.) {
        float squeezed = abs(bent(depth - .5, bezel) - bent(depth + .5, bezel)), step_ = max(mix(blur, min(blur, 1.3), smoothstep(0., 1., s)), min(blur, log2(1. + squeezed * sharp * 1.6)));
        vec2 way = out_ * bent(depth, bezel) * vec2(1, -1) / size;
        vec3 less = soft(uv - way * .985, step_), more = soft(uv - way * 1.015, step_);
        glass = mix(glass, vec3(less.r, (less.g + more.g) * .5, more.b), smoothstep(0., .3, s));
      }
      glass = clamp(mix(vec3(dot(glass, vec3(.213, .715, .072))), glass, 1.25), 0., 1.);
      glass = mix(glass, ink.rgb, ink.a * (1. - .22 * s * s));
      /* The edge catches the light of the sun where it turns toward it, and again on the far side,
       * where the light leaves the glass. The nearer the sun, the brighter. */
      vec2 way = glare.xy - here(); float away = length(way), toward = dot(out_, way / max(away, 1.)), near = 1. / (1. + away * away / 230000.);
      float corner = min(1., 2.6 * abs(out_.x * out_.y) + .42), catch_ = (.2 + .95 * near) * (pow(max(toward, 0.), 1.6) + .5 * pow(max(-toward, 0.), 2.4)) + .34 * pow(max(-out_.y, 0.), 3.) + .1;
      float edge = exp(-pow((d + .85) / .78, 2.)), light = min(1., catch_ * mix(corner, 1., near)); // a soft line: a hard one shows the pixels
      glass *= 1. - .1 * exp(-pow((depth - 4.2) / 3.2, 2.));
      glass += gild * light * .2 * exp(-depth / 6.);
      glass = mix(glass, mix(vec3(1), gild, .25), light * edge);
      color = mix(below, vec4(glass + grain(), 1), body) * shown;
    }`];

  /* A wave that runs outward and bends the whole picture on its way. wave: centre, radius, height */
  const WAVE = `uniform sampler2D scene; uniform vec4 wave; uniform vec2 shake;
    void main() {
      vec2 q = here() - wave.xy; float d = length(q), wide = 60. + wave.z * .12, rise = exp(-pow((d - wave.z) / wide, 2.)) * sin((d - wave.z) / wide * 2.4);
      vec2 aside = (q / max(d, 1.) * rise * wave.w + shake) * vec2(1, -1) / size, uv = gl_FragCoord.xy / (size * sharp) - aside;
      color = vec4(textureLod(scene, uv, 0.).rgb + abs(rise) * wave.w * .004, 1);
    }`;

  const backs = {}, programs = new Map(), words = new Map(), panes = new Map();
  const WIDE = 1024, HIGH = 640, LINE = 40; // the sheet of words, in pixels of the screen
  const sheet = document.createElement('canvas'), writer = sheet.getContext('2d', { willReadFrequently: true });
  let canvas, gl, flat, W = 0, H = 0, sharp = 1, scene, frame, boxList, paneList;
  let layers = [], stale = false, moving = false, flows = false, drawn = 0, written = false, free = [0, 0], fonts = 'sans-serif';
  let boxes = new Float32Array(12 * 512), count = 0, above = -1; // the labels start at box number above
  let curves = {}, wave = null, glare = [0, 0], gild = [1, 1, 1];

  /* --- The graphics card --------------------------------------------------------- */

  /* The graphics card translates all programs at the same time, beside the page. Only the first use of one waits for it. */
  function program(name, vertex, fragment) {
    const p = gl.createProgram();
    for (const [kind, text] of [[gl.VERTEX_SHADER, vertex], [gl.FRAGMENT_SHADER, HEAD + fragment]]) { const s = gl.createShader(kind); gl.shaderSource(s, text); gl.compileShader(s); gl.attachShader(p, s); }
    gl.linkProgram(p); programs.set(name, { p });
  }
  function translated(name) {
    const { p } = programs.get(name), places = {};
    if (!gl.getProgramParameter(p, gl.LINK_STATUS) && !gl.isContextLost()) throw new Error(name + ': ' + gl.getProgramInfoLog(p) + gl.getAttachedShaders(p).map((s) => gl.getShaderInfoLog(s)).join());
    for (let i = gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS); i--;) { const u = gl.getActiveUniform(p, i); places[u.name.replace('[0]', '')] = [gl.getUniformLocation(p, u.name), u.type]; }
    programs.set(name, { p, places });
    return places;
  }
  function use(name, values) {
    const { p, places = translated(name) } = programs.get(name), all = { size: [W, H], sharp, scene: 0, table: 1, sheet: 2, day: 3, trail: [0, 0, 0], ...values };
    gl.useProgram(p);
    for (const key in places) {
      const [place, type] = places[key], kind = { [gl.FLOAT]: '1f', [gl.FLOAT_VEC2]: '2fv', [gl.FLOAT_VEC3]: '3fv', [gl.FLOAT_VEC4]: '4fv' }[type] || '1i';
      gl['uniform' + kind](place, all[key]);
    }
  }
  /* What describes the instances of one kind: so many numbers for each input of its program */
  function list(...sizes) {
    const state = gl.createVertexArray(), buffer = gl.createBuffer(), stride = sizes.reduce((a, b) => a + b) * 4;
    gl.bindVertexArray(state); gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
    sizes.reduce((from, n, i) => { gl.enableVertexAttribArray(i); gl.vertexAttribPointer(i, n, gl.FLOAT, false, stride, from); gl.vertexAttribDivisor(i, 1); return from + n * 4; }, 0);
    return (name, values, numbers) => {
      use(name, values); gl.bindVertexArray(state); gl.bindBuffer(gl.ARRAY_BUFFER, buffer); gl.bufferData(gl.ARRAY_BUFFER, numbers, gl.STREAM_DRAW);
      gl.drawArraysInstanced(gl.TRIANGLE_STRIP, 0, 4, numbers.length * 4 / stride);
    };
  }
  function texture(unit, small, large) {
    const t = gl.createTexture(), settings = [[gl.TEXTURE_MIN_FILTER, small], [gl.TEXTURE_MAG_FILTER, large], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]];
    gl.activeTexture(gl.TEXTURE0 + unit); gl.bindTexture(gl.TEXTURE_2D, t);
    settings.forEach(([name, v]) => gl.texParameteri(gl.TEXTURE_2D, name, v));
    return t;
  }
  function begin() {
    W = 0; curves = {}; written = true;
    program('box', ...BOX); program('pane', ...PANE); program('wave', WHOLE, WAVE);
    for (const name in backs) program(name, WHOLE, backs[name][0]);
    boxList = list(4, 4, 4); paneList = list(4, 4, 4, 1);
    scene = texture(0, gl.LINEAR_MIPMAP_LINEAR, gl.LINEAR); [1, 2, 3].forEach((unit) => texture(unit, gl.NEAREST, gl.NEAREST));
    frame = gl.createFramebuffer();
    gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, true);
    gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
  }
  function resize() {
    const next = [window.innerWidth, window.innerHeight, Math.min(2, window.devicePixelRatio || 1)];
    if (next.join() === [W, H, sharp].join()) return;
    [W, H, sharp] = next; forget();
    canvas.width = Math.round(W * sharp); canvas.height = Math.round(H * sharp);
    if (!gl) return;
    gl.activeTexture(gl.TEXTURE0); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, canvas.width, canvas.height, 0, gl.RGBA, gl.UNSIGNED_BYTE, null);
    gl.bindFramebuffer(gl.FRAMEBUFFER, frame); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, scene, 0);
    gl.viewport(0, 0, canvas.width, canvas.height);
  }

  /* --- What a layer draws with ------------------------------------------------------ */

  const pen = {
    get w() { return W; }, get h() { return H; }, get columns() { return canvas.width; },
    /* Seconds, for water that flows: whoever asks is drawn again and again while people watch */
    get time() { flows = !!gl; return performance.now() / 1000 % 5000; },
    /* A backdrop over everything drawn before. share: how much of it shows */
    back(name, values, share = 1) {
      flush(); above = -1;
      if (gl) { use(name, { ...values, share }); gl.drawArrays(gl.TRIANGLES, 0, 3); }
      else { flat.globalAlpha = share; backs[name][1](flat, values, curves); flat.globalAlpha = 1; }
    },
    /* Rows of numbers for a backdrop: 'table' or 'day' */
    curves(name, numbers, rows) {
      const wide = numbers.length / rows, known = curves[name] && curves[name].length === numbers.length;
      curves[name] = numbers;
      if (!gl) return;
      gl.activeTexture(name === 'table' ? gl.TEXTURE1 : gl.TEXTURE3);
      if (known) gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, wide, rows, gl.RED, gl.FLOAT, numbers);
      else gl.texImage2D(gl.TEXTURE_2D, 0, gl.R32F, wide, rows, 0, gl.RED, gl.FLOAT, numbers);
    },
    box(x, y, w, h_, color, alpha = 1, radius = 0, kind = 0, u = 0, v = 0) {
      if (count * 12 === boxes.length) { const more = new Float32Array(count * 24); more.set(boxes); boxes = more; }
      boxes.set([x, y, w, h_, color[0], color[1], color[2], color[3] * alpha, radius, kind, u, v], count++ * 12);
    },
    dashes: (x, y, w, h_, color, alpha) => pen.box(x, y, w, h_, color, alpha, 0, 1),
    /* A soft light around a point */
    light: (x, y, w, h_, color, alpha) => pen.box(x - w, y - h_, w * 2, h_ * 2, color, alpha, 0, 3),
    /* A wave runs through everything drawn so far: its centre, how far it is, its height, and a shake */
    wave(x, y, far, height, shake = [0, 0]) { wave = { wave: [x, y, far, height], shake }; },
    /* Where the sun stands and what colour it has: the edges of the glass catch it */
    sun(x, y, color) { glare = [x, y]; gild = color.slice(0, 3); },
    /* Whatever follows, from the first call on, lies on top of the glass */
    above() { if (above < 0) above = count; },
    width: (text, weight) => word(text, weight).w / sharp,
    write(text, x, y, color, alpha, weight) { const w = word(text, weight); pen.box(Math.round(x * sharp) / sharp, Math.round(y * sharp - LINE / 2) / sharp, w.w / sharp, LINE / sharp, color, alpha, 0, 2, w.x, w.y); }
  };
  /* Each word is written once, in white, on a sheet and copied from there */
  function word(text, weight) {
    const key = weight + text;
    if (!words.has(key)) {
      writer.font = `${weight} ${14 * sharp}px ${fonts}`;
      writer.wordSpacing = 1.3 * sharp + 'px'; writer.textBaseline = 'middle'; writer.fillStyle = '#fff';
      const w = Math.ceil(writer.measureText(text).width) + 1;
      if (free[0] + w > WIDE) free = [0, free[1] + LINE];
      writer.fillText(text, free[0], free[1] + LINE / 2 + 0.5 * sharp);
      words.set(key, { x: free[0], y: free[1], w }); free[0] += w + 1; written = true;
    }
    return words.get(key);
  }
  /* The words are in the fonts of the page */
  function forget() { fonts = getComputedStyle(document.body).fontFamily; words.clear(); free = [0, 0]; sheet.width = WIDE; sheet.height = HIGH; written = true; }

  function flush() {
    if (!count) return;
    const numbers = boxes.subarray(0, count * 12);
    count = 0;
    if (!gl) return flushFlat(numbers);
    if (written) { gl.activeTexture(gl.TEXTURE2); gl.texImage2D(gl.TEXTURE_2D, 0, gl.R8, gl.RED, gl.UNSIGNED_BYTE, sheet); written = false; }
    boxList('box', {}, numbers);
  }
  function flushFlat(numbers) {
    for (let i = 0; i < numbers.length; i += 12) {
      const [x, y, w, h_, r, g, b, a, radius, kind, u, v] = numbers.subarray(i, i + 12), color = css([r, g, b, a]);
      flat.fillStyle = color;
      if (kind === 2) { const [text] = [...words].find(([, at]) => at.x === u && at.y === v); flat.font = writer.font.replace(/[\d.]+px/, '14px').replace(/^\w+/, text.slice(0, 3)); flat.textBaseline = 'middle'; flat.fillText(text.slice(3), x, y + h_ / 2); }
      else if (kind === 3) { flat.globalAlpha = 0.3; flat.beginPath(); flat.ellipse(x + w / 2, y + h_ / 2, w / 4, h_ / 4, 0, 0, 7); flat.fill(); flat.globalAlpha = 1; }
      else if (kind === 1) for (let k = 0; k < w; k += 12) flat.fillRect(x + k, y, Math.min(7, w - k), h_);
      else { flat.beginPath(); flat.roundRect(x, y, w, h_, radius); flat.fill(); }
    }
  }

  /* --- Panes -------------------------------------------------------------------------- */

  /* Looks where the panes are and how much of each shows. While one comes, goes or glides, this
   * is asked again at every step. */
  function find(now) {
    let busy = false;
    for (const [el, p] of panes) {
      const seen = el.isConnected && el.offsetWidth > 0;
      if (seen) {
        const r = el.getBoundingClientRect(), gone = !!el.closest('.bye, .aside'), passed = Math.min(34, now - p.seen);
        if (r.width !== p.box[2]) p.radius = parseFloat(getComputedStyle(el).borderTopLeftRadius);
        p.box = [r.left, r.top, r.width, r.height]; p.seen = now;
        p.share = calm() ? +!gone : gone ? Math.max(0, p.share - passed / 200) : Math.min(1, p.share + passed / 280);
        busy = busy || p.share !== +!gone || el.getAnimations().some((a) => a.playState === 'running');
      }
      else { p.share = 0; if (!el.isConnected) panes.delete(el); }
      const is = p.box.map((v) => Math.round(v * 20)).join() + p.share; // rounded: what stands still is reported a hair elsewhere at times
      if (is !== p.is) { p.is = is; stale = true; }
    }
    return busy;
  }
  function drawPanes() {
    const shown = [...panes].filter(([, p]) => p.share > 0);
    /* A pane that stands on the picture moves with it, without asking the page */
    for (const [{ spot }, p] of shown) if (spot) [p.box[0], p.box[1]] = spot;
    if (gl) return shown.length && paneList('pane', { glare, gild }, new Float32Array(shown.flatMap(([el, p]) => [...p.box, ...el.glass.tint, p.radius, ...el.glass.lens, p.share])));
    for (const [el, p] of shown) {
      const [r, g, b, a] = el.glass.tint;
      flat.beginPath(); flat.roundRect(...p.box, p.radius); flat.fillStyle = css([r, g, b, Math.max(0.86, a)], p.share); flat.fill();
      flat.strokeStyle = `rgba(255,255,255,${0.3 * p.share})`; flat.stroke();
    }
  }

  /* --- One drawing ----------------------------------------------------------------------- */

  function draw() {
    stale = false;
    if (gl && gl.isContextLost()) return;
    resize();
    if (!canvas.width || !canvas.height) return;
    if (free[1] > HIGH * 0.7) forget();
    if (gl) gl.bindFramebuffer(gl.FRAMEBUFFER, frame); else flat.setTransform(sharp, 0, 0, sharp, 0, 0);
    wave = null;
    layers.forEach((layer) => layer(pen));
    const labels = above < 0 ? null : boxes.slice(above * 12, count * 12);
    if (labels) count = above;
    flush();
    if (gl) {
      const { width, height } = canvas;
      gl.activeTexture(gl.TEXTURE0); gl.generateMipmap(gl.TEXTURE_2D);
      gl.bindFramebuffer(gl.DRAW_FRAMEBUFFER, null);
      if (wave) { use('wave', wave); gl.drawArrays(gl.TRIANGLES, 0, 3); }
      else gl.blitFramebuffer(0, 0, width, height, 0, 0, width, height, gl.COLOR_BUFFER_BIT, gl.NEAREST);
      gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    }
    drawPanes();
    if (labels) { boxes.set(labels); count = labels.length / 12; flush(); }
  }

  return {
    /* A backdrop: a fragment shader (see HEAD for what it can use), and the same in flat colours */
    backdrop(name, shader, flat_) { backs[name] = ['uniform float share;' + shader, flat_]; },
    /* Draws these layers on this canvas from now on, the lowest first */
    show(el, ...list_) {
      canvas = el; layers = list_;
      sheet.hidden = true; document.body.append(sheet); // on the page, so that it writes figures of equal width as the page does
      gl = el.getContext('webgl2', { alpha: false, antialias: false, depth: false, failIfMajorPerformanceCaveat: true });
      if (gl) begin(); else flat = el.getContext('2d', { alpha: false });
      el.addEventListener('webglcontextlost', (e) => e.preventDefault());
      el.addEventListener('webglcontextrestored', () => { begin(); picture.refresh(); });
      picture.refresh();
    },
    add(el) { panes.set(el, { seen: 0, box: [0, 0, 0, 0], radius: 0, share: 0 }); },
    /* The glass of one pane is from now on that of another */
    pass(from, to) { const [a, b] = [panes.get(from), panes.get(to)]; if (a && b) { b.share = a.share; a.share = 0; } },
    /* Something in the picture changed: it is drawn anew at the next step of the clock */
    refresh() { stale = true; wake(); },
    /* The page changed, so panes may be somewhere else */
    look() { moving = true; wake(); },
    step(now) {
      const flowing = flows && !calm() && !elsewhere;
      if (moving) moving = find(now);
      if (stale || flowing && now - drawn > 20) { drawn = now; flows = false; draw(); }
      return moving || flowing;
    },
    /* Words have to be written again, for example once the font has arrived */
    forget() { forget(); picture.refresh(); }
  };
})();

/* --- Sky, sea and sun: the way in, and the setup window ------------------------------- */

/* The sun scatters its light in the air and mirrors itself in the waves: every point of the sea is
 * a place on real water, near or far, whose slope decides which part of the sky it shows. */
picture.backdrop('dawn', `
  uniform vec4 sky[4], light[4] /* disc, bloom, glow, haze */, deep, sun /* place, radius, how much of it is up */; uniform vec2 water /* horizon, time */;
  /* The sky at a point, with the light in it */
  vec3 air(vec2 p, float bloom) {
    vec2 q = (p - sun.xy) / sun.z; float d = length(q), high = max(0., (water.x - p.y) / sun.z);
    vec3 c = ramp(p.y / water.x, sky, vec4(0, .55, 1, 2)).rgb;
    c = mix(c, light[3].rgb, light[3].a * exp(-high * .34 - q.x * q.x / 190.));
    c = mix(c, light[2].rgb, light[2].a / (1. + d * d / 9.));
    c = mix(c, vec3(.047, .102, .149), .5 * max(0., 1. - p.y / (water.x * .72)));
    return screen(c, light[1].rgb * light[1].a * bloom * exp(-max(d - .9, 0.) * 1.5));
  }
  void main() {
    vec2 p = here(); float below = p.y - water.x;
    vec3 c = air(p, 1.);
    float d = distance(p, sun.xy) / sun.z, aside = (p.x - sun.x) / sun.z;
    c = mix(c, mix(light[1].rgb, light[0].rgb, .4 + .6 * sqrt(max(0., 1. - d * d))), smoothstep(1.02, .955, d));
    if (below > -1.) {
      float near = below / (size.y - water.x), far = 1. / (near + .11);
      vec2 slope = waves(vec2(aside * far * 1.5, far * 24.), water.y) * smoothstep(0., .04, near);
      /* The waves mirror the sky above the horizon, some a higher and some a lower part of it */
      vec2 mirrored = vec2(p.x + slope.x * sun.z * 6., water.x - abs(below * .7 + slope.y * sun.z * 5.));
      vec3 w = mix(mix(sky[2].rgb, deep.rgb, .5), deep.rgb, smoothstep(0., .45, near)) * (1. + slope.y * .55 * smoothstep(0., .3, near));
      w = mix(w, air(mirrored, .5), mix(.6, .2, smoothstep(0., .55, near)));
      w = shine(w, aside, near, slope, light[1].rgb, light[1].rgb, sun.w * .22);
      w = candles(w, aside, near, (size.y - water.x) / sun.z, sun.z, slope, light[0].rgb, light[1].rgb);
      c = mix(c, w, cover(below));
    }
    c = screen(c, light[1].rgb * .42 * exp(-abs(below) * .8) * (.2 + .8 * exp(-aside * aside / 50.)));
    color = vec4(c + grain(), 1) * share;
  }`, (c, v, { day }) => {
  const wide = window.innerWidth, high = window.innerHeight, [horizon] = v.water, part = (list_, i) => css(list_.slice(i * 4, i * 4 + 4)), wash = (from, to, colors) => stops(c.createLinearGradient(0, from, 0, to), colors);
  c.fillStyle = wash(0, horizon, { 0: part(v.sky, 0), 0.55: part(v.sky, 1), 1: part(v.sky, 2) }); c.fillRect(0, 0, wide, horizon);
  c.fillStyle = stops(c.createRadialGradient(v.sun[0], v.sun[1], 0, v.sun[0], v.sun[1], v.sun[2] * 9), { 0: part(v.light, 1), 1: css([...v.light.slice(8, 11), 0]) }); c.globalAlpha *= 0.6; c.fillRect(0, 0, wide, horizon); c.globalAlpha /= 0.6;
  c.fillStyle = part(v.light, 0); c.beginPath(); c.arc(v.sun[0], v.sun[1], v.sun[2], 0, 7); c.fill();
  c.fillStyle = wash(horizon, high, { 0: css(blendTo(v.sky.slice(8, 12), v.deep, 0.5)), 0.5: css(v.deep) }); c.fillRect(0, horizon, wide, high - horizon);
  const many = day.length / 4, [done, shown] = v.trail, [X, , r] = v.sun;
  for (let i = 0; i < many; i++) {
    const mid = ((i + 0.6) / many) ** 1.85, Y = horizon + mid * (high - horizon), across = (0.8 + mid * 3.3) * r, thick = (0.014 + mid * 0.085) * r, [open, close, top, low] = [0, 1, 2, 3].map((row) => X + day[row * many + i] * across);
    c.fillStyle = css(blend('#FFD9A8', close > open ? '#7CE7C3' : '#FFAB8C', 0.4), shown * (i < done * many ? 0.9 : 0.1));
    c.fillRect(low, Y - 0.6, top - low, 1.2); c.fillRect(Math.min(open, close), Y - thick, Math.max(2, Math.abs(close - open)), thick * 2);
  }
});
const blendTo = (a, b, part) => a.map((v, i) => v + (b[i] - v) * part);

/* The day of the chart on the water, always the same one: rows of open, close, high and low */
const DAY = (() => {
  let seed = 23, at = 0;
  const next = () => (seed = seed * 16807 % 2147483647) / 2147483647, count = 38, day = new Float32Array(count * 4);
  for (let i = 0; i < count; i++) {
    const open = at, step = (next() - 0.5) * 1.2 - at * 0.7; at = Math.max(-0.7, Math.min(0.7, open + Math.sign(step) * Math.max(0.2, Math.abs(step))));
    [open, at, Math.max(open, at) + 0.05 + next() * 0.24, Math.min(open, at) - 0.05 - next() * 0.24].forEach((v, row) => { day[row * count + i] = v; });
  }
  return day;
})();

/* The sun stands as high as the work is done: up runs from 0 to 1. cool turns daylight into the
 * dark look, and done says how much of the chart on the water shines, from the horizon on. sea:
 * height of the horizon, x: place of the sun, r: its radius, climb: how far it rises. */
function sunrise(pen, { sea, x, r, climb }, up, cool = 0, share = 1, done = 1) {
  const y = sea + r - up * (climb + r), night = Math.max(0.78 * (1 - up), cool), strong = 0.55 + 0.45 * up;
  const time = pen.time, risen = Math.max(0, Math.min(1, (sea + r - y) / (2 * r)));
  pen.curves('day', DAY, 4);
  pen.sun(x, y, blend('#FFD9A6', '#CFDDFB', cool));
  const colors = (part, ...pairs) => pairs.flatMap(([day, dark, a = 1]) => [...blend(day, dark, part).slice(0, 3), a]);
  pen.back('dawn', {
    sky: colors(night, ['#1E3750', '#142638'], ['#3E6280', '#24405A'], ['#7E93A6', '#46607A'], ['#7E93A6', '#46607A']), deep: colors(night, ['#155A6C', '#0F3242']),
    light: colors(cool, ['#FFF6E2', '#F7FAFF'], ['#FFBE7E', '#B4C8EE', 0.9 * strong], ['#E8875A', '#6A8CCB', 0.6 * strong], ['#EE9A7C', '#6C8AC0', 0.62 * strong]),
    sun: [x, y, r, risen], trail: [done, risen, time], water: [sea, time]
  }, share);
}
