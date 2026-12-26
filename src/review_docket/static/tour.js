// A pull request's Tour tab: a guided tour of it, one step at a time (see tour.py), or the way to make one.
//
// The whole tour is on the page as the server drew it, one section for the start and one for each step, and this shows
// one section at a time, by the address's #at-3. While Claude is still writing it, this asks for the page's contents
// again whenever there is more, and takes in only the sections that have changed: the one you are reading stays put.
//
// Nothing here makes markup of what Claude wrote. The server escapes it, and the map is drawn out of text and lines.
(() => {
  "use strict";

  const root = document.getElementById("tour");
  if (!root) return;
  const inDesktop = window.reviewDocketDesktop === true;
  const id = root.dataset.id;
  const address = `/pr/${encodeURIComponent(id)}/tour`;
  const WRITING = 2000;        // milliseconds between looks while a tour is being made
  const RESTING = 20000;       // and while none is, for one started somewhere else
  const SMALLEST = 0.8;        // of its own size: a map that would have to be smaller to fit is a list of its arrows
  const LINE = 16;             // characters in a line of what an arrow says, where a word allows it

  let tour = root.querySelector(".tour");
  let parts = partsOf(tour);
  let seen = "";               // the session whose tour you are known to have looked at

  // The parts of the page that come and go by themselves, by name, each as the server last sent it.
  function partsOf(whole) {
    const found = new Map();
    for (const part of whole.children) found.set(part.id || part.className.split(" ")[0], { part, sent: part.outerHTML });
    return found;
  }

  const sections = () => [...tour.querySelectorAll(":scope > .tour-page")];
  const steps = () => sections().length - 1;

  function say(text) {
    const line = document.getElementById("notice");
    line.textContent = text;
    line.hidden = !text;
  }

  // Tell the window that something changed, for its other pages: the list has this pull request's row.
  function tellWindow() {
    if (inDesktop) location.assign("/shell/changed?");
  }

  async function send(action, fields = {}) {
    try {
      const response = await fetch(action, {
        method: "POST",
        headers: { "X-Requested-With": "fetch", "Content-Type": "application/x-www-form-urlencoded" },
        body: new URLSearchParams(fields),
      });
      if (response.ok) return true;
      say((await response.text()).slice(0, 600) || `The server answered ${response.status}.`);
    } catch {
      say("Could not reach the app. Is it still running?");
    }
    return false;
  }

  // --------------------------------------------------------- one at a time

  // Which section the address names, if the tour has it: 0 is its start. The address has a form that no part of the page
  // has for its id, or the browser would scroll to that part itself, under the bar, whenever the page is laid out anew.
  function wanted() {
    const number = Number(/^#at-(\d+)$/.exec(location.hash)?.[1] ?? 0);
    return number <= steps() ? number : 0;
  }

  function show({ top = false } = {}) {
    if (!sections().length) return;
    const at = wanted();
    for (const section of sections()) section.hidden = Number(section.dataset.step) !== at;
    for (const dot of tour.querySelectorAll(".tour-dot")) {
      if (Number(dot.dataset.go) === at) dot.setAttribute("aria-current", "step");
      else dot.removeAttribute("aria-current");
    }
    const section = here();
    tour.querySelector(".tour-at").textContent = at ? `Step ${at} of ${steps()}` : "";
    tour.querySelector("[data-turn='-1']").disabled = at === 0;
    tour.querySelector("[data-turn='1']").disabled = at === steps();
    // How many questions there are here, whether they are on show or not, so that you know if there is anything to see.
    const count = Number(section.dataset.asks);
    tour.querySelector("[data-ask-count]").textContent = count;
    tour.querySelector(".tour-questions").classList.toggle("has-none", count === 0);
    const done = section.querySelector("[data-done]");
    if (done) done.textContent = "read" in section.dataset ? "Mark as not read" : at === steps() ? "Mark as read" : "Mark as read and go on";
    if (at === 0) drawMap();
    if (top) window.scrollTo(0, 0);
  }

  const here = () => tour.querySelector(`.tour-page[data-step="${wanted()}"]`);

  function go(number) {
    const hash = `#at-${number}`;
    if (location.hash === hash) show({ top: true });
    else location.hash = hash;             // and hashchange shows it, so that the browser's own Back works too
  }

  window.addEventListener("hashchange", () => show({ top: true }));

  root.addEventListener("click", (event) => {
    // A page of GitHub's that is not the pull request's, such as a file as it was at a commit, opens in a tab of your own
    // in the window, as a link Claude prints in a terminal does. The rest of the links app.js knows what to do with.
    const link = event.target.closest("a[target='_blank']:not([data-beside], [data-terminal])");
    if (link && inDesktop && event.button === 0 && !event.ctrlKey && !event.metaKey && !event.shiftKey) {
      event.preventDefault();
      location.assign(`/shell/link?${new URLSearchParams({ id, url: link.href })}`);
      return;
    }
    const button = event.target.closest("button");
    if (!button) return;
    if (button.dataset.go) go(Number(button.dataset.go));
    else if (button.dataset.turn) go(wanted() + Number(button.dataset.turn));
    else if ("questionsSwitch" in button.dataset) switchQuestions(button);
    else if ("closeItem" in button.dataset) toggle(button.closest(".tour-item"));
    else if ("done" in button.dataset) mark();
  });

  // ------------------------------------------------------------- your marks

  async function mark() {
    const section = here();
    const number = wanted();
    const read = !("read" in section.dataset);
    if (!(await send(`${address}/marks`, { session: tour.dataset.session, step: section.dataset.mark, read: read ? "1" : "0" }))) return;
    if (read) section.dataset.read = "";
    else delete section.dataset.read;
    for (const place of tour.querySelectorAll(`[data-go="${number}"].tour-dot, [data-go="${number}"].tour-row`)) place.classList.toggle("is-read", read);
    const count = sections().filter((each) => "read" in each.dataset).length;
    tour.querySelector("[data-read-count]").textContent = `${count} of ${steps()} read`;
    if (read && number < steps()) go(number + 1);
    else show();
  }

  // Do something that changes how much is on the page, and leave `steady` where it is on the screen, however much comes
  // or goes above it.
  function holding(steady, change) {
    const was = steady?.getBoundingClientRect().top;
    change();
    if (steady) window.scrollBy(0, steady.getBoundingClientRect().top - was);
  }

  // Open an item of a step, or close it to the line that says what it is.
  function setItem(item, closed) {
    if (closed) item.dataset.closed = "";
    else delete item.dataset.closed;
    item.querySelector("[data-close-item]").setAttribute("aria-expanded", String(!closed));
  }

  // As you ask, by hand. Its heading stays under the pointer. Where the heading was stuck under the bar, with the item's
  // lines going by behind it, the item's top comes to the heading and not the other way round, so that the line that says
  // what it is can be seen, too.
  function toggle(item) {
    const closed = !("closed" in item.dataset);
    const was = item.querySelector("header").getBoundingClientRect().top;
    setItem(item, closed);
    window.scrollBy(0, item.getBoundingClientRect().top + item.clientTop - was);      // the heading is inside its border
    delete item.dataset.reopened;            // you have said how you want this one, so the questions leave it so
    send(`${address}/marks`, { session: tour.dataset.session, item: item.dataset.item, closed: closed ? "1" : "0" });
  }

  // Show the questions for the author, or put them away. What you are looking at stays where it is on the screen. An item
  // you had closed that has a question opens, since the question would not be seen otherwise, and closes again as the
  // questions go. The others stay as you left them.
  function switchQuestions(button) {
    const under = tour.querySelector(".tour-bar").getBoundingClientRect().bottom;
    const steady = [...here().querySelectorAll("tr, p, h1, h2, h3, header")].find(
      (each) => each.offsetParent && !each.closest("[data-ask], [data-reopened] .tour-inside") && each.getBoundingClientRect().bottom > under,
    );
    const on = !("questions" in tour.dataset);
    holding(steady, () => {
      if (on) tour.dataset.questions = "";
      else delete tour.dataset.questions;
      for (const item of tour.querySelectorAll(on ? "[data-has-ask][data-closed]" : "[data-reopened]")) {
        setItem(item, !on);
        if (on) item.dataset.reopened = "";
        else delete item.dataset.reopened;
      }
    });
    button.setAttribute("aria-pressed", String(on));
    send(`${address}/marks`, { session: tour.dataset.session, questions: on ? "1" : "0" });
  }

  // ------------------------------------------------------- making one

  root.addEventListener("submit", async (event) => {
    const form = event.target;
    if (!form.matches("[data-tour-make], [data-tour-stop]")) return;
    event.preventDefault();
    const button = form.querySelector("button[type=submit]");
    button.disabled = true;                 // it takes a moment, and one click is enough
    const done = await send(form.action, Object.fromEntries(new FormData(form)));
    button.disabled = false;
    if (!done) return;
    say("");
    await refresh();
    if (form.matches("[data-tour-make]")) go(0);
    look(WRITING);
    tellWindow();
  });

  // What earlier tours came to with the model and effort chosen, once there have been any.
  function sayCost(form) {
    const line = form.querySelector("[data-cost-of]");
    const words = JSON.parse(form.dataset.costs)[`${form.elements.model.value} ${form.elements.effort.value}`] ?? "";
    line.textContent = words;
    line.hidden = !words;
  }

  root.addEventListener("change", (event) => {
    const form = event.target.closest("[data-tour-make]");
    if (form) sayCost(form);
  });

  // ------------------------------------------------------ keeping current

  // Take in what is new on the server's page. A part that is as it was stays as it is, with your place in it.
  async function refresh() {
    let text;
    try {
      const response = await fetch(`${address}?partial=1`, { headers: { "X-Requested-With": "fetch" } });
      if (!response.ok) return;
      text = await response.text();
    } catch {
      return;                               // the next look will do
    }
    const fresh = new DOMParser().parseFromString(text, "text/html").querySelector(".tour");
    if (!fresh) return;
    if (!sections().length || !fresh.querySelector(".tour-page") || fresh.dataset.session !== tour.dataset.session) {
      tour.replaceWith(document.adoptNode(fresh));
      tour = root.querySelector(".tour");
      parts = partsOf(tour);
    } else {
      const now = partsOf(fresh);
      for (const name of Object.keys(tour.dataset)) if (!(name in fresh.dataset)) delete tour.dataset[name];
      Object.assign(tour.dataset, fresh.dataset);
      for (const [name, was] of parts) if (!now.has(name)) was.part.remove();
      let last = null;
      for (const [name, is] of now) {
        const was = parts.get(name);
        const part = was && was.sent === is.sent ? was.part : document.adoptNode(is.part);
        if (was && part !== was.part) was.part.replaceWith(part);
        else if (!was) last ? last.after(part) : tour.prepend(part);
        is.part = last = part;
      }
      parts = now;
    }
    start();
  }

  let timer = null;

  function look(wait) {
    clearTimeout(timer);
    timer = setTimeout(async () => {
      if (!document.hidden) await check();
      look("making" in tour.dataset ? WRITING : RESTING);
    }, wait);
  }

  async function check() {
    let now;
    try {
      const response = await fetch(`${address}/status`, { headers: { Accept: "application/json" } });
      if (!response.ok) return;
      now = await response.json();
    } catch {
      return;
    }
    if (now.version !== tour.dataset.version) await refresh();
    const cost = tour.querySelector("[data-cost]");
    if (cost && now.cost) cost.textContent = `Cost so far: ${now.cost}.`;
  }

  document.addEventListener("visibilitychange", () => {
    if (document.hidden) return;
    check();
    noteSeen();
  });

  // The window passes on word that another of its pages changed something, as when sensitive pull requests are shown.
  const before = window.reviewDocketChanged;
  window.reviewDocketChanged = async () => {
    await before?.();
    if (!document.hidden) await refresh();
  };

  // A finished tour is news on its row until you have looked at it: until this page has it on show with the keyboard,
  // or you do something in it. Being on the screen is not enough, since it may have finished with nobody there.
  async function noteSeen() {
    const session = tour.dataset.session;
    if (!session || session === seen || document.hidden || "making" in tour.dataset || !document.hasFocus()) return;
    seen = session;
    if (await send(`/session/${encodeURIComponent(session)}/seen`)) tellWindow();
  }
  for (const doing of ["focus", "pointerdown", "keydown", "wheel"]) window.addEventListener(doing, () => setTimeout(noteSeen, 0), { passive: true });

  // ------------------------------------------------------------- the map

  function element(name, className, ...children) {
    const made = document.createElement(name);
    if (className) made.className = className;
    made.append(...children);
    return made;
  }

  function shape(name, attributes) {
    const made = document.createElementNS("http://www.w3.org/2000/svg", name);
    for (const [key, value] of Object.entries(attributes)) made.setAttribute(key, value);
    return made;
  }

  // What an arrow says, in lines short enough that the arrows do not push the boxes apart.
  function inLines(text) {
    const lines = [];
    for (const word of text.split(" ").filter(Boolean)) {
      if (lines.length && `${lines.at(-1)} ${word}`.length <= LINE) lines[lines.length - 1] += ` ${word}`;
      else lines.push(word);
    }
    return lines;
  }

  // Draw the map to fit the start page's width: it never scrolls sideways. dagre works out where each box goes and the way
  // of each arrow; the boxes are buttons that go to their steps, and the rest is lines and text. With too little room for
  // it to be read, the list of its arrows is there instead.
  function drawMap() {
    const place = tour.querySelector(".tour-map");
    if (!place || !window.dagre) return;
    const room = place.parentElement.clientWidth;
    if (!room) return;                       // not on show, so there is nothing to measure
    const map = JSON.parse(place.dataset.map);
    // The boxes come first, on the page for a moment, to be measured: each is as tall as its words need, and as wide as
    // its longest one.
    const next = sections().find((section) => Number(section.dataset.step) > 0 && !("read" in section.dataset))?.dataset.step;
    const boxes = new Map(map.nodes.map((node) => {
      const section = tour.querySelector(`.tour-page[data-step="${node.step}"]`);
      const button = element(
        "button", `tour-node${section && "read" in section.dataset ? " is-read" : ""}${String(node.step) === next ? " is-next" : ""}`,
        element("span", "tour-n", element("span", "", String(node.step))),
        element("span", "", element("b", "", node.label), document.createTextNode(node.note)),
      );
      button.type = "button";
      button.dataset.go = node.step;
      button.title = `Go to step ${node.step}`;
      return [node.id, button];
    }));
    place.replaceChildren(element("div", "tour-drawn", ...boxes.values()));
    const sizes = new Map([...boxes].map(([name, box]) => [name, { width: box.offsetWidth, height: box.offsetHeight }]));
    const graph = new window.dagre.graphlib.Graph({ compound: true, multigraph: true });
    graph.setGraph({ rankdir: "TB", nodesep: 20, ranksep: 28, edgesep: 12, marginx: 8, marginy: 20 });
    graph.setDefaultEdgeLabel(() => ({}));
    const groups = map.groups.filter((group) => map.nodes.some((node) => node.group === group.id));
    for (const group of groups) graph.setNode(`group ${group.id}`, {});
    for (const node of map.nodes) {
      graph.setNode(`node ${node.id}`, { ...sizes.get(node.id) });
      graph.setParent(`node ${node.id}`, `group ${node.group}`);
    }
    const said = map.edges.map((edge) => inLines(edge.label));
    map.edges.forEach((edge, index) => graph.setEdge(`node ${edge.from}`, `node ${edge.to}`, {
      width: Math.max(0, ...said[index].map((line) => line.length)) * 6.6 + 8, height: said[index].length * 16, labelpos: "c",
    }, String(index)));
    window.dagre.layout(graph);
    const { width, height } = graph.graph();
    const fits = room / width >= SMALLEST;
    place.parentElement.classList.toggle("is-drawn", fits);
    if (!fits) return place.replaceChildren();

    const drawn = element("div", "tour-drawn");
    const at = (made, left, top, wide, high) => Object.assign(made.style, { left: `${left}px`, top: `${top}px`, width: `${wide}px`, height: `${high}px` });
    Object.assign(drawn.style, { width: `${width}px`, height: `${height}px` });
    const names = [];
    for (const group of groups) {
      const box = graph.node(`group ${group.id}`);
      const band = element("div", "tour-band");
      const name = element("span", "tour-band-name", group.label);
      Object.assign(name.style, { left: `${box.x - box.width / 2 + 8}px`, top: `${box.y - box.height / 2 - 14}px` });
      names.push(name);
      at(band, box.x - box.width / 2, box.y - box.height / 2 - 18, box.width, box.height + 24);      // room for its name
      drawn.append(band);
    }
    const lines = shape("svg", { width, height, "aria-hidden": "true" });
    const words = [];
    for (const key of graph.edges()) {
      const { points, x, y } = graph.edge(key);
      const label = said[Number(key.name)];
      let path = `M${points[0].x} ${points[0].y}`;
      for (let turn = 1; turn < points.length - 1; turn += 1) {      // round each turn, and end on the last point
        const [corner, next] = [points[turn], points[turn + 1]];
        const end = turn === points.length - 2 ? next : { x: (corner.x + next.x) / 2, y: (corner.y + next.y) / 2 };
        path += ` Q${corner.x} ${corner.y} ${end.x} ${end.y}`;
      }
      const [from, to] = points.slice(-2);
      const angle = Math.atan2(to.y - from.y, to.x - from.x);
      const wing = (turn) => `${to.x - 9 * Math.cos(angle + turn)} ${to.y - 9 * Math.sin(angle + turn)}`;
      lines.append(shape("path", { class: "tour-line", d: path }), shape("path", { class: "tour-tip", d: `M${to.x} ${to.y} L${wing(0.42)} L${wing(-0.42)} Z` }));
      label.forEach((line, index) => {
        const text = shape("text", { x, y: y + 4 + (index - (label.length - 1) / 2) * 16, "text-anchor": "middle" });
        text.textContent = line;
        words.push(text);
      });
    }
    lines.append(...words);                  // over every line, not only the one it belongs to
    drawn.append(lines, ...names);           // a group's name, too, over a line that goes by it
    for (const [name, box] of boxes) {
      const { x, y, width: wide, height: high } = graph.node(`node ${name}`);
      at(box, x - wide / 2, y - high / 2, wide, high);
      drawn.append(box);
    }
    drawn.style.zoom = Math.min(1, room / width);
    place.replaceChildren(drawn);
  }

  let measured = 0;
  new ResizeObserver(() => {
    // The bar can take two lines in a narrow panel, and what sticks under it has to know.
    const bar = tour.querySelector(".tour-bar");
    if (bar) root.style.setProperty("--tour-bar", `${bar.offsetHeight}px`);
    if (root.clientWidth === measured || wanted() !== 0) return;
    measured = root.clientWidth;
    drawMap();
  }).observe(root);

  // ------------------------------------------------------------- to begin

  function start() {
    for (const form of tour.querySelectorAll("[data-tour-make]")) sayCost(form);
    show();
    noteSeen();
  }

  start();
  look("making" in tour.dataset ? WRITING : RESTING);
})();
