package com.tradebot0.nativeapp.ui

/** The programs for the graphics chip, the same as in picture.js and chart.js of the Windows version. Lengths are in dp; sharp says how many pixels one has. */
object Shaders {
    /** What all of them can use: gradients, round rectangles, waves, the path of light on the water and the chart that lies on it. */
    const val HEAD = """#version 300 es
  precision highp float; precision highp int; precision highp sampler2D; uniform vec2 size; uniform float sharp; out vec4 color;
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
  vec3 grain() { return vec3((fract(sin(dot(gl_FragCoord.xy, vec2(12.9898, 78.233))) * 43758.5453) + fract(sin(dot(gl_FragCoord.xy, vec2(39.346, 11.135))) * 24634.6345) - 1.) / 255.); }
"""

    /** The whole picture as one triangle. */
    const val WHOLE = """#version 300 es
  void main() { gl_Position = vec4(gl_VertexID == 1 ? 3 : -1, gl_VertexID == 2 ? 3 : -1, 0, 1); }
"""

    /** Rectangles with round corners (kind 0), dashed ones (1), and soft lights (3). more: radius and kind. */
    const val BOX_AT = """#version 300 es
  precision highp float;
  layout(location = 0) in vec4 box; layout(location = 1) in vec4 tint; layout(location = 2) in vec4 more;
  uniform vec2 size; out vec2 at; flat out vec4 ink, form;
  void main() {
    vec2 half_ = box.zw / 2.; at = (vec2(gl_VertexID & 1, gl_VertexID >> 1) * 2. - 1.) * (half_ + 1.);
    ink = tint; form = vec4(half_, more.xy);
    gl_Position = vec4(((box.xy + half_ + at) / size * 2. - 1.) * vec2(1, -1), 0, 1);
  }
"""

    /** See BOX_AT. */
    const val BOX = """in vec2 at; flat in vec4 ink, form; 
  void main() {
    vec2 p = at + form.xy; float a = cover(-outside(at, form.xy, form.z));
    if (form.w == 1.) a *= step(mod(p.x, 12.), 7.);
    if (form.w == 3.) { vec2 q = at / form.xy; a = max(0., exp(-dot(q, q) * 4.5) - .011); }
    color = vec4(ink.rgb, form.w == 3. ? .35 : 1.) * ink.a * a;
  }
"""

    /** A pane: a slab of glass with a round rim. The rim bends what is behind it, the middle is lightly frosted, the edge catches the sun, and a soft shadow lies below. lens: corner radius, width of the rim, thickness, frost. */
    const val PANE_AT = """#version 300 es
  precision highp float;
  layout(location = 0) in vec4 box; layout(location = 1) in vec4 tint; layout(location = 2) in vec4 more; layout(location = 3) in float share;
  uniform vec2 size; out vec2 at; flat out vec4 ink, lens; flat out vec2 half_; flat out float shown;
  void main() {
    half_ = box.zw / 2.; at = (vec2(gl_VertexID & 1, gl_VertexID >> 1) * 2. - 1.) * (half_ + 44.);
    ink = tint; lens = more; shown = share;
    gl_Position = vec4(((box.xy + half_ + at) / size * 2. - 1.) * vec2(1, -1), 0, 1);
  }
"""

    /** See PANE_AT. */
    const val PANE = """uniform sampler2D scene; in vec2 at; flat in vec4 ink, lens; flat in vec2 half_; flat in float shown;
  uniform vec2 glare; uniform vec3 gild; // where the sun stands, and its colour
  const float BEND = .62; // how much of the bending of real glass there is
  /* How far aside a ray ends behind the rim, bent as glass bends it (Snell, 1.5). depth: from the edge
  * inward. The rim is as wide as bezel and passes into the flat middle there. */
  float bent(float depth, float bezel) {
    float s = 1. - clamp(depth / bezel, 0., 1.), s3 = s * s * s, rise = pow(max(1. - s3 * s, 1e-4), .25), tilt = lens.z / bezel * s3 / (rise * rise * rise);
    float after = tilt / sqrt(2.25 + 1.25 * tilt * tilt);
    return (rise + .5) * lens.z * (tilt - after) / (1. + tilt * after);
  }
  /* One step of the scene's mip chain, smoothed so that its coarse pixels cannot be seen */
  vec3 coarse(vec2 uv, float step_) {
    vec2 n = max(floor(size * sharp / exp2(step_)), 1.), p = uv * n - .5, f = fract(p); p -= f;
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
    /* The rim is frosted like the middle and only bends more and more toward the edge, so nothing in it begins or ends all
     * at once. Near the edge it is a little clearer, but never so clear that single lines of the chart could be made out:
     * squeezed together they are hard corners. What is squeezed most is smoothed most. Red is bent a little less than blue. */
    float blur = max(0., log2(lens.w * sharp / .645)); vec3 glass = vec3(0);
    if (s < .3) glass = frosted(uv - out_ * bent(depth, bezel) * BEND * vec2(1, -1) / size, blur);
    if (s > 0.) {
      float push = bent(depth, bezel) * BEND, squeezed = abs(bent(depth - .5, bezel) - bent(depth + .5, bezel)) * BEND;
      float step_ = max(mix(blur, max(blur - 1.2, min(blur, 2.7)), smoothstep(0., 1., s)), min(blur, log2(1. + squeezed * sharp * 1.6)));
      vec2 way = out_ * push * vec2(1, -1) / size;
      vec3 less = soft(uv - way * .975, step_), more = soft(uv - way * 1.025, step_);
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
  }
"""

    /** A wave that runs outward and bends the whole picture on its way. wave: centre, radius, height. */
    const val WAVE = """uniform sampler2D scene; uniform vec4 wave; uniform vec2 shake;
  void main() {
    vec2 q = here() - wave.xy; float d = length(q), wide = 60. + wave.z * .12, rise = exp(-pow((d - wave.z) / wide, 2.)) * sin((d - wave.z) / wide * 2.4);
    vec2 aside = (q / max(d, 1.) * rise * wave.w + shake) * vec2(1, -1) / size, uv = gl_FragCoord.xy / (size * sharp) - aside;
    color = vec4(textureLod(scene, uv, 0.).rgb + abs(rise) * wave.w * .004, 1);
  }
"""

    /** The sky behind the chart, the last 24 hours as mountains, the sun at the newest price and the water below the candles. table: heights of the far and the near ridge, the water, and the slow and the fast average. grid: first line, distance of the lines, where the candles end, and top of the colours of the water. lamp: radius of the sun, how much of it is there, and the time for the waves. */
    const val ARENA = """uniform float share;
uniform vec4 wash[4], water[4], glow[4], beams[4], sun /* place, reach, light */, grid; uniform vec3 lamp; uniform float averages, scale; uniform sampler2D table;
float high(int x, int row) { return texelFetch(table, ivec2(clamp(x, 0, textureSize(table, 0).x - 1), row), 0).r; }
/* How far this point lies below a curve, straight across it */
float below(float y, int row) {
  int x = int(gl_FragCoord.x); float h = high(x, row), slope = min(abs(high(x + 1, row) - h), abs(h - high(x - 1, row))) * sharp;
  return (y - h) / sqrt(1. + slope * slope);
}
void main() {
  vec2 p = here(); float y = p.y / size.y;
  vec3 c = screen(ramp(y, wash, vec4(0, .4, .68, 1)).rgb, ramp(distance(p, sun.xy) / sun.z, glow, vec4(0, .27, 1, 2)).rgb * sun.w);
  c = mix(c, vec3(.063, .118, .173), y < .1375 ? mix(.62, .46, y / .1375) : max(0., mix(.46, 0., (y - .1375) / .1125)));
  c = mix(mix(c, vec3(.094, .18, .243), .26 * cover(below(p.y, 0))), vec3(.094, .18, .243), .2 * cover(below(p.y, 1)));
  float aside = (p.x - sun.x) / lamp.x;
  if (lamp.y > 0.) {
    vec2 q = vec2(aside, (p.y - sun.y) / lamp.x + .62 * lamp.y) / max(lamp.y, .01); float d = length(q);
    c = screen(c, beams[2].rgb * lamp.y * .75 / (1. + d * d / 7.)); c = screen(c, beams[1].rgb * lamp.y * exp(-max(d - .9, 0.) * 1.4));
    c = mix(c, mix(beams[1].rgb, beams[0].rgb, .4 + .6 * sqrt(max(0., 1. - d * d))), smoothstep(1.02, .955, d));
  }
  if (p.y > grid.w && p.y < grid.x + 1.) c = mix(c, vec3(1), .13 * scale * cover(.5 - abs(fract((grid.x + .5 - p.y) / grid.y + .5) - .5) * grid.y));
  vec4 w = ramp((p.y - grid.w) / (size.y - grid.w), water, vec4(0, .5, 1, 2));
  float wet = below(p.y, 2), near = clamp((p.y - sun.y) / (size.y - sun.y), 0., 1.);
  if (wet > -1. && lamp.y > 0. && abs(aside) < 14.) {
    float far = 1. / (near + .11);
    vec2 slope = waves(vec2(aside * far * 1.5, far * 24.), lamp.z) * smoothstep(0., .04, near);
    w.rgb = shine(w.rgb, aside, near, slope, beams[0].rgb, beams[1].rgb, lamp.y * .22);
    w.rgb = candles(w.rgb, aside, near, (size.y - sun.y) / lamp.x, lamp.x, slope, beams[0].rgb, beams[1].rgb);
  }
  c = mix(c, w.rgb, mix(w.a, 1., lamp.y) * cover(wet));
  if (p.x > grid.z) c = mix(c, vec3(1), .7 * sun.w * cover(.75 - abs(p.y - sun.y)));
  c = mix(c, vec3(.663, .831, 1), averages * cover(.8 - abs(below(p.y, 3))));
  c = mix(c, vec3(1, .914, .659), averages * cover(.8 - abs(below(p.y, 4))));
  color = vec4(c + grain(), 1) * share;
}
"""

    /** Sky, sea and sun: the way in. */
    const val DAWN = """uniform float share;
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
}
"""
}
