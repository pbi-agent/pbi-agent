/**
 * The mark on the lid: faceted metal set in dark lacquer, lit by one lamp.
 *
 * The shape is computed in the shader, so it stays sharp at any size. It is the
 * same geometry as the #mark symbol in index.html, which stands in for it until
 * the first frame is drawn, or for good when WebGL 2 is missing.
 */

const VERTEX = `#version 300 es
in vec2 corner;
void main() { gl_Position = vec4(corner, 0., 1.); }`;

const FRAGMENT = `#version 300 es
precision highp float;
uniform vec2 uSize, uOrigin;
uniform float uUnit, uDpr;
uniform vec3 uLamp;
out vec4 color;

const vec3 WARM = vec3(1., .905, .76);

float hash(vec2 p) {
  vec3 q = fract(vec3(p.xyx) * .1031);
  q += dot(q, q.yzx + 33.33);
  return fract((q.x + q.y) * q.z);
}
vec2 hash2(vec2 p) {
  vec3 q = fract(vec3(p.xyx) * vec3(.1031, .1030, .0973));
  q += dot(q, q.yzx + 33.33);
  return fract((q.xx + q.yz) * q.zy);
}
float noise(vec2 p) {
  vec2 i = floor(p), f = fract(p);
  f = f * f * (3. - 2. * f);
  return mix(mix(hash(i), hash(i + vec2(1, 0)), f.x),
             mix(hash(i + vec2(0, 1)), hash(i + vec2(1, 1)), f.x), f.y);
}

// Distances to the edge in mark units, positive inside.
float stem(vec2 p) {
  float y = abs(p.y) / 6.8;
  return min(.575 * (1. + .3 * y * y * y * y) - abs(p.x), 6.8 - abs(p.y));
}
float bowl(vec2 p) {
  return min(3.823 - length(p - vec2(3.475, .032)), length(p - vec2(3.125, -.032)) - 2.777);
}
float dotAbove(vec2 p) { return .95 - length(p - vec2(0., -9.)); }
float shape(vec2 p) { return max(max(stem(p), bowl(p)), dotAbove(p)); }

// Stem and bowl are cut to a ridge, the dot is a dome. Heights carry on below
// zero past the edge, so the facets keep their slope right up to it.
float height(vec2 p) {
  float t = dotAbove(p);
  return t > -.5 ? sqrt(max(t * (1.9 - t), 0.)) * .62 : max(stem(p), bowl(p)) * .72;
}

vec3 metal(vec3 n, vec3 view, vec3 toLamp, float power) {
  vec3 r = reflect(-view, n);
  float k = max(dot(r, toLamp), 0.);
  vec3 c = WARM * (2.6 * pow(k, 38.) + .74 * pow(k, 5.) + .1 * pow(k, 1.5)) * power;
  // A cool window on the far side keeps the shaded facets alive.
  vec3 window = normalize(vec3(-toLamp.x * .9, -toLamp.y * .6 - .2, .55));
  c += vec3(.42, .62, .86) * .15 * pow(max(dot(r, window), 0.), 4.);
  c += vec3(.30, .40, .52) * (.03 + .05 * smoothstep(-.6, .9, -r.y));
  return c * vec3(1., .955, .89);
}

void main() {
  vec2 px = vec2(gl_FragCoord.x, uSize.y - gl_FragCoord.y);
  vec2 p = (px - uOrigin) / uUnit;
  vec3 at = vec3(p, 0.);
  vec3 view = normalize(vec3(1.65, -1., 34.) - at);
  vec3 toLamp = uLamp - at;
  float dist = length(toLamp);
  toLamp /= dist;
  float power = clamp(150. / (dist * dist + 40.), 0., 2.2);
  vec3 halfway = normalize(toLamp + view);

  vec2 q = px / uSize;
  vec3 c = vec3(.0016, .0044, .0088) * (1.1 - .38 * length((q - vec2(.5, .42)) * vec2(1., .9)));
  float satin = .9 + .2 * noise(px / uDpr * .7);
  c += vec3(.0105, .0160, .0215) * pow(max(halfway.z, 0.), 20.) * power * satin;
  c += vec3(.0026, .0046, .0074) * power * toLamp.z;

  // Fine metal dust in the lacquer. A grain shows only while it mirrors the lamp.
  float cellSize = uDpr * 2.4;
  vec2 cell = floor(px / cellSize), pick = hash2(cell);
  if (pick.x > .66) {
    vec2 tilt = hash2(cell + 17.3);
    vec3 grain = normalize(vec3((tilt - .5) * 1.2, 1.));
    vec2 center = (cell + .5 + (hash2(cell + 5.1) - .5) * .6) * cellSize;
    float disc = smoothstep(.3 + .5 * uDpr, .1, length(px - center));
    float glint = pow(max(dot(grain, halfway), 0.), 460.);
    c += mix(WARM, vec3(.75, .85, 1.), tilt.x * .6) * disc * glint * power * (.08 + .42 * pick.y * pick.y);
  }

  float inside = shape(p);
  float cover = clamp(inside * uUnit + .5, 0., 1.);
  if (inside > -1.6) {
    vec2 lean = normalize(uLamp.xy - p + 1e-4);
    float reach = .5 * clamp(length(uLamp.xy - p) / uLamp.z, 0., 1.6);
    float shadow = smoothstep(-.42, .2, shape(p + lean * reach));
    c *= 1. - .74 * shadow - .2 * smoothstep(-.7, 0., inside) * (1. - shadow);
  }
  if (cover > 0.) {
    float e = .75 / uUnit;
    vec2 slope = vec2(height(p + vec2(e, 0.)) - height(p - vec2(e, 0.)),
                      height(p + vec2(0., e)) - height(p - vec2(0., e))) / (2. * e);
    vec3 n = normalize(vec3(-slope, 1.));
    // Brushed along the stem and around the bowl.
    vec2 spoke = p - vec2(3.3, 0.);
    float along = noise(vec2(p.x * 46., p.y * 1.4)) - .5;
    float around = noise(vec2(length(spoke) * 46., atan(spoke.y, spoke.x) * 5.)) - .5;
    if (dotAbove(p) < 0.) n.xy += .04 * (stem(p) > bowl(p) ? vec2(along, 0.) : normalize(spoke) * around);
    c = mix(c, metal(normalize(n), view, toLamp, power), cover);
  }

  c = pow(1. - exp(-c * 1.55), vec3(1. / 2.2));
  c += (hash(px + .37) + hash(px + 7.7) - 1.) / 255.;  // keeps the dark gradient from banding
  color = vec4(c, 1.);
}`;

type Point = { x: number; y: number };

/** Height of the mark in mark units, from the top of the dot to the foot of the stem. */
const MARK_HEIGHT = 16.75;
/** Offset of the stem's middle from the top left corner of the mark's box. */
const STEM = { x: 0.95, y: 9.95 };
/** Where the lamp comes to rest: up and to the left, close enough to reach the bowl. */
const REST = { x: -5.5, y: -6.5 };
const LAMP_HEIGHT = 8.5;
const MAX_PIXELS = 3_700_000;
const INTRO_MS = 2600;
const POINTER_REST_MS = 4000;
const STOP_AFTER_MS = 45_000;

type Uniforms = Record<"uSize" | "uOrigin" | "uUnit" | "uDpr" | "uLamp", WebGLUniformLocation | null>;

/** Loads the shader and one triangle that covers the canvas. */
function prepare(gl: WebGL2RenderingContext): Uniforms | null {
  const program = gl.createProgram();
  for (const [type, source] of [
    [gl.VERTEX_SHADER, VERTEX],
    [gl.FRAGMENT_SHADER, FRAGMENT],
  ] as const) {
    const shader = gl.createShader(type);
    if (!shader) return null;
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    gl.attachShader(program, shader);
  }
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) return null;

  gl.useProgram(program);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
  const corner = gl.getAttribLocation(program, "corner");
  gl.enableVertexAttribArray(corner);
  gl.vertexAttribPointer(corner, 2, gl.FLOAT, false, 0, 0);
  const at = (name: string) => gl.getUniformLocation(program, name);
  return { uSize: at("uSize"), uOrigin: at("uOrigin"), uUnit: at("uUnit"), uDpr: at("uDpr"), uLamp: at("uLamp") };
}

export function lightMark(lid: HTMLElement, canvas: HTMLCanvasElement, mark: SVGElement): void {
  const gl = canvas.getContext("webgl2", { antialias: false, alpha: false, powerPreference: "low-power" });
  if (!gl) return;
  let uniforms = prepare(gl);
  if (!uniforms) return;

  const still = matchMedia("(prefers-reduced-motion: reduce)");
  const lamp: Point = { ...REST };
  let pointer: Point | null = null;
  let pointerAt = -Infinity;
  let wokenAt = performance.now();
  let lastFrame = 0;
  let frame = 0;
  let visible = true;
  let box = { left: 0, top: 0, unit: 1 };

  const draw = () => {
    if (!uniforms) return;
    gl.uniform3f(uniforms.uLamp, lamp.x, lamp.y, LAMP_HEIGHT);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
  };

  const measure = () => {
    const outer = lid.getBoundingClientRect();
    const inner = mark.getBoundingClientRect();
    if (!uniforms || !outer.width || !inner.height) return;
    const scale = Math.min(devicePixelRatio, 2, Math.sqrt(MAX_PIXELS / (outer.width * outer.height)));
    canvas.width = Math.round(outer.width * scale);
    canvas.height = Math.round(outer.height * scale);
    const unit = inner.height / MARK_HEIGHT;
    box = { left: inner.left - outer.left + STEM.x * unit, top: inner.top - outer.top + STEM.y * unit, unit };
    gl.viewport(0, 0, canvas.width, canvas.height);
    gl.uniform2f(uniforms.uSize, canvas.width, canvas.height);
    gl.uniform2f(uniforms.uOrigin, box.left * scale, box.top * scale);
    gl.uniform1f(uniforms.uUnit, unit * scale);
    gl.uniform1f(uniforms.uDpr, scale);
    draw();
    lid.classList.add("is-lit");
  };

  /** Follows the pointer, and wanders slowly around its resting place without one. */
  const target = (now: number): Point => {
    if (pointer && now - pointerAt < POINTER_REST_MS) return pointer;
    const t = now / 1000;
    return { x: REST.x + Math.sin(t * 0.21) * 4.5, y: REST.y + Math.sin(t * 0.16 + 1) * 2.5 };
  };

  const tick = (now: number) => {
    frame = 0;
    if (!visible || document.hidden || now - wokenAt > STOP_AFTER_MS) return;
    const elapsed = Math.min(now - lastFrame, 100);
    lastFrame = now;
    const goal = target(now);
    const follow = 1 - Math.exp(-elapsed / (pointer && now - pointerAt < POINTER_REST_MS ? 180 : 900));
    lamp.x += (goal.x - lamp.x) * follow;
    lamp.y += (goal.y - lamp.y) * follow;
    draw();
    frame = requestAnimationFrame(tick);
  };

  const wake = () => {
    wokenAt = performance.now();
    if (frame || still.matches) return;
    lastFrame = wokenAt;
    frame = requestAnimationFrame(tick);
  };

  // The lamp comes in from the left once, then hands over to tick().
  const enter = (start: number) => (now: number) => {
    const t = Math.min((now - start) / INTRO_MS, 1);
    const eased = 1 - (1 - t) ** 3;
    lamp.x = REST.x - 26 * (1 - eased);
    lamp.y = REST.y + 9 * (1 - eased);
    draw();
    frame = 0;
    if (t < 1) frame = requestAnimationFrame(enter(start));
    else wake();
  };

  new ResizeObserver(measure).observe(lid);
  new IntersectionObserver(([entry]) => {
    visible = entry?.isIntersecting ?? false;
    if (visible) wake();
  }).observe(lid);
  document.addEventListener("visibilitychange", wake);
  addEventListener(
    "pointermove",
    (event) => {
      if (event.pointerType === "touch") return;
      const outer = lid.getBoundingClientRect();
      pointer = {
        x: (event.clientX - outer.left - box.left) / box.unit,
        y: (event.clientY - outer.top - box.top) / box.unit,
      };
      pointerAt = performance.now();
      wake();
    },
    { passive: true },
  );
  // Phones drop the context of a page in the background and may give it back later.
  canvas.addEventListener("webglcontextlost", (event) => {
    event.preventDefault();
    uniforms = null;
    lid.classList.remove("is-lit");
  });
  canvas.addEventListener("webglcontextrestored", () => {
    uniforms = prepare(gl);
    measure();
    wake();
  });

  measure();
  if (!still.matches) frame = requestAnimationFrame((now) => enter(now)(now));
}
