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

// Home: every press shows what the simulator recorded for it when the page was built.
const hero = document.querySelector(".hero");
if (hero) {
  const presses = JSON.parse(document.getElementById("presses").textContent);
  const press = hero.querySelector(".press"), scene = hero.querySelector(".scene"), label = scene.querySelector(".label");
  const calls = all(".calls li", hero), lines = all(".code span[data-l]", hero);
  const names = [press.textContent, press.dataset.again];
  let at = 0;

  function show() {
    const now = presses[at];
    hero.classList.toggle("off", !now.on);
    label.textContent = now.label;
    label.setAttribute("font-size", now.label.length > 3 ? 21 : 46);
    hero.querySelector(".count").textContent = now.calls.length;
    for (const li of calls) {
      li.classList.remove("ran");
      li.querySelector("output").textContent = "";
    }
    for (const [list, n, value] of now.calls) {
      const li = hero.querySelector(`[data-c="${list}-${n}"]`);
      li.classList.add("ran");
      li.querySelector("output").textContent = value;
    }
    press.textContent = names[at === presses.length - 1 ? 1 : 0];
  }
  press.onclick = scene.onclick = () => {
    at = (at + 1) % presses.length;
    scene.classList.add("down");
    setTimeout(() => scene.classList.remove("down"), 130);
    show();
  };
  show();

  const mark = (line) => {
    for (const e of [...calls, ...lines]) e.classList.toggle("hot", line !== undefined && e.dataset.l === line);
  };
  for (const e of [...calls, ...lines]) {
    e.onmouseenter = () => mark(calls.some((c) => c.dataset.l === e.dataset.l) ? e.dataset.l : undefined);
    e.onmouseleave = () => mark();
  }
}
