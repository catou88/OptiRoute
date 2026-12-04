// The 3D graph. Each pin is two chatbots head to head: its height is the chance that people prefer the first one,
// and it glows gold when reading the prompt changes which one to pick. Scrolling moves the camera and the pins.
import {
  BoxGeometry, Color, DirectionalLight, EffectComposer, Fog, HalfFloatType, InstancedMesh, Matrix4,
  MeshStandardMaterial, NeutralToneMapping, OutputPass, PMREMGenerator, PerspectiveCamera, Plane, Raycaster, RenderPass, RoomEnvironment,
  Scene, Sphere, UnrealBloomPass, Vector2, Vector3, WebGLRenderTarget, WebGLRenderer, animate,
} from "./vendor.js";

const SIZE = 40, HEIGHT = 17;
const LOW = new Color("#101216"), HIGH = new Color("#f1f3f7"), GOLD = new Color("#ffa800"), LIT = new Color("#3d84ff");
const still = matchMedia("(prefers-reduced-motion: reduce)");
const clamp = (x, lo, hi) => Math.min(hi, Math.max(lo, x));
const mix = (a, b, t) => a + (b - a) * t;

// What the graph shows at each step of the page. x and y slide it across the screen. rise: 0 is flat, 1 is the data.
// sink: 1 leaves only the gold pins standing. spot: 1 lights a single pin.
export const VIEWS = {
  hero:    { tilt: 0.24, turn: 0.5, zoom: 0.72, x: 0.2, y: -0.31, rise: 1, gold: 1, sink: 0, spot: 0 },
  matchup: { tilt: 0.42, turn: -1.85, zoom: 0.92, x: 0.25, y: 0.02, rise: 0, gold: 0, sink: 0, spot: 1 },
  slope:   { tilt: 0.2, turn: -1.57, zoom: 1.08, x: -0.24, y: -0.02, rise: 1, gold: 0, sink: 0, spot: 0 },
  prompt:  { tilt: 0.95, turn: 0.55, zoom: 0.86, x: 0.18, y: 0, rise: 1, gold: 1, sink: 0.45, spot: 0 },
  demo:    { tilt: 0.6, turn: 0, zoom: 0.86, x: 0.12, y: -0.02, rise: 1, gold: 1, sink: 0, spot: 0 },
  verdict: { tilt: 0.3, turn: 0.5, zoom: 0.95, x: 0.25, y: -0.04, rise: 1, gold: 0, sink: 0, spot: 0 },
};

export function createRelief(canvas, { onHover, onPick }) {
  const renderer = new WebGLRenderer({ canvas, powerPreference: "high-performance" });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 1.5));
  renderer.toneMapping = NeutralToneMapping;
  const scene = new Scene();
  scene.background = new Color("#000");
  scene.fog = new Fog("#000", 1, 2);
  const reflect = () => { scene.environment = new PMREMGenerator(renderer).fromScene(new RoomEnvironment(), 0.04).texture; };
  reflect();
  canvas.addEventListener("webglcontextrestored", () => { reflect(); request(); });
  scene.environmentIntensity = 0.2;
  const camera = new PerspectiveCamera(24, 1, 1, 600);
  const key = new DirectionalLight("#ffffff", 4.2), rim = new DirectionalLight("#e8e9ec", 0.9);
  key.position.set(-14, 34, -26);
  rim.position.set(30, 8, 8);
  scene.add(key, rim);

  const composer = new EffectComposer(renderer, new WebGLRenderTarget(1, 1, { type: HalfFloatType, samples: 4 }));
  composer.addPass(new RenderPass(scene, camera));
  composer.addPass(new UnrealBloomPass(new Vector2(256, 256), 0.55, 0.6, 0.82));
  composer.addPass(new OutputPass());

  let n = 0, mesh, heights, glow, targetHeights, targetGlow, level, speed, sweep, requested = false, last = 0;
  let view = { ...VIEWS.hero }, goal = { ...VIEWS.hero }, name = "hero", hovered = -1, spot = -1, drag = null, dragTurn = 0;
  const color = new Color();

  function build(count) {
    if (mesh) { scene.remove(mesh); mesh.geometry.dispose(); mesh.material.dispose(); mesh.dispose(); }
    n = count;
    const step = SIZE / n, pin = step * 0.82;
    const material = new MeshStandardMaterial({ metalness: 0.45, roughness: 0.38 });
    material.onBeforeCompile = (shader) => {                         // gold and lit pins give off light
      shader.fragmentShader = shader.fragmentShader.replace("#include <emissivemap_fragment>",
        "#include <emissivemap_fragment>\n totalEmissiveRadiance += vColor.rgb * smoothstep(0.2, 0.8, abs(vColor.r - vColor.b)) * 0.8;");
    };
    mesh = new InstancedMesh(new BoxGeometry(pin, 1, pin).translate(0, 0.5, 0), material, n * n);
    mesh.boundingSphere = new Sphere(new Vector3(0, HEIGHT / 2, 0), SIZE);
    const matrix = new Matrix4();
    for (let k = 0; k < n * n; k++) {
      matrix.makeTranslation((Math.floor(k / n) - (n - 1) / 2) * step, 0, ((k % n) - (n - 1) / 2) * step);
      mesh.setMatrixAt(k, matrix);
      mesh.setColorAt(k, LOW);
    }
    [heights, glow, level, speed] = [0.5, 0, 0, 0].map((x) => new Float32Array(n * n).fill(x));
    spot = Math.max(1, Math.floor(n * 0.4));                          // the strongest chatbot against a middling one
    hovered = -1;
    scene.add(mesh);
  }

  function pins() {
    const matrices = mesh.instanceMatrix.array, colors = mesh.instanceColor.array;
    for (let k = 0; k < n * n; k++) {
      const g = glow[k] * view.gold;
      let h = mix(0.5, heights[k], view.rise);
      h = mix(h, g > 0.02 ? h : 0.03, view.sink * (1 - g));
      color.copy(LOW).lerp(HIGH, clamp((h - 0.06) / 0.86, 0, 1) ** 1.5 * mix(0.45, 1, view.rise)).lerp(GOLD, g);
      if (k === spot && view.spot > 0) { h = mix(h, heights[k], view.spot); color.lerp(LIT, view.spot); }
      if (k === hovered) color.copy(LIT);
      matrices[k * 16 + 5] = Math.max(0.15, 0.4 + h * HEIGHT + level[k]);
      color.toArray(colors, k * 3);
    }
    mesh.instanceMatrix.needsUpdate = mesh.instanceColor.needsUpdate = true;
  }

  // Ripples: a small wave simulation on the grid of pins. Returns whether it is still moving.
  function ripple() {
    let energy = 0;
    for (let i = 1; i < n - 1; i++) {
      for (let j = 1; j < n - 1; j++) {
        const k = i * n + j;
        speed[k] = (speed[k] + (level[k - 1] + level[k + 1] + level[k - n] + level[k + n] - 4 * level[k]) * 0.2) * 0.965;
      }
    }
    for (let k = 0; k < n * n; k++) {
      level[k] = (level[k] + speed[k]) * 0.985;
      energy += Math.abs(level[k]);
    }
    if (energy > n * n * 0.002) return true;
    level.fill(0);
    speed.fill(0);
    return false;
  }

  function aim() {
    const { clientWidth: w, clientHeight: h } = canvas, wide = w > 900;
    const across = (SIZE * Math.SQRT2 * view.zoom) / (wide ? 0.66 : 1);
    const distance = across / (2 * Math.tan((camera.fov * Math.PI) / 360) * camera.aspect);
    const angle = -Math.PI / 4 + view.turn + dragTurn;
    camera.position.set(Math.cos(angle) * Math.cos(view.tilt), Math.sin(view.tilt), Math.sin(angle) * Math.cos(view.tilt))
      .multiplyScalar(distance);
    camera.position.y += HEIGHT * 0.4;
    camera.lookAt(0, HEIGHT * 0.4, 0);
    camera.setViewOffset(w, h, wide ? -w * view.x : 0, wide ? h * view.y : h * 0.2 + view.y * 1350, w, h);
    camera.updateMatrixWorld();
    scene.fog.near = distance * 0.92;
    scene.fog.far = distance + SIZE * 1.25;
  }

  function frame(now) {
    requested = false;
    if (!mesh) return;
    const t = still.matches ? 1 : 1 - Math.exp(-Math.min(now - last, 50) / 130);
    last = now;
    let moving = false;
    for (const k in goal) {
      const gap = goal[k] - view[k];
      view[k] = Math.abs(gap) < 0.0005 ? goal[k] : view[k] + gap * t;
      moving ||= view[k] !== goal[k];
    }
    moving = ripple() || moving;
    rim.intensity = 0.9 * view.rise;                                 // a flat field would glare
    pins();
    aim();
    composer.render();
    if (moving) request();
  }
  function request() {
    if (requested) return;
    requested = true;
    requestAnimationFrame(frame);
  }

  // ---------- Pointer: ripples in the hero; in the demo, hover to read, drag to turn, click to compare ----------
  const raycaster = new Raycaster(), pointer = new Vector2(), surface = new Plane(new Vector3(0, 1, 0), -HEIGHT * 0.45), hit = new Vector3();

  function cast(event) {
    const box = canvas.getBoundingClientRect();
    pointer.set(((event.clientX - box.left) / box.width) * 2 - 1, 1 - ((event.clientY - box.top) / box.height) * 2);
    raycaster.setFromCamera(pointer, camera);
  }
  function pick(event) {
    cast(event);
    const k = mesh ? raycaster.intersectObject(mesh)[0]?.instanceId ?? -1 : -1;
    return Math.floor(k / n) === k % n ? -1 : k;                     // a model is never compared with itself
  }
  function hover(k, event) {
    if (k !== hovered) { hovered = k; request(); }
    onHover(k < 0 ? null : { row: Math.floor(k / n), column: k % n, value: heights[k], changed: glow[k] > 0.5 }, event);
  }
  function stir(event) {
    cast(event);
    if (!mesh || !raycaster.ray.intersectPlane(surface, hit)) return;
    const i = Math.round((hit.x / SIZE) * n + n / 2), j = Math.round((hit.z / SIZE) * n + n / 2);
    for (let a = -2; a <= 2; a++) {
      for (let b = -2; b <= 2; b++) {
        if (i + a > 0 && i + a < n - 1 && j + b > 0 && j + b < n - 1) speed[(i + a) * n + j + b] -= 0.34 * Math.exp(-(a * a + b * b) / 2);
      }
    }
    request();
  }

  canvas.addEventListener("pointerdown", (e) => { if (name === "demo") drag = { x: e.clientX, turn: dragTurn, moved: false }; });
  canvas.addEventListener("pointermove", (e) => {
    if (name === "hero") { if (!still.matches) stir(e); return; }
    if (name !== "demo") return;
    if (drag && Math.abs(e.clientX - drag.x) > 4) {
      drag.moved = true;
      dragTurn = clamp(drag.turn + (e.clientX - drag.x) * 0.004, -0.6, 0.6);
      hover(-1, e);
      request();
    } else if (!drag) hover(pick(e), e);
  });
  addEventListener("pointerup", () => setTimeout(() => { drag = null; }));
  addEventListener("pointercancel", () => { drag = null; });
  canvas.addEventListener("pointerleave", (e) => hover(-1, e));
  canvas.addEventListener("click", (e) => {
    const k = name === "demo" && !drag?.moved ? pick(e) : -1;
    if (k >= 0) onPick(Math.floor(k / n), k % n);
  });

  new ResizeObserver(() => {
    const { clientWidth: w, clientHeight: h } = canvas;
    if (!w || !h) return;
    camera.aspect = w / h;
    renderer.setSize(w, h, false);
    composer.setPixelRatio(renderer.getPixelRatio());
    composer.setSize(w, h);
    request();
  }).observe(canvas);

  build(60);                                                          // a flat field until the first ranking arrives
  return {
    spotlit: () => ({ row: Math.floor(spot / n), column: spot % n, value: targetHeights[spot] }),

    // Blend two views. `nearest` decides what the pointer does.
    show(from, to, t, nearest) {
      if (nearest !== name) { name = nearest; canvas.dataset.view = name; hover(-1); dragTurn = name === "demo" ? dragTurn : 0; }
      for (const k in goal) goal[k] = mix(VIEWS[from][k], VIEWS[to][k], t);
      request();
    },

    // `pairs` lists the chance that people prefer the stronger model, for each pairing in order
    update(count, pairs) {
      if (count !== n) build(count);
      targetHeights = new Float32Array(n * n).fill(0.5);
      targetGlow = new Float32Array(n * n);
      for (let i = 0, p = 0; i < n; i++) {
        for (let j = i + 1; j < n; j++, p++) {
          targetHeights[i * n + j] = pairs[p];
          targetHeights[j * n + i] = 1 - pairs[p];
          targetGlow[i * n + j] = targetGlow[j * n + i] = pairs[p] < 0.5 ? 1 : 0;
        }
      }
      const fromHeights = heights.slice(), fromGlow = glow.slice();
      const step = (time) => {
        for (let k = 0; k < n * n; k++) {
          const order = (Math.floor(k / n) + (k % n)) / (2 * n);      // the change sweeps from strong models to weak
          const t = 1 - (1 - clamp(time * 1.7 - order * 0.7, 0, 1)) ** 4;
          heights[k] = mix(fromHeights[k], targetHeights[k], t);
          glow[k] = mix(fromGlow[k], targetGlow[k], t);
        }
        request();
      };
      sweep?.stop();
      if (still.matches) step(1);
      else sweep = animate(0, 1, { duration: 1.3, ease: "linear", onUpdate: step });
    },
  };
}
