// A world of square pixels drawn into a tiny canvas: a sky that flows around the cursor, letters that break
// and put themselves together again, and things to pick up and throw. One unit is one pixel of the canvas.
const World = (() => {
  const GRAVITY = 190, REST = 0, LOOSE = 1, HOME = 2, HELD = 3, GONE = 4;
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const { floor, ceil, round, abs, min, max, hypot, sin, cos, atan2, random, PI } = Math;
  const clamp = (x, a, b) => (x < a ? a : x > b ? b : x);
  const around = (x) => (random() - 0.5) * 2 * x;

  const rgb = (hex) => {
    const n = parseInt(hex, 16);
    return (0xff000000 | ((n & 255) << 16) | (n & 0xff00) | (n >> 16)) >>> 0;
  };
  // Every colour twice: lamp on, lamp off.
  const INK = ["#", "n", "b", "l", "w", "r", "d", "k", "m", "o"];
  const COLORS = [
    ["0d1724", "1b4377", "1f84e6", "9bdcff", "ffffff", "ff4438", "b81f2b", "0d1724", "76f9db", "c3e6fb"],
    ["ffffff", "a9dcff", "2f8ff0", "5fb4f2", "dff2ff", "ff5a4a", "a81c2a", "060b13", "76f9db", "3c6396"],
  ].map((list) => Uint32Array.from(list, rgb));
  const SKY = [
    ["64bdff", "86ceff", "abdfff", "d3eeff", "ffffff"],
    ["0b1420", "101d2e", "16263c", "1f3554", "2b4b78"],
  ].map((list) => Uint32Array.from(list, rgb));
  const GROUND = ["ffffff", "0d1724"].map(rgb), STAR = rgb("cdeeff");

  const BAYER = new Float32Array(64);
  for (let y = 0; y < 8; y++) for (let x = 0; x < 8; x++) {
    let v = 0;
    for (let bit = 0; bit < 3; bit++) v |= (((x ^ y) >> bit) & 1) << (5 - 2 * bit) | ((y >> bit) & 1) << (4 - 2 * bit);
    BAYER[y * 8 + x] = (v + 0.5) / 64;
  }

  const art = (text) => {
    const rows = text.trim().split("\n").map((r) => r.trim()), w = max(...rows.map((r) => r.length)), h = rows.length;
    const px = new Int8Array(w * h).fill(-1);
    rows.forEach((r, y) => [...r].forEach((c, x) => (px[y * w + x] = INK.indexOf(c))));
    return { w, h, px };
  };

  const LETTERS = [
    ["........", "........", "........", "###..###", "###..###", "###..###", "###..###", "###..###", "########", ".#######"],
    ["###..", "###..", "###..", "###..", "###..", "###..", "###..", "###..", "#####", ".####"],
    [".###...", ".###...", ".###...", "#######", "#######", ".###...", ".###...", ".###...", ".######", "..#####"],
    [".......", ".......", ".......", ".######", "#######", "###....", "###....", "###....", "#######", ".######"],
  ];

  const CRATE = art(`
    kkkkkkkkkkkkkkkk
    kwwwwwwwwwwwwwwk
    kwllllllllllllwk
    kwlkkkkkkkkkklwk
    kwlkbbbbbbbkwlwk
    kwlkbbbbbbkwwlwk
    kwlkbbbbbkwwklwk
    kwlkbbbbkwwkklwk
    kwlkbbbkwwkbklwk
    kwlkbbkwwkbbklwk
    kwlkbkwwkbbbklwk
    kwlkkwwkbbbbklwk
    kwlkkkkkkkkkklwk
    kwllllllllllllwk
    kwwwwwwwwwwwwwwk
    kkkkkkkkkkkkkkkk`);
  const BOMB = art(`
    ........kk.......
    .......kmk.......
    .......kk........
    ......kkkkk......
    ....kknnnnnkk....
    ...knnnnnnnnnk...
    ..knwwnnnnnnnnk..
    ..knwnnnnnnnnnk..
    .knnwnnnnnnnnnnk.
    .knnnnnnrrnnnnnk.
    .knnnnnrrrrnnnnk.
    .knnnnnrrrrnnnnk.
    .knnnnnnrrnnnnnk.
    ..knnnnnnnnnnnk..
    ..knnnnnnnnnnnk..
    ...knnnnnnnnnk...
    ....kknnnnnkk....
    ......kkkkk......`);
  const BONE = art(`
    ..kkk.............kkk..
    .kwwwk...........kwwwk.
    kwwwwwk.........kwwwwwk
    kwwwwwwkkkkkkkkkwwwwwlk
    .kwwwwwwwwwwwwwwwwwwlk.
    .kwwwwwwwwwwwwwwwwwwlk.
    kwwwwwllllllllllwwwwllk
    kwwwwlkkkkkkkkkkkwwwwlk
    kwwllk...........kwwllk
    .kllk.............kllk.
    ..kk...............kk..`);
  const SHADE = art(`
    .........kkk.........
    .......kkbbbkk.......
    .....kkllbbbbbkk.....
    ....kllbbbbbbbbbk....
    ...klbbbbbbbbbbbbk...
    ..klbbbbbbbbbbbbbbk..
    .klbbbbbbbbbbbbbbbbk.
    klbbbbbbbbbbbbbbbbbbk
    kkkkkkkkkkkkkkkkkkkkk`);
  const BULB = art(`
    wwwwwwwww
    .wwwwwww.
    ..wwwww..`);
  const OPEN = art(`
    ......kk.kk.....
    ...kkkwwkwwk....
    ..kwwkwwkwwkkk..
    ..kwwkwwkwwkwwk.
    ..kwwkwwkwwkwwk.
    ..kwwkwwkwwkwwk.
    kkkwwwwwwwwwwwk.
    kwwkwwwwwwwwwwk.
    kwwwwwwwwwwwwwk.
    .kwwwwwwwwwwwwk.
    ..kwwwwwwwwwwk..
    ...kwwwwwwwwwk..
    ....kbbbbbbbk...
    ....kbbbbbbbk...
    ....kkkkkkkkk...`);
  const FIST = art(`
    ................
    ................
    ....kkkkkkkkk...
    ...kwwkwwkwwkk..
    ..kwwwkwwkwwkwk.
    .kkwwwkwwkwwkwk.
    kwwkkkkkkkkkwwk.
    kwwwwwwwwwkwwwk.
    .kwwwwwwwwkwwwk.
    ..kkkkkkkkwwwwk.
    ...kwwwwwwwwwk..
    ...kwwwwwwwwwk..
    ....kbbbbbbbk...
    ....kbbbbbbbk...
    ....kkkkkkkkk...`);
  // three by five, for the display of the button
  const GLYPH = {
    1: "26227", 2: "71747", 3: "71317", 4: "55711", 5: "74717", 6: "74757", 7: "71122",
    С: "74447", Г: "74444", О: "75557", Р: "75744", Е: "74647", Л: "35555", А: "75755", " ": "00000",
    B: "65656", U: "55557", R: "65655", N: "65555", T: "72222", O: "75557",
  };

  const hash = (x, y) => {
    let n = (x * 374761393 + y * 668265263) | 0;
    n = Math.imul(n ^ (n >>> 13), 1274126177);
    return ((n ^ (n >>> 16)) >>> 0) / 4294967296;
  };
  const noise = (x, y) => {
    const i = floor(x), j = floor(y), u = x - i, v = y - j, s = u * u * (3 - 2 * u), t = v * v * (3 - 2 * v);
    return (hash(i, j) * (1 - s) + hash(i + 1, j) * s) * (1 - t) + (hash(i, j + 1) * (1 - s) + hash(i + 1, j + 1) * s) * t;
  };

  return class World {
    constructor(canvas, { sprite, toys = false, night = false }) {
      Object.assign(this, { canvas, sprite, toys, night });
      this.box = canvas.parentElement;
      this.context = canvas.getContext("2d");
      this.hand = { x: -99, y: -99, vx: 0, vy: 0, down: false, here: false, seen: false };
      this.wave = { from: +night, to: +night, r: 1e4 };
      this.time = 0;
      this.text = "1";
      this.cap = 0;
      this.layout();
      this.listen();
    }

    layout() {
      const width = this.box.clientWidth, height = this.box.clientHeight;
      const cell = (this.cell = width < 620 ? max(2, floor(width / 96)) : width < 1000 ? 5 : width < 1750 ? 6 : 8);
      const W = (this.W = ceil(width / cell)), H = (this.H = ceil(height / cell));
      this.width = width;
      this.canvas.width = W;
      this.canvas.height = H;
      this.canvas.style.width = W * cell + "px";
      this.canvas.style.height = H * cell + "px";
      this.image = this.context.createImageData(W, H);
      this.screen = new Uint32Array(this.image.data.buffer);
      this.ground = H - (this.toys ? 5 : 3);
      this.solid = new Uint8Array(W * H);
      this.full = new Uint8Array(W * H);
      this.owner = new Int8Array(W * H);

      const w = (this.fw = (W >> 1) + 3), h = (this.fh = (H >> 1) + 3);
      for (const name of ["u", "v", "dye", "a", "b", "c"]) this[name] = new Float32Array(w * h);
      for (let j = 0; j < h; j++) for (let i = 0; i < w; i++) this.dye[j * w + i] = this.cloud(i, j);

      this.shape();
      this.bodies = [];
      this.toys && this.furnish();
      this.shake = this.flash = 0;
    }

    // ---- what the letters are made of

    shape() {
      const { W, ground } = this, cells = new Map();
      const put = (x, y, c, depth) => {
        for (let k = depth; k > 0; k--) if (!cells.has(`${x + k},${y - k}`)) cells.set(`${x + k},${y - k}`, 2);
        cells.set(`${x},${y}`, c);
      };
      if (this.toys) {
        const small = W < 130, unit = max(2, floor((small ? W - 3 : W * 0.67) / 31)), depth = max(2, round(unit * 0.55));
        let x0 = small ? (W - 30 * unit - depth) >> 1 : round(W * 0.045);
        const bottom = small ? round(ground * 0.56) : ground;
        this.word = { x: x0, w: 30 * unit, y: bottom - 10 * unit, small };
        const front = [];
        for (const letter of LETTERS) {
          letter.forEach((row, j) => [...row].forEach((c, i) => {
            if (c === "#") for (let y = 0; y < unit; y++) for (let x = 0; x < unit; x++) front.push([x0 + i * unit + x, bottom - (10 - j) * unit + y]);
          }));
          x0 += (letter[0].length + 1) * unit;
        }
        for (const [x, y] of front) put(x, y, -1, depth);
        for (const [x, y] of front) cells.set(`${x},${y}`, (y - bottom + 7 * unit) / (11 * unit) > BAYER[(y & 7) * 8 + (x & 7)] ? 1 : 0);
      } else {
        const rows = this.sprite.split("/"), size = W < 130 ? 1 : 2, side = rows[0].length * size;
        const column = this.box.querySelector("h1").parentElement.getBoundingClientRect();
        const x0 = round((column.right - this.box.getBoundingClientRect().left) / this.cell) - side - 1;
        rows.forEach((row, j) => [...row].forEach((c, i) => {
          if (c !== ".") for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) cells.set(`${x0 + i * size + x},${ground - (rows.length - j) * size + y}`, INK.indexOf(c));
        }));
      }

      const own = (this.own = cells.size), n = (this.n = own + (this.toys ? 1400 : 200));
      for (const name of ["x", "y", "vx", "vy", "hx", "hy", "wait"]) this["p" + name] = new Float32Array(n);
      this.pc = new Uint8Array(n);
      this.ps = new Uint8Array(n).fill(GONE);
      this.spare = own;
      let i = 0;
      for (const [key, c] of cells) {
        const [x, y] = key.split(",").map(Number);
        this.phx[i] = this.px[i] = x;
        this.phy[i] = this.py[i] = y;
        this.pc[i] = c;
        this.ps[i] = REST;
        if (!calm && !this.met) {
          // they come in from the ground, left to right
          this.ps[i] = HOME;
          this.px[i] = x + around(W * 0.25);
          this.py[i] = this.H + random() * 30;
          this.pvx[i] = around(60);
          this.pvy[i] = -60 - random() * 160;
          this.pwait[i] = -(x / W) * 0.7 - random() * 0.25;
        }
        i++;
      }
      this.met = true;
    }

    furnish() {
      const { W, ground, word } = this, width = 32;
      const right = word.small ? W - width - 6 : round((word.x + word.w + W - width) / 2) + 2;
      this.button = { w: width, h: 13, x: right, y: ground - 13 };
      this.add({ kind: "button", hw: width / 2, hh: 6.5, x: right + width / 2, y: ground - 6.5, still: true });
      this.add({ kind: "cap", hw: 9, hh: 2.5, x: right + width / 2, y: ground - 15.5, still: true });
      const at = word.small ? round(W * 0.5) : right + width / 2, length = word.small ? round(ground * 0.6) : round(ground * 0.3);
      this.lamp = { x: at, l: length, a: calm ? 0 : 0.3, w: 0 };
      const spots = word.small ? [W * 0.16, W * 0.42, W * 0.3] : [word.x + word.w * 0.14, word.x + word.w * 0.89, word.x + word.w * 0.44];
      const wait = calm ? 0 : 1.5;
      this.drop("crate", spots[0], wait);
      this.drop("bomb", spots[1], wait + 0.35);
      this.drop("bone", spots[2], wait + 0.7);
      if (!word.small) this.drop("crate", spots[1] - 4, wait + 1.2);
    }

    add(body) {
      const { hw, hh, r, still } = body, mass = still ? 0 : 1 / (r ? PI * r * r : 4 * hw * hh);
      const size = r ? (r * r) / 2 : (hw * hw + hh * hh) / 3;
      Object.assign(body, { a: body.a || 0, vx: 0, vy: 0, w: 0, im: mass * 100, ii: (mass * 100) / size, points: [] });
      if (r) for (let k = 0; k < 20; k++) body.points.push([cos((k * PI) / 10) * r, sin((k * PI) / 10) * r]);
      else for (const [sx, sy] of [[-1, -1], [1, -1], [1, 1], [-1, 1]]) {
        body.points.push([sx * hw, sy * hh]);
        for (const t of [-0.5, 0, 0.5]) body.points.push(sx === sy ? [t * hw, sy * hh] : [sx * hw, t * hh]);
      }
      this.bodies.push(body);
      return body;
    }

    drop(kind, x, wait) {
      const shapes = { crate: { art: CRATE, hw: 8, hh: 8 }, bomb: { art: BOMB, r: 7.5, oy: 1.5 }, bone: { art: BONE, hw: 11, hh: 4.5 } };
      const body = this.add({ kind, ...shapes[kind], x, y: -20, a: calm ? 0 : around(0.5), home: x, wait, fuse: 0 });
      body.w = calm ? 0 : around(2);
    }

    // ---- the cursor

    listen() {
      const hand = this.hand, place = (e) => {
        const r = this.canvas.getBoundingClientRect();
        hand.tx = (e.clientX - r.left) / this.cell;
        hand.ty = (e.clientY - r.top) / this.cell;
        if (!hand.here) Object.assign(hand, { x: hand.tx, y: hand.ty, vx: 0, vy: 0 });
        hand.here = hand.seen = true;
        hand.mouse = e.pointerType === "mouse";
      };
      this.box.addEventListener("pointermove", place);
      this.box.addEventListener("pointerleave", () => hand.down || (hand.here = false));
      this.box.addEventListener("pointerdown", (e) => {
        if (e.button || e.target.closest("a, button, h1, p")) return;
        place(e);
        hand.x = hand.tx;
        hand.y = hand.ty;
        this.grab();
        if (e.pointerType === "mouse") e.preventDefault();
      });
      const release = (e) => {
        if (!hand.down) return;
        this.release();
        if (e.pointerType !== "mouse") hand.here = false;
      };
      addEventListener("pointerup", release);
      addEventListener("pointercancel", release);
      addEventListener("pointermove", (e) => hand.down && place(e));
      // a finger on a thing moves the thing, anywhere else it scrolls the page
      this.box.addEventListener("touchstart", (e) => {
        const r = this.canvas.getBoundingClientRect(), t = e.touches[0];
        if (this.toys && this.find((t.clientX - r.left) / this.cell, (t.clientY - r.top) / this.cell, 3)) e.preventDefault();
      }, { passive: false });

      new ResizeObserver(() => {
        if (this.box.clientWidth !== this.width || ceil(this.box.clientHeight / this.cell) !== this.H) this.layout();
      }).observe(this.box);
      new IntersectionObserver(([e]) => {
        this.seen = e.isIntersecting;
        if (this.seen && !this.running) this.run();
      }).observe(this.canvas);
    }

    run() {
      this.running = true;
      let last = performance.now(), rest = 0;
      const frame = (now) => {
        if (!this.seen) return (this.running = false);
        rest = min(rest + (now - last) / 1000, 0.05);
        last = now;
        for (; rest >= 1 / 60; rest -= 1 / 60) this.step(1 / 60);
        this.draw();
        requestAnimationFrame(frame);
      };
      requestAnimationFrame(frame);
    }

    find(x, y, slack = 0) {
      return this.bodies.find((b) => !b.still && !(b.wait > 0) && this.distance(b, x, y)[0] < slack);
    }

    grab() {
      const hand = this.hand, { x, y } = hand;
      hand.down = true;
      if (!this.toys) return this.burst(x, y, 9, 90);
      const b = this.button, lamp = this.lamp;
      if (x > b.x - 2 && x < b.x + b.w + 2 && y > b.y - 8 && y < this.ground + 3) return this.press();
      const body = this.find(x, y, 2);
      if (body) {
        const c = cos(body.a), s = sin(body.a), dx = x - body.x, dy = y - body.y;
        hand.body = body;
        body.touched = true;
        hand.at = [dx * c + dy * s, dy * c - dx * s];
        if (body.kind === "bomb" && !body.fuse) body.fuse = 3;
      } else if (hypot(x - lamp.x - sin(lamp.a) * (lamp.l + 5), y - cos(lamp.a) * (lamp.l + 5)) < 12) hand.lamp = true;
      else hand.pull = true;
    }

    release() {
      const hand = this.hand;
      if (hand.pull) {
        for (let i = 0; i < this.n; i++) if (this.ps[i] === HELD) {
          const dx = this.px[i] - hand.x, dy = this.py[i] - hand.y, d = hypot(dx, dy) + 1;
          this.loosen(i, hand.vx * 0.9 + (dx / d) * 70 + around(25), hand.vy * 0.9 + (dy / d) * 70 - 25 + around(25));
        }
      }
      hand.down = hand.pull = hand.lamp = false;
      hand.body = null;
    }

    press() {
      if (this.cap > 0) return;
      this.cap = 0.35;
      this.onpress && this.onpress();
    }

    // The light reaches the far corners a moment later.
    light(on, text) {
      this.text = text;
      if (+!on !== this.wave.to) this.wave = { from: this.wave.to, to: +!on, r: calm ? 1e4 : 0 };
      this.night = !on;
    }

    pop() {
      const { x, l, a } = this.lamp;
      for (let k = 0; k < 70; k++) this.dust(x + sin(a) * (l + 9), cos(a) * (l + 9), around(90), -random() * 90 + 20, k % 3 ? 4 : 8, 1 + random());
    }

    // ---- loose pixels

    loosen(i, vx, vy) {
      if (this.ps[i] === GONE) return;
      this.ps[i] = LOOSE;
      this.pvx[i] = vx;
      this.pvy[i] = vy;
      this.pwait[i] = 1.1 + random() * 1.9;
    }

    dust(x, y, vx, vy, color, life) {
      const i = this.spare;
      this.spare = i + 1 < this.n ? i + 1 : this.own;
      this.px[i] = x;
      this.py[i] = y;
      this.pc[i] = color;
      this.ps[i] = LOOSE;
      this.pvx[i] = vx;
      this.pvy[i] = vy;
      this.pwait[i] = life;
    }

    burst(x, y, radius, power) {
      for (let i = 0; i < this.n; i++) {
        if (this.ps[i] === GONE) continue;
        const dx = this.px[i] - x, dy = this.py[i] - y, d = hypot(dx, dy);
        if (d > radius * (0.8 + random() * 0.3)) continue;
        const f = (power * (1.25 - d / radius)) / (d + 0.5);
        this.loosen(i, dx * f + around(power * 0.2), dy * f - power * 0.25 + around(power * 0.2));
      }
      this.splat(x, y, radius * 0.7, (dx, dy) => [dx * power * 0.12, dy * power * 0.12]);
    }

    explode(body) {
      const { x, y } = body;
      this.burst(x, y, 34, 210);
      for (let k = 0; k < 260; k++) {
        const a = random() * 2 * PI, v = 30 + random() * 190;
        this.dust(x, y, cos(a) * v, sin(a) * v - 30, [4, 4, 5, 3, 7][k % 5], 0.3 + random() * 1.3);
      }
      for (const b of this.bodies) {
        if (b.still || b === body) continue;
        const dx = b.x - x, dy = b.y - y, d = hypot(dx, dy) + 4, f = (4200 / (d * d)) * 12;
        if (d < 80) {
          b.vx += clamp((dx / d) * f, -170, 170);
          b.vy += clamp((dy / d) * f, -170, 170) - 30;
          b.w += around(14);
          b.touched = true;
          if (b.kind === "bomb" && !b.fuse) b.fuse = 0.5;
        }
      }
      this.lamp.w += clamp((this.lamp.x - x) * 0.05, -2.5, 2.5);
      this.shake = 1;
      this.flash = 1;
      if (this.hand.body === body) this.hand.body = null;
      Object.assign(body, { x: body.home, y: -24, vx: 0, vy: 0, w: around(2), fuse: 0, wait: 4, touched: false });
    }

    particles(dt) {
      const { W, H, ground, solid, full, owner, hand, px, py, pvx, pvy, phx, phy, ps, pwait } = this;
      const speed = hypot(hand.vx, hand.vy), near = 7;
      let held = 0;
      full.set(solid);
      solid.fill(0);
      for (let i = 0; i < this.n; i++) {
        const state = ps[i];
        if (state === GONE) continue;
        if (state === REST) {
          let tx = phx[i], ty = phy[i];
          if (hand.here) {
            const dx = tx - hand.x, dy = ty - hand.y, d = hypot(dx, dy);
            if (d < near && !hand.body) {
              const f = (1 - d / near) ** 2 * 5;
              tx += (dx / (d + 0.1)) * f;
              ty += (dy / (d + 0.1)) * f;
              if (speed > 70 && random() < speed / 900) {
                this.loosen(i, hand.vx * (0.3 + random() * 0.4) + around(20), hand.vy * 0.5 - random() * 40);
                continue;
              }
            }
            if (hand.pull && d < 30 && random() < 0.05 * (1 - d / 30)) {
              ps[i] = HELD;
              pvx[i] = pvy[i] = 0;
              continue;
            }
          }
          px[i] += (tx - px[i]) * 0.3;
          py[i] += (ty - py[i]) * 0.3;
          const k = phy[i] * W + phx[i];
          if (phx[i] >= 0 && phx[i] < W && phy[i] >= 0) solid[k] = 1;
        } else if (state === HELD) {
          const dx = hand.x - px[i], dy = hand.y - py[i], d = hypot(dx, dy) + 0.1, orbit = 5 + (i % 9);
          const pull = (d - orbit) * 40;
          pvx[i] = (pvx[i] + ((dx / d) * pull - (dy / d) * 260) * dt) * 0.93;
          pvy[i] = (pvy[i] + ((dy / d) * pull + (dx / d) * 260) * dt) * 0.93;
          px[i] += pvx[i] * dt + hand.vx * dt * 0.8;
          py[i] += pvy[i] * dt + hand.vy * dt * 0.8;
          held++;
        } else if (state === HOME) {
          if ((pwait[i] += dt) < 0) continue;
          const dx = phx[i] - px[i], dy = phy[i] - py[i], d = hypot(dx, dy);
          if (d < 1.2) {
            ps[i] = REST;
            continue;
          }
          const k = min(pwait[i] * 90, 160), damp = 1 - min(0.9, (3 + pwait[i] * 9) * dt);
          pvx[i] = (pvx[i] + dx * k * dt) * damp;
          pvy[i] = (pvy[i] + dy * k * dt) * damp;
          px[i] += pvx[i] * dt;
          py[i] += pvy[i] * dt;
        } else {
          if ((pwait[i] -= dt) < 0) {
            ps[i] = i < this.own ? HOME : GONE;
            pwait[i] = 0;
            continue;
          }
          if (hand.pull) {
            const dx = hand.x - px[i], dy = hand.y - py[i];
            if (dx * dx + dy * dy < 900) {
              if (i < this.own) ps[i] = HELD;
              else pvx[i] += dx * 20 * dt, pvy[i] += dy * 20 * dt;
              continue;
            }
          }
          pvy[i] += GRAVITY * dt;
          let x = px[i] + pvx[i] * dt, y = py[i] + pvy[i] * dt;
          if (x < 0 || x >= W) {
            pvx[i] *= -0.5;
            x = clamp(x, 0, W - 1);
          }
          const cx = x | 0, cy = y | 0;
          if (cy >= ground || (cy >= 0 && full[cy * W + cx])) {
            const row = min(cy, ground - 1) * W, side = random() < 0.5 ? 1 : -1;
            if (cy < ground && pvy[i] > 0 && cx + side >= 0 && cx + side < W && !full[row + cx + side]) x = cx + side + 0.5;
            else {
              pvy[i] *= abs(pvy[i]) > 30 ? -0.32 : 0;
              pvx[i] *= 0.6;
              x = px[i];
              y = min(py[i], ground - 1);
            }
          }
          px[i] = x;
          py[i] = y;
          const k = (y | 0) * W + (x | 0);
          if (y >= 0 && y < H) {
            const b = owner[k] >= 0 && this.bodies[owner[k]];
            if (b && !b.still) {
              pvx[i] = b.vx * 0.7 + (x - b.x) * 4;
              pvy[i] = b.vy * 0.5 - 25;
            }
            full[k] = 1;
          }
        }
      }
      this.held = held;
    }

    // ---- things

    distance(b, x, y) {
      const dx = x - b.x, dy = y - b.y;
      if (b.r) {
        const d = hypot(dx, dy) + 1e-6;
        return [d - b.r, dx / d, dy / d];
      }
      const c = cos(b.a), s = sin(b.a), lx = dx * c + dy * s, ly = dy * c - dx * s;
      const ox = abs(lx) - b.hw, oy = abs(ly) - b.hh;
      const [nx, ny] = ox > oy ? [lx < 0 ? -1 : 1, 0] : [0, ly < 0 ? -1 : 1];
      return [max(ox, oy), nx * c - ny * s, nx * s + ny * c];
    }

    // An impulse at a point that stops a from moving against the normal. b may be nothing: the ground.
    hit(a, b, x, y, nx, ny, depth, give = 1) {
      const ax = x - a.x, ay = y - a.y, bx = b ? x - b.x : 0, by = b ? y - b.y : 0;
      const ima = a.im, imb = b ? b.im : 0, iia = a.ii, iib = b ? b.ii : 0;
      const vx = a.vx - a.w * ay - (b ? b.vx - b.w * by : 0), vy = a.vy + a.w * ax - (b ? b.vy + b.w * bx : 0);
      const vn = vx * nx + vy * ny;
      if (vn < 0) {
        const mass = (rx, ry, dx, dy) => (rx * dy - ry * dx) ** 2;
        const jn = ((-vn * (vn < -25 ? 1.25 : 1)) / (ima + imb + iia * mass(ax, ay, nx, ny) + iib * mass(bx, by, nx, ny))) * give;
        const tx = -ny, ty = nx, vt = vx * tx + vy * ty;
        const jt = clamp(-vt / (ima + imb + iia * mass(ax, ay, tx, ty) + iib * mass(bx, by, tx, ty)), -jn * 0.55, jn * 0.55);
        const jx = nx * jn + tx * jt, jy = ny * jn + ty * jt;
        a.vx += jx * ima;
        a.vy += jy * ima;
        a.w += (ax * jy - ay * jx) * iia;
        if (b) {
          b.vx -= jx * imb;
          b.vy -= jy * imb;
          b.w -= (bx * jy - by * jx) * iib;
        }
      }
      const push = (max(0, depth - 0.08) * 0.35) / (ima + imb);
      a.x += nx * push * ima;
      a.y += ny * push * ima;
      if (b) {
        b.x -= nx * push * imb;
        b.y -= ny * push * imb;
      }
      return -vn;
    }

    move(dt) {
      const { W, ground, hand, solid } = this;
      for (const b of this.bodies) {
        if (b.still) continue;
        if (b.wait > 0) {
          b.wait -= dt;
          continue;
        }
        if (b.fuse && (b.fuse -= dt) <= 0) {
          this.explode(b);
          continue;
        }
        b.vy += GRAVITY * dt;
        b.vx *= 0.9995;
        b.w *= b.r ? 0.994 : 0.997;
        if (hand.body === b) {
          const c = cos(b.a), s = sin(b.a), [lx, ly] = hand.at, rx = lx * c - ly * s, ry = lx * s + ly * c;
          let wx = (hand.x - b.x - rx) * 22 - (b.vx - b.w * ry), wy = (hand.y - b.y - ry) * 22 - (b.vy + b.w * rx);
          const jx = wx / (b.im + b.ii * ry * ry), jy = wy / (b.im + b.ii * rx * rx), limit = min(1, (420 / b.im) / (hypot(jx, jy) + 1e-6));
          b.vx += jx * limit * b.im;
          b.vy += jy * limit * b.im;
          b.w = (b.w + (rx * jy - ry * jx) * limit * b.ii) * 0.96;
        }
        const fast = hypot(b.vx, b.vy);
        if (fast > 420) b.vx *= 420 / fast, b.vy *= 420 / fast;
        b.w = clamp(b.w, -25, 25);
        b.x += b.vx * dt;
        b.y += b.vy * dt;
        b.a += b.w * dt;

        const c = cos(b.a), s = sin(b.a);
        for (const [lx, ly] of b.points) {
          const x = b.x + lx * c - ly * s, y = b.y + lx * s + ly * c;
          if (y > ground) this.land(b, this.hit(b, null, x, y, 0, -1, y - ground));
          if (x < 0) this.hit(b, null, x, y, 1, 0, -x);
          if (x > W) this.hit(b, null, x, y, -1, 0, x - W);
          const i = x | 0, j = y | 0;
          if (j > 1 && j < ground && i > 1 && i < W - 2 && solid[j * W + i]) {
            let nx = 0, ny = 0;
            for (let v = -2; v <= 2; v++) for (let u = -2; u <= 2; u++) if (solid[(j + v) * W + i + u]) nx -= u, ny -= v;
            const d = hypot(nx, ny);
            if (!d) continue;
            nx /= d;
            ny /= d;
            const vx = b.vx - b.w * (y - b.y), vy = b.vy + b.w * (x - b.x), into = -(vx * nx + vy * ny), breaks = into > (b.touched ? 75 : 210);
            if (breaks) this.smash(x, y, 2 + into / 40, vx, vy);
            this.land(b, this.hit(b, null, x, y, nx, ny, 0.7, breaks ? 0.35 : 1));
          }
          for (const o of this.bodies) {
            if (o === b || o.wait > 0 || abs(o.x - b.x) + abs(o.y - b.y) > 60) continue;
            const [d, nx, ny] = this.distance(o, x, y);
            if (d >= 0) continue;
            const force = this.hit(b, o, x, y, nx, ny, -d);
            this.land(b, force);
            if (o.kind === "cap" && ny < -0.7 && force > 30) this.press();
          }
        }
      }
    }

    land(body, force) {
      if (force > 130 && body.touched && body.kind === "bomb" && !body.fuse) body.fuse = 1;
    }

    smash(x, y, radius, vx, vy) {
      for (let i = 0; i < this.own; i++) {
        if (this.ps[i] !== REST) continue;
        const d = hypot(this.phx[i] - x, this.phy[i] - y);
        if (d < radius + around(1)) this.loosen(i, vx * (0.3 + random() * 0.5) + around(40), vy * (0.3 + random() * 0.4) - random() * 50);
      }
    }

    swing(dt) {
      const lamp = this.lamp, hand = this.hand;
      const x = lamp.x + sin(lamp.a) * (lamp.l + 5), y = cos(lamp.a) * (lamp.l + 5);
      if (hand.lamp) {
        const a = clamp(atan2(hand.x - lamp.x, max(hand.y, 2)), -1.1, 1.1);
        lamp.w += ((a - lamp.a) * 300 - lamp.w * 24) * dt;
      } else {
        if (hand.here && hypot(hand.x - x, hand.y - y) < 12) lamp.w += (hand.vx / lamp.l) * 0.12;
        lamp.w += (-(GRAVITY * 0.55) / (lamp.l + 5)) * sin(lamp.a) * dt;
        lamp.w *= 0.993;
      }
      lamp.w = clamp(lamp.w, -4, 4);
      lamp.a += lamp.w * dt;
      if (abs(lamp.a) > 1) lamp.a = clamp(lamp.a, -1, 1), (lamp.w *= -0.3);
    }

    // ---- the sky: a small fluid that carries the clouds

    cloud(i, j) {
      const drift = calm ? 0 : this.time * 0.05, x = i * 0.045 - drift, y = j * 0.1;
      const n = noise(x, y + 7) * 0.58 + noise(x * 2.3 + 9, y * 2.1) * 0.28 + noise(x * 5.1, y * 4.6 + 3) * 0.14;
      return clamp((n - 0.47) * 5.5, 0, 1);
    }

    splat(x, y, radius, force) {
      const { fw, fh, u, v } = this, cx = x / 2 + 1, cy = y / 2 + 1, r = radius / 2 + 1;
      for (let j = max(1, floor(cy - r)); j <= min(fh - 2, cy + r); j++) for (let i = max(1, floor(cx - r)); i <= min(fw - 2, cx + r); i++) {
        const d = hypot(i - cx, j - cy) / r;
        if (d >= 1) continue;
        const [fx, fy] = force(i - cx, j - cy), k = j * fw + i, f = (1 - d) * (1 - d);
        u[k] += fx * f;
        v[k] += fy * f;
      }
    }

    carry(from, to, dt, drift, keep) {
      const { fw, fh, u, v } = this;
      for (let j = 1; j < fh - 1; j++) for (let i = 1; i < fw - 1; i++) {
        const k = j * fw + i, x = clamp(i - (u[k] + drift) * dt, 0, fw - 1.01), y = clamp(j - v[k] * dt, 0, fh - 1.01);
        const a = x | 0, b = y | 0, s = x - a, t = y - b, q = b * fw + a;
        to[k] = ((from[q] * (1 - s) + from[q + 1] * s) * (1 - t) + (from[q + fw] * (1 - s) + from[q + fw + 1] * s) * t) * keep;
      }
    }

    flow(dt) {
      const { fw, fh, hand, a, b, c } = this;
      if (hand.here && hypot(hand.vx, hand.vy) > 4) this.splat(hand.x, hand.y, 9, () => [hand.vx * 0.09, hand.vy * 0.09]);
      if (hand.pull) this.splat(hand.x, hand.y, 30, (x, y) => [-x * 0.25 - y * 0.5, -y * 0.25 + x * 0.5]);
      this.carry(this.u, a, dt, 0, 0.988);
      this.carry(this.v, b, dt, 0, 0.988);
      [this.u, this.a] = [a, this.u];
      [this.v, this.b] = [b, this.v];
      const { u, v } = this;
      c.fill(0);
      for (let n = 0; n < 9; n++) for (let j = 1; j < fh - 1; j++) for (let i = 1; i < fw - 1; i++) {
        const k = j * fw + i;
        c[k] += ((c[k - 1] + c[k + 1] + c[k - fw] + c[k + fw] - (u[k + 1] - u[k - 1] + v[k + fw] - v[k - fw]) * 0.5) * 0.25 - c[k]) * 1.5;
      }
      for (let j = 1; j < fh - 1; j++) for (let i = 1; i < fw - 1; i++) {
        const k = j * fw + i;
        u[k] -= (c[k + 1] - c[k - 1]) * 0.5;
        v[k] -= (c[k + fw] - c[k - fw]) * 0.5;
      }
      const spare = this.a;
      spare.set(this.dye);
      this.carry(this.dye, spare, dt, calm ? 0 : 1.1, 1);
      [this.dye, this.a] = [spare, this.dye];
      // torn clouds grow back, a quarter of the rows each time
      const phase = (this.count = (this.count | 0) + 1) & 3;
      for (let j = phase; j < fh; j += 4) for (let i = 0; i < fw; i++) {
        const k = j * fw + i, edge = i < 2 || i > fw - 3 || j < 1 || j > fh - 2;
        this.dye[k] += (this.cloud(i, j) - this.dye[k]) * (edge ? 1 : 0.035);
      }
    }

    step(dt) {
      const hand = this.hand;
      this.time += dt;
      if (hand.here) {
        const x = hand.x, y = hand.y;
        hand.x += (hand.tx - x) * 0.55;
        hand.y += (hand.ty - y) * 0.55;
        hand.vx += (clamp((hand.x - x) / dt, -500, 500) - hand.vx) * 0.5;
        hand.vy += (clamp((hand.y - y) / dt, -500, 500) - hand.vy) * 0.5;
      }
      this.flow(dt);
      this.particles(dt);
      if (this.toys) {
        for (let k = 0; k < 4; k++) this.move(dt / 4);
        this.swing(dt);
        this.cap = max(0, this.cap - dt);
        for (const b of this.bodies) if (b.fuse) {
          const c = cos(b.a), s = sin(b.a);
          this.dust(b.x + 9 * s, b.y - 9 * c, around(30) + b.vx * 0.3, -20 - random() * 30, random() < 0.5 ? 5 : 4, 0.25);
        }
      }
      this.wave.r += dt * 420;
      this.shake *= 0.9;
      this.flash *= 0.8;
    }

    // ---- drawing

    dark(x, y) {
      const w = this.wave, lx = this.toys ? this.lamp.x : 0, ly = this.toys ? this.lamp.l : 0;
      return hypot(x - lx, y - ly) + BAYER[(y & 7) * 8 + (x & 7)] * 26 < w.r ? w.to : w.from;
    }

    draw() {
      const { W, H, screen, ground, dye, fw, wave, owner, toys } = this, lamp = this.lamp;
      const moving = wave.r < W + H + 40, star = this.time * 1.5;
      const lx = toys ? lamp.x + sin(lamp.a) * (lamp.l + 8) : 0, ly = toys ? cos(lamp.a) * (lamp.l + 8) : 0;
      let night = wave.to;
      for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
        const k = y * W + x, cut = BAYER[(y & 7) * 8 + (x & 7)];
        if (moving) night = this.dark(x, y);
        if (y >= ground) {
          screen[k] = y === ground && night === 0 ? COLORS[0][9] : y === ground ? COLORS[1][9] : GROUND[night];
          continue;
        }
        const i = x >> 1, j = y >> 1, s = (x & 1) * 0.5, t = (y & 1) * 0.5, q = (j + 1) * fw + i + 1;
        const cloud = (dye[q] * (1 - s) + dye[q + 1] * s) * (1 - t) + (dye[q + fw] * (1 - s) + dye[q + fw + 1] * s) * t;
        let level = (y / ground) * 1.7 - 0.2 + cloud * 2.6 + this.flash * 2;
        if (toys && !night && y > ly) {
          const beam = (y - ly) * 0.52 + 10 - abs(x - lx - (y - ly) * sin(lamp.a));
          if (beam > 0) level += min(beam * 0.12, 1.1);
        }
        screen[k] = SKY[night][clamp(floor(level + cut), 0, 4)];
        if (night && cloud < 0.15 && hash(x, y) > 0.9935 && sin(star + hash(y, x) * 40) > -0.5) screen[k] = STAR;
      }

      owner.fill(-1);
      if (toys) this.drawLamp(lx, ly);
      this.drawParticles(0, this.own);
      if (toys) {
        this.drawButton();
        this.bodies.forEach((b, n) => b.still || b.wait > 0 || this.drawBody(b, n));
      }
      this.drawParticles(this.own, this.n);
      if (toys && this.hand.here && this.hand.mouse) this.drawHand();
      const jump = round(around(this.shake * 3));
      this.context.putImageData(this.image, jump, round(around(this.shake * 3)));
    }

    set(x, y, color) {
      if (x >= 0 && x < this.W && y >= 0 && y < this.H) this.screen[y * this.W + x] = COLORS[this.wave.r > 900 ? this.wave.to : this.dark(x, y)][color];
    }

    drawParticles(from, to) {
      for (let i = from; i < to; i++) if (this.ps[i] !== GONE) this.set(round(this.px[i]), round(this.py[i]), this.pc[i]);
    }

    drawBody(b, n) {
      const { art } = b, c = cos(b.a), s = sin(b.a), reach = hypot(art.w, art.h) / 2 + 2, blink = b.fuse && (b.fuse * (b.fuse < 1 ? 8 : 3)) % 1 < 0.5;
      for (let y = floor(b.y - reach); y <= b.y + reach; y++) for (let x = floor(b.x - reach); x <= b.x + reach; x++) {
        const dx = x + 0.5 - b.x, dy = y + 0.5 - b.y;
        const u = floor(dx * c + dy * s + art.w / 2), v = floor(dy * c - dx * s + art.h / 2 + (b.oy || 0));
        if (u < 0 || v < 0 || u >= art.w || v >= art.h) continue;
        let color = art.px[v * art.w + u];
        if (color < 0) continue;
        if (b.kind === "bomb" && blink && (color === 5 || color === 1)) color = color === 5 ? 4 : 5;
        this.set(x, y, color);
        if (x >= 0 && x < this.W && y >= 0 && y < this.H) this.owner[y * this.W + x] = n;
      }
    }

    drawLamp(lx, ly) {
      const { x, l, a } = this.lamp, c = cos(a), s = sin(a), on = !this.night;
      for (let k = 0; k < l; k++) this.set(round(x + s * k), round(c * k), 0);
      for (let v = floor(ly - 20); v < ly + 20; v++) for (let u = floor(lx - 20); u < lx + 20; u++) {
        const dx = u - x, dy = v, across = dx * c - dy * s, along = dx * s + dy * c - l;
        let p = -1, i = round(across + 10), j = floor(along);
        if (i >= 0 && i < SHADE.w && j >= 0 && j < SHADE.h) p = SHADE.px[j * SHADE.w + i];
        i = round(across + 4);
        if (p < 0 && i >= 0 && i < BULB.w && j >= SHADE.h && j < SHADE.h + BULB.h && BULB.px[(j - SHADE.h) * BULB.w + i] >= 0) p = on ? 4 : 9;
        if (p >= 0) this.set(u, v, p);
      }
    }

    drawButton() {
      const { x, y, w, h } = this.button, down = this.cap > 0.18 ? 3 : 0, middle = x + w / 2;
      for (let j = down; j < 6; j++) {
        const half = j === 0 || (down && j === down) ? 7 : 9;
        for (let i = -half; i < half; i++) this.set(middle + i, y - 6 + j, i === -half || i === half - 1 || j === down ? 7 : j === down + 1 && i < 3 ? 4 : j > 3 ? 6 : 5);
      }
      for (let j = 0; j < h; j++) for (let i = 0; i < w; i++) {
        const edge = !i || !j || i === w - 1;
        this.set(x + i, y + j, edge ? 7 : i > 2 && i < w - 3 && j > 1 && j < 11 ? 7 : j > 10 ? 3 : 4);
      }
      const text = this.text.toUpperCase(), room = w - 8, wide = text.length * 4 - 1;
      const shift = wide > room ? room - (floor(this.time * 14) % (wide + room)) : (room - wide) >> 1;
      [...text].forEach((letter, n) => {
        const glyph = GLYPH[letter] || "00000";
        for (let j = 0; j < 5; j++) for (let i = 0; i < 3; i++) {
          const at = shift + n * 4 + i;
          if ((glyph[j] >> (2 - i)) & 1 && at >= 0 && at < room) this.set(x + 4 + at, y + 4 + j, 8);
        }
      });
    }

    drawHand() {
      const { hand } = this, art = hand.down ? FIST : OPEN, x0 = round(hand.x) - 8, y0 = round(hand.y) - 8;
      for (let y = 0; y < art.h; y++) for (let x = 0; x < art.w; x++) {
        const c = art.px[y * art.w + x];
        if (c >= 0) this.set(x0 + x, y0 + y, c);
      }
    }
  };
})();
