// 3D world for "shot" scenes: a data-centre aisle, an engineer's desk, a monitor close-up and a
// control room, acted out by a CC0 animated robot (RobotExpressive by Tomás Laulhé, Quaternius).
// Everything is a pure function of time t, so frames render deterministically.
import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import * as SkeletonUtils from "three/addons/utils/SkeletonUtils.js";
import { EffectComposer } from "three/addons/postprocessing/EffectComposer.js";
import { RenderPass } from "three/addons/postprocessing/RenderPass.js";
import { UnrealBloomPass } from "three/addons/postprocessing/UnrealBloomPass.js";
import { OutputPass } from "three/addons/postprocessing/OutputPass.js";

const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
const smooth = x => { x = clamp(x); return x * x * (3 - 2 * x); };
const lerp = (a, b, t) => a + (b - a) * t;
function rng(seed) { let s = seed >>> 0; return () => ((s = (s * 1664525 + 1013904223) >>> 0) / 4294967296); }

export async function createWorld(canvas, R) {
  const W = canvas.width, H = canvas.height;
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, preserveDrawingBuffer: true });
  renderer.setPixelRatio(1);
  renderer.setSize(W, H, false);
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.4;
  const scene = new THREE.Scene();
  scene.background = new THREE.Color("#04060c");
  scene.fog = new THREE.FogExp2("#04060c", 0.045);
  const camera = new THREE.PerspectiveCamera(42, W / H, 0.05, 200);

  const accent = new THREE.Color(R.theme.accent), accent2 = new THREE.Color(R.theme.accent2);
  const RED = new THREE.Color("#ff2a2a"), GREEN = new THREE.Color("#3dffb0"), CYAN = new THREE.Color("#4cc3ff"), OFF = new THREE.Color("#120606");

  // lights
  const hemi = new THREE.HemisphereLight("#9fb6ff", "#141a26", 0.8); scene.add(hemi);
  const key = new THREE.DirectionalLight("#cfe0ff", 1.2); key.position.set(4, 8, 6); scene.add(key);
  const alarm = new THREE.SpotLight("#ff2020", 0, 30, 0.6, 0.5, 1.2); scene.add(alarm); scene.add(alarm.target);

  // floor
  const tile = document.createElement("canvas"); tile.width = tile.height = 256;
  const tg = tile.getContext("2d"); tg.fillStyle = "#0b0f17"; tg.fillRect(0, 0, 256, 256);
  tg.strokeStyle = "#1a2232"; tg.lineWidth = 6; tg.strokeRect(0, 0, 256, 256);
  const tileTex = new THREE.CanvasTexture(tile); tileTex.wrapS = tileTex.wrapT = THREE.RepeatWrapping; tileTex.repeat.set(60, 60);
  tileTex.colorSpace = THREE.SRGBColorSpace;
  const floor = new THREE.Mesh(new THREE.PlaneGeometry(120, 120), new THREE.MeshStandardMaterial({ map: tileTex, metalness: .55, roughness: .32 }));
  floor.rotation.x = -Math.PI / 2; scene.add(floor);

  /* ── SET: data centre aisle (origin, aisle along -z) ── */
  const DC = new THREE.Group(); scene.add(DC);
  const rackMat = new THREE.MeshStandardMaterial({ color: "#151a24", metalness: .7, roughness: .45 });
  const rackGeo = new THREE.BoxGeometry(1.1, 2.3, 0.86);
  const RACKS = 12, LED_C = 5, LED_R = 16;
  const ledGeo = new THREE.BoxGeometry(0.06, 0.035, 0.02);
  const ledMat = new THREE.MeshBasicMaterial({ color: "#ffffff", toneMapped: false });
  const leds = new THREE.InstancedMesh(ledGeo, ledMat, RACKS * 2 * LED_C * LED_R);
  const ledInfo = []; let li = 0;
  const lr = rng(7);
  for (let side of [-1, 1]) for (let r = 0; r < RACKS; r++) {
    const z = -1.5 - r * 0.92, x = side * 1.45;
    const rack = new THREE.Mesh(rackGeo, rackMat); rack.position.set(x, 1.15, z); DC.add(rack);
    for (let c = 0; c < LED_C; c++) for (let k = 0; k < LED_R; k++) {
      const m = new THREE.Matrix4().makeTranslation(x - side * 0.56, 0.35 + k * 0.115, z - 0.3 + c * 0.15);
      m.multiply(new THREE.Matrix4().makeRotationY(Math.PI / 2));
      leds.setMatrixAt(li, m);
      ledInfo.push({ dist: r + lr() * 0.8, ph: lr() * 6.28, sp: 2 + lr() * 9, cyan: lr() < .3 });
      li++;
    }
  }
  leds.instanceColor = new THREE.InstancedBufferAttribute(new Float32Array(li * 3), 3);
  DC.add(leds);
  const strips = [];
  for (let i = 0; i < 6; i++) {
    const s = new THREE.Mesh(new THREE.BoxGeometry(0.14, 0.04, 1.6), new THREE.MeshBasicMaterial({ color: "#bcd6ff", toneMapped: false }));
    s.position.set(0, 3.1, -2 - i * 2); DC.add(s); strips.push(s);
  }
  const beacon = new THREE.Mesh(new THREE.CylinderGeometry(.12, .12, .18, 16), new THREE.MeshBasicMaterial({ color: "#ff3030", toneMapped: false }));
  beacon.position.set(0, 3.0, -5); DC.add(beacon);

  /* ── SET: engineer's desk (x = 30) ── */
  const DESK = new THREE.Group(); DESK.position.set(30, 0, 0); scene.add(DESK);
  const deskMat = new THREE.MeshStandardMaterial({ color: "#1c2230", metalness: .3, roughness: .6 });
  const desk = new THREE.Mesh(new THREE.BoxGeometry(2.4, .08, 1.1), deskMat); desk.position.set(0, .78, 0); DESK.add(desk);
  for (const [x, z] of [[-1.1, -.45], [1.1, -.45], [-1.1, .45], [1.1, .45]]) { const l = new THREE.Mesh(new THREE.BoxGeometry(.06, .78, .06), deskMat); l.position.set(x, .39, z); DESK.add(l); }
  const scr = document.createElement("canvas"); scr.width = 1024; scr.height = 600;
  const scrTex = new THREE.CanvasTexture(scr); scrTex.colorSpace = THREE.SRGBColorSpace;
  const monitor = new THREE.Mesh(new THREE.BoxGeometry(1.3, .8, .05), new THREE.MeshStandardMaterial({ color: "#0a0d14", metalness: .5, roughness: .4 }));
  monitor.position.set(0, 1.32, -.32); DESK.add(monitor);
  const screen = new THREE.Mesh(new THREE.PlaneGeometry(1.22, .72), new THREE.MeshBasicMaterial({ map: scrTex, toneMapped: false }));
  screen.position.set(0, 1.32, -.29); DESK.add(screen);
  const stand = new THREE.Mesh(new THREE.BoxGeometry(.08, .5, .08), deskMat); stand.position.set(0, 1.02, -.34); DESK.add(stand);
  const kb = new THREE.Mesh(new THREE.BoxGeometry(.6, .03, .2), new THREE.MeshStandardMaterial({ color: "#2a3142" })); kb.position.set(0, .83, .05); DESK.add(kb);
  const mug = new THREE.Mesh(new THREE.CylinderGeometry(.05, .045, .12, 16), new THREE.MeshStandardMaterial({ color: accent })); mug.position.set(.8, .88, .1); DESK.add(mug);
  const screenLight = new THREE.PointLight("#7fb4ff", 3, 4, 1.5); screenLight.position.set(0, 1.35, .2); DESK.add(screenLight);
  const lamp = new THREE.PointLight("#ffc890", 6, 6, 1.4); lamp.position.set(-1.2, 2.2, 1.2); DESK.add(lamp);
  const rim = new THREE.PointLight(accent2, 5, 6, 1.4); rim.position.set(1.8, 2.0, 2.4); DESK.add(rim);
  const wall = new THREE.Mesh(new THREE.PlaneGeometry(14, 6), new THREE.MeshStandardMaterial({ color: "#0d121c", roughness: .9 })); wall.position.set(0, 3, -1.6); DESK.add(wall);
  const chair = new THREE.Mesh(new THREE.BoxGeometry(.55, .08, .55), deskMat); chair.position.set(0, .45, .85); DESK.add(chair);

  /* ── SET: control room wall of screens (x = -30) ── */
  const CTRL = new THREE.Group(); CTRL.position.set(-30, 0, 0); scene.add(CTRL);
  const panels = [];
  for (let r = 0; r < 3; r++) for (let c = 0; c < 4; c++) {
    const cv = document.createElement("canvas"); cv.width = 320; cv.height = 200;
    const tx = new THREE.CanvasTexture(cv); tx.colorSpace = THREE.SRGBColorSpace;
    const p = new THREE.Mesh(new THREE.PlaneGeometry(1.5, .92), new THREE.MeshBasicMaterial({ map: tx, toneMapped: false }));
    p.position.set((c - 1.5) * 1.6, 1.2 + r * 1.0, -2); CTRL.add(p);
    const frame = new THREE.Mesh(new THREE.BoxGeometry(1.56, .98, .04), new THREE.MeshStandardMaterial({ color: "#0a0d14" })); frame.position.set(p.position.x, p.position.y, -2.03); CTRL.add(frame);
    panels.push({ cv, tx, seed: r * 4 + c });
  }
  const ctrlLight = new THREE.PointLight("#5fa8ff", 6, 9, 1.2); ctrlLight.position.set(0, 2.2, 0); CTRL.add(ctrlLight);

  /* ── the robot ── */
  const gltf = await new GLTFLoader().loadAsync(R.robotUrl);
  const robots = {};
  const bbox = new THREE.Box3().setFromObject(gltf.scene), ROBOT_SCALE = 1.55 / Math.max(.01, bbox.max.y - bbox.min.y);
  function makeRobot(name, parent, pos, rotY) {
    const obj = SkeletonUtils.clone(gltf.scene);
    obj.position.copy(pos); obj.rotation.y = rotY; obj.scale.setScalar(ROBOT_SCALE);
    obj.traverse(o => { if (o.isMesh) { o.frustumCulled = false; if (o.material) { o.material = o.material.clone(); } } });
    parent.add(obj);
    const mixer = new THREE.AnimationMixer(obj);
    const actions = {}; for (const clip of gltf.animations) actions[clip.name] = mixer.clipAction(clip);
    let face = null; obj.traverse(o => { if (o.morphTargetDictionary && o.morphTargetDictionary.Surprised !== undefined) face = o; });
    robots[name] = { obj, mixer, actions, face, current: null };
  }
  makeRobot("dc", DC, new THREE.Vector3(0, 0, -4.2), 0);
  makeRobot("desk", DESK, new THREE.Vector3(0, .05, .95), Math.PI);
  makeRobot("ctrl", CTRL, new THREE.Vector3(.5, 0, 1.2), Math.PI * .92);
  const shadowTex = (() => { const c = document.createElement("canvas"); c.width = c.height = 128; const g = c.getContext("2d");
    const gr = g.createRadialGradient(64, 64, 0, 64, 64, 64); gr.addColorStop(0, "rgba(0,0,0,.65)"); gr.addColorStop(1, "rgba(0,0,0,0)"); g.fillStyle = gr; g.fillRect(0, 0, 128, 128); return new THREE.CanvasTexture(c); })();
  for (const r of Object.values(robots)) {
    const s = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), new THREE.MeshBasicMaterial({ map: shadowTex, transparent: true, depthWrite: false }));
    s.rotation.x = -Math.PI / 2; s.position.copy(r.obj.position); s.position.y = .01; r.obj.parent.add(s);
  }

  const ACTION = { idle: "Idle", walk: "Walking", run: "Running", sit: "Sitting", type: "Sitting", no: "No", yes: "Yes", wave: "Wave",
                   thumbsup: "ThumbsUp", fall: "Death", jump: "Jump", shocked: "Idle", sad: "Idle", dance: "Dance", punch: "Punch", stand: "Standing" };
  const ONCE = new Set(["No", "Yes", "Wave", "ThumbsUp", "Death", "Jump", "Punch", "Standing"]);
  function pose(robot, action, localT) {
    const name = ACTION[action] || "Idle";
    const a = robot.actions[name] || robot.actions.Idle;
    if (robot.current !== a) {
      robot.mixer.stopAllAction();
      a.reset(); a.setLoop(ONCE.has(name) ? THREE.LoopOnce : THREE.LoopRepeat, Infinity); a.clampWhenFinished = true; a.play();
      robot.current = a;
    }
    let lt = localT;
    if (name === "Sitting") lt = Math.min(localT + 3.0, a.getClip().duration - .01);   // already seated
    robot.mixer.setTime(Math.max(0, lt));
    if (robot.face) {
      const d = robot.face.morphTargetDictionary, inf = robot.face.morphTargetInfluences;
      inf.fill(0);
      if (action === "shocked") inf[d.Surprised] = smooth(localT / .3);
      if (action === "sad" || action === "no") inf[d.Sad] = smooth(localT / .5) * .9;
      if (action === "fall") inf[d.Surprised] = 1;
    }
  }

  /* ── state across the whole video: when did the data centre fail / recover? ── */
  const shots = R.scenes.filter(s => s.type === "shot");
  const failAt = (shots.find(s => s.event === "fail_wave") || {}).start ?? Infinity;
  const rec = shots.find(s => s.event === "recover"); const recoverAt = rec ? rec.start + .6 : Infinity;
  const alarmShots = shots.filter(s => s.event === "alarm" || s.event === "fail_wave");

  function dcColors(t) {
    const col = new THREE.Color();
    for (let i = 0; i < ledInfo.length; i++) {
      const L = ledInfo[i];
      const blink = Math.sin(t * L.sp + L.ph) > -0.2 ? 1 : 0.25;
      const fT = failAt + L.dist * 0.09;                       // wave of failure travelling down the aisle
      if (t >= recoverAt + L.dist * .05) col.copy(L.cyan ? CYAN : GREEN).multiplyScalar(blink * 1.6);
      else if (t >= fT + 1.4) col.copy(OFF);
      else if (t >= fT) col.copy(RED).multiplyScalar((Math.sin(t * 30 + L.ph) > 0 ? 2.2 : .4));
      else col.copy(L.cyan ? CYAN : GREEN).multiplyScalar(blink * 1.6);
      leds.setColorAt(i, col);
    }
    leds.instanceColor.needsUpdate = true;
    const failing = t >= failAt && t < recoverAt;
    strips.forEach((s, i) => s.material.color.set(failing ? (t < failAt + 1.2 + i * .1 ? "#ffb0b0" : "#2a0a0a") : "#bcd6ff"));
  }

  /* ── screens ── */
  function drawMonitor(t, shot) {
    const g = scr.getContext("2d"), w = scr.width, h = scr.height;
    const lt = shot ? t - shot.start : 99, ev = shot ? shot.event : "none";
    const failing = (t >= failAt && t < recoverAt);
    g.fillStyle = "#070b13"; g.fillRect(0, 0, w, h);
    g.fillStyle = "#121a2a"; g.fillRect(0, 0, w, 56);
    ["#ff5f57", "#febc2e", "#28c840"].forEach((c, i) => { g.fillStyle = c; g.beginPath(); g.arc(34 + i * 30, 28, 9, 0, 7); g.fill(); });
    g.fillStyle = "#8a94a8"; g.font = "26px monospace"; g.fillText((shot && shot.screen_title) || "ops-console", 140, 37);
    const lines = (shot && shot.screen_lines) || [];
    const L = w * .2, Rr = w * .8;
    g.font = "bold 34px monospace";
    let chars = Math.floor(lt * 26);
    lines.forEach((ln, i) => {
      const s = ln.slice(0, Math.max(0, chars)); chars -= ln.length + 6;
      g.fillStyle = i === 0 ? R.theme.accent : "#dbe3f0"; g.fillText(s, L, 130 + i * 58);
    });
    // progress bar: "intended" marker vs actual
    const barY = h - 190, bw = Rr - L;
    g.fillStyle = "#1b2436"; g.fillRect(L, barY, bw, 46);
    const p = ev === "overshoot" ? clamp((lt - .5) / 2.2) : (failing ? 1 : .18);
    const over = p > .25;
    g.fillStyle = over ? "#ff3b3b" : R.theme.accent; g.fillRect(L, barY, bw * p, 46);
    g.fillStyle = "#ffffff"; g.fillRect(L + bw * .25 - 4, barY - 18, 8, 82);
    g.font = "bold 28px monospace"; g.fillStyle = "#dbe3f0"; g.fillText("INTENDED", L + bw * .25 - 62, barY - 28);
    if (over && Math.floor(t * 4) % 2 === 0) { g.fillStyle = "#ff3b3b"; g.font = "bold 40px monospace"; g.fillText("⚠ BELOW SAFE LIMIT", L, h - 70); }
    scrTex.needsUpdate = true;
    screenLight.color.set(over || failing ? "#ff4040" : "#7fb4ff");
  }
  function drawPanels(t, shot) {
    const lt = shot ? t - shot.start : 99, down = shot && shot.event === "screens_down";
    panels.forEach(P => {
      const g = P.cv.getContext("2d"), w = P.cv.width, h = P.cv.height, r = rng(P.seed + 3);
      const dead = (down && lt > .4 + P.seed * .08) || (t >= failAt + 1 && t < recoverAt && !down && shot && shot.event !== "recover");
      g.fillStyle = dead ? "#1a0405" : "#06101c"; g.fillRect(0, 0, w, h);
      if (dead) { g.fillStyle = Math.floor(t * 3 + P.seed) % 2 ? "#ff3b3b" : "#7a1010"; g.font = "bold 34px monospace"; g.fillText("NO DATA", 90, 112); }
      else {
        g.strokeStyle = P.seed % 3 ? R.theme.accent : "#4cc3ff"; g.lineWidth = 4; g.beginPath();
        for (let x = 0; x <= w; x += 10) { const y = h * .6 - Math.sin(x * .03 + t * 2 + P.seed) * 30 - r() * 20; x ? g.lineTo(x, y) : g.moveTo(x, y); }
        g.stroke(); g.fillStyle = "#8a94a8"; g.font = "20px monospace"; g.fillText("svc-" + (P.seed + 1) + "  OK", 14, 28);
      }
      P.tx.needsUpdate = true;
    });
    ctrlLight.color.set(down && lt > .6 ? "#ff3030" : "#5fa8ff");
  }

  /* ── cameras ── */
  const SETS = {
    datacenter: { group: DC, target: new THREE.Vector3(0, 1.4, -6), robot: "dc" },
    desk: { group: DESK, target: new THREE.Vector3(0, 1.1, .2), robot: "desk" },
    monitor: { group: DESK, target: new THREE.Vector3(0, 1.32, -.3), robot: "desk" },
    controlroom: { group: CTRL, target: new THREE.Vector3(0, 2.2, -2), robot: "ctrl" },
  };
  function cam(shot, t) {
    const set = SETS[shot.set] || SETS.datacenter, o = set.group.position, tg = set.target.clone().add(o);
    const p = smooth(clamp((t - shot.start) / Math.max(.5, shot.end - shot.start + .3)));
    const c = shot.camera || "push", s = shot.set;
    let pos;
    if (s === "monitor") { pos = new THREE.Vector3(lerp(.12, -.04, p), 1.16, lerp(1.95, 1.55, p)).add(o); tg.set(0, 1.12, -.3).add(o); camera.fov = 40; }
    else if (s === "datacenter") {
      camera.fov = 46;
      if (c === "dolly") pos = new THREE.Vector3(lerp(.3, -.2, p), lerp(1.2, 1.5, p), lerp(3.5, -1.5, p));
      else if (c === "low") { pos = new THREE.Vector3(lerp(1.0, .7, p), .55, lerp(-.4, -1.2, p)); tg.set(0, 1.15, -4.4); }
      else if (c === "top") pos = new THREE.Vector3(0, lerp(7, 6, p), lerp(-2, -4, p));
      else if (c === "orbit") { pos = new THREE.Vector3(lerp(-.8, .8, p), lerp(1.2, 1.5, p), lerp(-.6, -1.2, p)); tg.set(0, 1.0, -4.2); }
      else pos = new THREE.Vector3(.5, 1.35, lerp(.2, -1.0, p)), tg.set(0, 1, -4.2);
    } else if (s === "desk") {
      camera.fov = 40;
      if (c === "orbit") { const a = lerp(.9, .2, p); pos = new THREE.Vector3(Math.sin(a) * 2.4, 1.5, .2 + Math.cos(a) * 2.4).add(o); }
      else if (c === "low") pos = new THREE.Vector3(.9, .7, 1.9).add(o);
      else { pos = new THREE.Vector3(lerp(2.0, 1.55, p), lerp(1.5, 1.4, p), lerp(3.2, 2.8, p)).add(o); tg.set(-.2, 1.0, .3).add(o); }
    } else {
      camera.fov = 44;
      pos = new THREE.Vector3(lerp(1.6, .8, p), lerp(1.9, 2.0, p), lerp(7.0, 5.8, p)).add(o);
    }
    if (c === "handheld" || shot.event === "alarm") { pos.x += Math.sin(t * 7.3) * .03; pos.y += Math.cos(t * 5.1) * .03; }
    camera.position.copy(pos); camera.lookAt(tg); camera.updateProjectionMatrix();
    return set;
  }

  /* ── post-processing ── */
  const composer = new EffectComposer(renderer);
  composer.addPass(new RenderPass(scene, camera));
  const bloom = new UnrealBloomPass(new THREE.Vector2(W / 2, H / 2), .75, .45, .6); composer.addPass(bloom);
  composer.addPass(new OutputPass());

  let lastShot = shots[0] || null;
  function render(t) {
    const shot = shots.find(s => t >= s.start && t < s.end) || null;
    if (shot) lastShot = shot;
    const S = shot || lastShot;
    if (!S) return false;
    const set = cam(S, t);
    // robot acting
    robots.desk.obj.visible = S.set !== "monitor";
    for (const [name, r] of Object.entries(robots)) {
      const isActive = name === set.robot;
      const act = isActive && shot ? (S.action || "idle") : (name === "desk" ? "sit" : "idle");
      pose(r, act, isActive && shot ? t - S.start : t);
    }
    dcColors(t);
    drawMonitor(t, S.set === "desk" || S.set === "monitor" ? S : null);
    drawPanels(t, S.set === "controlroom" ? S : null);
    // alarm lighting
    const inAlarm = alarmShots.some(a => t >= a.start && t < a.end + 2) || (t >= failAt && t < recoverAt);
    alarm.intensity = inAlarm ? 60 : 0;
    alarm.position.copy(camera.position).add(new THREE.Vector3(0, 2, 0));
    alarm.target.position.set(camera.position.x + Math.sin(t * 6) * 4, 0, camera.position.z + Math.cos(t * 6) * 4);
    beacon.material.color.set(inAlarm && Math.sin(t * 12) > 0 ? "#ff2020" : "#300404");
    hemi.intensity = inAlarm ? .45 + .3 * (Math.sin(t * 6) * .5 + .5) : .8;
    hemi.color.set(inAlarm ? "#ff6a6a" : "#9fb6ff");
    composer.render();
    return true;
  }
  return { render };
}
