const all = (selector, root = document) => [...root.querySelectorAll(selector)];

for (const button of all(".copy")) {
  const name = button.textContent;
  button.onclick = async () => {
    const pre = button.parentElement.querySelector("pre");
    const lines = all("span[data-l] > code", pre);
    const text = lines.length ? lines.map((l) => l.textContent.trimEnd()).join("\n") : pre.textContent;
    await navigator.clipboard.writeText(text + "\n");
    button.textContent = "✓";
    setTimeout(() => (button.textContent = name), 1200);
  };
}

// The chosen language is kept for every page.
function choose(language) {
  for (const tabs of all(".tabs")) {
    if (!tabs.querySelector(`[role=tab][data-t="${language}"]`)) continue;
    for (const tab of all("[role=tab]", tabs)) tab.setAttribute("aria-selected", tab.dataset.t === language);
    for (const panel of all("[role=tabpanel]", tabs)) panel.hidden = panel.dataset.t !== language;
  }
}
for (const tab of all("[role=tab]")) {
  tab.onclick = () => {
    const before = tab.getBoundingClientRect().top;
    choose(tab.dataset.t);
    scrollBy(0, tab.getBoundingClientRect().top - before);
    try { localStorage.language = tab.dataset.t; } catch {}
  };
}
try { if (localStorage.language) choose(localStorage.language); } catch {}

const menu = document.querySelector(".menu");
if (menu && matchMedia("(max-width: 860px)").matches) menu.open = false;

const canvas = document.querySelector(".sky canvas"), home = document.getElementById("presses");
const page = document.documentElement.classList, title = document.querySelector(".title h1");
const keep = (where, name, value) => { try { where[name] = value; } catch {} };
let before = {};
try { before = JSON.parse(sessionStorage.sky || "{}"); } catch {}

const world = new World(canvas, {
  sprite: canvas.dataset.sprite,
  toys: !!home,
  night: page.contains("night"),
  time: before.time,
  whole: !home && !!before.sprite,
});

// From page to page the sky goes on, and the pixels of one title build the next.
if (title) {
  const show = () => page.remove("morph");
  if (page.contains("morph")) {
    setTimeout(show, 2500);
    const { fontWeight, fontSize, fontFamily } = getComputedStyle(title);
    document.fonts.load(`${fontWeight} ${fontSize} ${fontFamily}`, title.textContent).then(() => world.morph(before, title, show)).catch(show);
  }
  addEventListener("pageshow", (e) => e.persisted && show());
}
addEventListener("pagehide", () => {
  const sky = { time: world.time };
  if (title) Object.assign(sky, { sprite: canvas.dataset.sprite, points: world.squares(title) });
  keep(sessionStorage, "sky", JSON.stringify(sky));
});

// Home: every press shows what the simulator recorded for it when the page was built.
// The lamp is the light switch of the whole site.
if (home) {
  const presses = JSON.parse(home.textContent), press = document.querySelector(".press");
  const calls = all(".work .calls li"), lines = all(".work .code span[data-l]");
  const names = [press.textContent, press.dataset.again], untouched = { calls: [], on: false, label: "0" };
  let at = page.contains("night") ? -1 : 0, timers = [];

  function show(slow) {
    const now = presses[at] || untouched;
    timers.forEach(clearTimeout);
    timers = [];
    for (const li of calls) {
      li.classList.remove("ran", "now");
      li.querySelector("output").textContent = "";
    }
    now.calls.forEach(([list, n, value], i) => {
      const li = document.querySelector(`[data-c="${list}-${n}"]`);
      const run = () => {
        li.classList.add("ran", "now");
        li.querySelector("output").textContent = value;
        timers.push(setTimeout(() => li.classList.remove("now"), 160));
      };
      slow ? timers.push(setTimeout(run, i * 45)) : (run(), li.classList.remove("now"));
    });
    document.querySelector(".count").textContent = now.calls.length;
    page.toggle("night", !now.on);
    press.textContent = names[at === presses.length - 1 ? 1 : 0];
    world.light(now.on, now.label);
  }
  world.onpress = () => {
    at = (at + 1) % presses.length;
    show(true);
    keep(localStorage, "light", +presses[at].on);
    if (at === presses.length - 1) world.pop();
  };
  press.onclick = () => world.press();
  show();

  const mark = (line) => {
    for (const e of [...calls, ...lines]) e.classList.toggle("hot", line !== undefined && e.dataset.l === line);
  };
  for (const e of [...calls, ...lines]) {
    e.onmouseenter = () => mark(calls.some((c) => c.dataset.l === e.dataset.l) ? e.dataset.l : undefined);
    e.onmouseleave = () => mark();
  }
}
