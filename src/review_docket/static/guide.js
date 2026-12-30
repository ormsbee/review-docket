// A pull request's Guide tab: a guide to it, one step at a time (see guide.py), or the way to make one.
//
// The whole guide is on the page as the server drew it, one section for the overview and one for each step, and this shows
// one section at a time, by the address's #at-3. The one you have open is kept with your marks, and the guide opens there the
// next time. While Claude is still writing it, this asks for the page's contents again whenever there is more, and takes in
// only the sections that have changed: the one you are reading stays put.
//
// You can ask about a step, or about lines of it. The question goes to the session that made the guide, and what you asked
// and were told comes from the server in one place, with the page. This puts each conversation under the lines it is about.
//
// What it says can go in your notes on the pull request, and you can write a review comment on lines of it, which goes in your
// pending review on GitHub. The box for one says where on GitHub it would go before you can send it, and nothing is sent until
// you press the button for it.
//
// A guide can be brought up to date with new commits. The one you have stays until that is done. Then this takes in the steps
// that changed, and leaves you where you were, by the step and the line, even if steps have other numbers now.
//
// Ctrl+F, or ⌘F on a Mac, finds in all of the guide, the steps that are not on show and what is closed among them. The list of
// the steps finds a file or a function by its name.
//
// Nothing here makes markup of what Claude wrote. The server escapes it, and the map is drawn out of text and lines. The one page
// that Claude does write, an interactive you asked for, is shown in a frame that can do nothing to this page (see interactive.py).
(() => {
  "use strict";

  const root = document.getElementById("guide");
  if (!root) return;
  const inDesktop = window.reviewDocketDesktop === true;
  const id = root.dataset.id;
  const address = `/pr/${encodeURIComponent(id)}/guide`;
  const WRITING = 2000;        // milliseconds between looks while a guide is being made
  const RESTING = 20000;       // and while none is, for one started somewhere else
  const ANSWERING = 1000;      // and while Claude is answering you
  const SMALLEST = 0.8;        // of its own size: a map that would have to be smaller to fit is a list of its arrows
  const LINE = 16;             // characters in a line of what an arrow says, where a word allows it
  const STANDINGS = ["is-done", "is-part", "is-coming", "is-changed", "is-fresh", "is-unseen"];     // how a step can stand

  let guide = root.querySelector(".guide");
  let parts = partsOf(guide);
  let seen = "";               // the session whose guide you are known to have looked at

  // The parts of the page that come and go by themselves, by name, each as the server last sent it.
  function partsOf(whole) {
    const found = new Map();
    for (const part of whole.children) found.set(part.id || part.className.split(" ")[0], { part, sent: part.outerHTML });
    return found;
  }

  const sections = () => [...guide.querySelectorAll(":scope > .guide-page")];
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

  async function send(action, fields = {}, refused = null) {
    try {
      const response = await fetch(action, {
        method: "POST",
        headers: { "X-Requested-With": "fetch", "Content-Type": "application/x-www-form-urlencoded" },
        body: new URLSearchParams(fields),
      });
      if (response.ok) return true;
      if (refused) refused(await response.text(), response.status);
      else say((await response.text()).slice(0, 600) || `The server answered ${response.status}.`);
    } catch {
      say("Could not reach the app. Is it still running?");
    }
    return false;
  }

  // --------------------------------------------------------- one at a time

  // Which section the address names, if the guide has it: 0 is the overview. The address has a form that no part of the page
  // has for its id, or the browser would scroll to that part itself, under the bar, whenever the page is laid out anew.
  function wanted() {
    const number = Number(/^#at-(\d+)$/.exec(location.hash)?.[1] ?? 0);
    return number <= steps() ? number : 0;
  }

  function show({ top = false } = {}) {
    if (!sections().length) return;
    const at = wanted();
    for (const section of sections()) section.hidden = Number(section.dataset.step) !== at;
    for (const place of guide.querySelectorAll(".step-choice, [data-strip]")) {
      if (Number(place.dataset.go ?? place.dataset.strip) === at) place.setAttribute("aria-current", "step");
      else place.removeAttribute("aria-current");
    }
    const section = here();
    guide.querySelector("[data-turn='-1']").disabled = at === 0;
    guide.querySelector("[data-turn='1']").disabled = at === steps();
    // How many questions there are here, whether they are on show or not, so that you know if there is anything to see. The
    // switch is there only where there is something for it to show. The step's name takes the room it leaves.
    const count = Number(section.dataset.asks);
    guide.querySelector("[data-ask-count]").textContent = count;
    guide.querySelector(".guide-questions").hidden = at === 0 || count === 0;
    if (at === 0) drawMap();
    else {
      sayFoot(section);
      widen(section);
      seeNews(section);
    }
    if (top) window.scrollTo(0, 0);
    if (offer) offer.hidden = true;
    if (picked) section.querySelector("h1").focus({ preventScroll: true });
    picked = false;
    sayHere();
    keepPlace();
  }

  // The button that opens the list of the steps says which one you are at, with how it stands. At the top of a step, where
  // its heading is right under the bar, that is its number out of how many. Once the heading has gone by, it is its name.
  // Over that is the pull request, which no step says. The overview does in its own heading, until that has gone by, too.
  function sayHere() {
    const button = guide.querySelector(".step-menu > summary");
    if (!button) return;
    const at = wanted();
    const choice = choiceOf(at);
    for (const how of STANDINGS) button.classList.toggle(how, choice.classList.contains(how));
    button.style.setProperty("--part", choice.style.getPropertyValue("--part"));
    button.classList.toggle("is-start", at === 0);
    button.querySelector("[data-here-n]").textContent = at || "";
    const where = at ? `Step ${at} of ${steps()}: ${choice.dataset.title}` : "Overview";
    button.setAttribute("aria-label", `${button.dataset.pr}. ${where}. Go to another step`);
    nameHere();
  }

  function nameHere() {
    const button = guide.querySelector(".step-menu > summary");
    if (!button) return;
    const at = wanted();
    const gone = here().querySelector("h1").getBoundingClientRect().bottom <= underBar();
    const [says, of] = !at ? [titleOf(0), ""] : gone ? [titleOf(at), `${at} of ${steps()}`] : [`Step ${at} of ${steps()}`, ""];
    for (const [name, words] of [[".guide-at", says], [".guide-of", of]]) {
      const place = button.querySelector(name);
      if (place.textContent !== words) place.textContent = words;
    }
    button.querySelector(".guide-pr").hidden = !at && !gone;
  }

  window.addEventListener("scroll", nameHere, { passive: true });

  const underBar = () => guide.querySelector(".guide-bar").getBoundingClientRect().bottom;
  const choiceOf = (number) => guide.querySelector(`.step-choice[data-go="${number}"]`);
  const titleOf = (number) => choiceOf(number).dataset.title;

  // An address that names no section is one the guide has just been opened at: it goes on where you left it.
  function goOnWhereLeft() {
    if (location.hash || !sections().length) return;
    const left = sections().find((section) => section.dataset.mark && section.dataset.mark === guide.dataset.at);
    history.replaceState(null, "", `#at-${left?.dataset.step ?? 0}`);
  }

  // Have the server keep which section you have open, where that is not what it has. One at a time, so that of a few you
  // go through quickly, it is the last that is kept.
  let placing = false;
  async function keepPlace() {
    if (placing) return;
    placing = true;
    while (here() && (here().dataset.mark ?? "") !== guide.dataset.at) {
      const at = guide.dataset.at = here().dataset.mark ?? "";
      // If it is refused, there is a newer guide, which this page finds out about by itself.
      await send(`${address}/marks`, { session: guide.dataset.session, at: at || "overview" }, () => {});
    }
    placing = false;
  }

  // A step you were done with before it was updated is news until you have looked at it. It says so for as long as you do.
  function seeNews(section) {
    const { unseen, step } = section.dataset;
    const marked = guide.querySelectorAll(`:is([data-go="${step}"], [data-strip="${step}"]).is-unseen`);
    if (!unseen || !marked.length || document.hidden) return;
    for (const place of marked) place.classList.remove("is-unseen");
    sayProgress();
    send(`${address}/marks`, { session: guide.dataset.session, item: unseen, opened: "1" });
  }

  const here = () => guide.querySelector(`.guide-page[data-step="${wanted()}"]`);

  function go(number) {
    const hash = `#at-${number}`;
    if (location.hash === hash) show({ top: true });
    else location.hash = hash;             // and hashchange shows it, so that the browser's own Back works too
  }

  // From the list of the steps, which closes. The keyboard goes to the step's heading, and not to a button that is no longer
  // there or back to the one that opened the list, so that the next key scrolls the step.
  let picked = false;
  function pick(choice) {
    choice.closest(".step-menu").open = false;
    picked = true;
    if (choice.dataset.item) goAnd(Number(choice.dataset.go), () => land(choice.dataset));
    else go(Number(choice.dataset.go));
  }

  // Go to a step, unless you are at it, and do something there once it is on show.
  function goAnd(number, then) {
    if (wanted() === number) return then();
    window.addEventListener("hashchange", () => setTimeout(then, 0), { once: true });
    go(number);
  }

  window.addEventListener("hashchange", () => {
    show({ top: true });
    wentElsewhere();
  });

  // The left and right arrows are the bar's two, as they go from day to day in History. Where they do something already they
  // are left to it: in a box you write in, in a dialog, and in code with more to its side than you can see.
  document.addEventListener("keydown", (event) => {
    if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
    if (event.defaultPrevented || event.metaKey || event.ctrlKey || event.altKey || event.shiftKey) return;
    if (!sections().length || document.querySelector("dialog[open]") || event.target.closest?.("input, select, textarea")) return;
    const code = event.target.closest?.(".guide-code");
    if (code && code.scrollWidth > code.clientWidth) return;
    const to = wanted() + (event.key === "ArrowLeft" ? -1 : 1);
    if (to < 0 || to > steps()) return;
    event.preventDefault();
    go(to);
  });

  root.addEventListener("click", (event) => {
    // A page of GitHub's that is not the pull request's, such as a file as it was at a commit, opens in a tab of your own
    // in the window, as a link Claude prints in a terminal does. The rest of the links app.js knows what to do with.
    const link = event.target.closest("a[target='_blank']:not([data-beside], [data-terminal], [data-notes])");
    if (link && inDesktop && event.button === 0 && !event.ctrlKey && !event.metaKey && !event.shiftKey) {
      event.preventDefault();
      location.assign(`/shell/link?${new URLSearchParams({ id, url: link.href })}`);
      return;
    }
    const inside = event.target.closest(".guide-within");
    if (inside && window.getSelection().isCollapsed) return openFile(inside.closest(".guide-item"));
    const button = event.target.closest("button");
    if (!button || button.closest(".guide-find")) return;
    if (button.closest(".step-choices")) pick(button);
    else if (button.dataset.go) go(Number(button.dataset.go));
    else if (button.dataset.turn) go(wanted() + Number(button.dataset.turn));
    else if ("questionsSwitch" in button.dataset) switchQuestions(button);
    else if ("closeItem" in button.dataset) toggle(button.closest(".guide-item"));
    else if ("tick" in button.dataset) tick(button.closest(".guide-item"));
    else if ("openFold" in button.dataset) toggleFold(button.closest(".guide-fold"));
    else if ("allDone" in button.dataset) finish(true);
    else if ("noneDone" in button.dataset) finish(false);
    else if ("goOn" in button.dataset) goOn();
    else if ("cancelDialog" in button.dataset) button.closest("dialog").close();
    else if ("makeAgain" in button.dataset) guide.querySelector("[data-again]").showModal();
    else if ("updateGuide" in button.dataset) openUpdate();
    else if ("wholeFile" in button.dataset) openFile(button.closest(".guide-item"));
    else if ("askItem" in button.dataset) askAll(button.closest(".guide-item"));
    else if ("toNotes" in button.dataset) toNotes(button);
    else if ("comment" in button.dataset) commentFrom(button);
    else if ("commentItem" in button.dataset) commentAll(button.closest(".guide-item"));
    else if ("commentInstead" in button.dataset) commentInstead();
    else if ("dismiss" in button.dataset) (button.closest(".guide-between") ?? button.closest(".guide-added")).remove();
    else if ("quick" in button.dataset) askQuickly(button);
    else if ("cancelQuestion" in button.dataset) closeBox();
    else if ("endTerminal" in button.dataset) {
      const form = button.closest("form");
      const more = { ...JSON.parse(form.dataset.more ?? "{}"), end: "1" };
      if (form.matches("[data-guide-update]")) update(form, more);
      else if (form.matches("[data-measure]")) measure(form, more);
      else ask(form, more);
    }
    else if ("make" in button.dataset) makeInteractive(button.form);
    else if ("openInteractive" in button.dataset) openInteractive(button.closest("[data-interactive]"));
    else if ("larger" in button.dataset) enlarge(button.closest("[data-interactive]"));
    else if ("showForm" in button.dataset) showForm(button.closest("[data-interactive]"), button.dataset.showForm);
    else if ("hideForm" in button.dataset) hideForms(button.closest("[data-interactive]"));
    else if ("makeCurrent" in button.dataset) changeTo(button, button.dataset.makeCurrent);
    else if ("fix" in button.dataset) changeTo(button, `Fix this error in it: ${button.parentElement.dataset.error}`);
    else if ("stopAnswer" in button.dataset) settle(button, "stop");
    else if ("removeQuestion" in button.dataset) settle(button, "remove");
    else if ("askAgain" in button.dataset) askAgain(button);
    else if (button.dataset.toQuestion) goToQuestion(button.dataset.toQuestion);
  });

  // ------------------------------------------------------------- your marks

  // How much of a step you are done with. It is done when all its items are. One with none is done as a whole.
  function progress(section) {
    const items = [...section.querySelectorAll(".guide-item")];
    if (!items.length) return { of: 1, done: "done" in section.dataset ? 1 : 0 };
    return { of: items.length, done: items.filter((item) => "done" in item.dataset).length };
  }

  // Say so wherever a step has its number: a tick once it is done, and until then a ring that fills as you go.
  function sayProgress() {
    let finished = 0;
    for (const section of sections().slice(1)) {
      const { of, done } = progress(section);
      const whole = done === of;
      const n = section.dataset.step;
      finished += whole;
      if (whole) section.dataset.done = "";
      else delete section.dataset.done;
      for (const place of guide.querySelectorAll(`[data-go="${n}"]:is(.step-choice, .guide-row, .guide-node, .guide-related button), [data-strip="${n}"]`)) {
        place.classList.toggle("is-done", whole);
        place.classList.toggle("is-part", done > 0 && !whole);
        place.style.setProperty("--part", `${done / of * 100}%`);
      }
      for (const part of guide.querySelectorAll(`[data-go="${n}"] [data-part]`)) {
        part.hidden = whole || !done;
        part.textContent = `${done} of ${of} done`;
      }
      // What the list says of the step, and that it is done, which only its check says there.
      const choice = choiceOf(n);
      const old = whole && !choice.classList.contains("is-unseen");
      const about = [...choice.querySelectorAll(".step-about > :not([hidden])")].filter((each) => !(old && each.matches(".guide-fresh")));
      choice.setAttribute("aria-label", [`Step ${n}: ${choice.dataset.title}`, ...(whole ? ["done"] : []), ...about.map((each) => each.textContent)].join(", "));
    }
    for (const count of guide.querySelectorAll("[data-done-count]")) count.textContent = `${finished} of ${steps()} done`;
    sayHere();
  }

  // Where the button at the foot of a step goes: to the next one, or from the last to the first you left something in, or
  // to the overview.
  function following(number) {
    if (number < steps()) return number + 1;
    const left = sections().slice(1).find((section) => Number(section.dataset.step) !== number && progress(section).done < progress(section).of);
    return left ? Number(left.dataset.step) : 0;
  }

  // What the foot of a step offers. With nothing marked, one button says that you are done with all of it. Once you have
  // marked some and not the rest, going on leaves the rest as it is, for you to come back to.
  function sayFoot(section) {
    const foot = section.querySelector(".guide-on");
    if (!foot) return;
    const { of, done } = progress(section);
    const number = Number(section.dataset.step);
    const to = following(number);
    const left = of - done;
    const [says, next] = foot.querySelector("[data-go-on]").children;
    says.textContent = left === of ? "Done with this step" : left ? `Go on, ${left} left to come back to` : "Go on";
    next.textContent = to > number ? `Next: ${to}. ${titleOf(to)}` : to ? `Back to ${to}. ${titleOf(to)}` : "That was the last step. Back to the overview";
    foot.querySelector("[data-all-done]").hidden = !left || left === of;
    foot.querySelector("[data-none-done]").hidden = left > 0;
  }

  // An item you are done with, or not after all. It closes as it is done, and what follows it comes up in its place.
  async function tick(item) {
    const done = !("done" in item.dataset);
    if (!(await noteDone(done, item.closest(".guide-page"), item))) return;
    keepingHeading(item, () => setDone(item, done));
    sayProgress();
    sayFoot(here());
  }

  const noteDone = (done, section, item) => send(`${address}/marks`, {
    session: guide.dataset.session, step: section.dataset.mark, done: done ? "1" : "0", ...(item ? { item: item.dataset.item } : {}),
  });

  function setDone(item, done) {
    if (done) item.dataset.done = "";
    else delete item.dataset.done;
    delete item.dataset.reopened;
    delete item.dataset.found;
    item.querySelector("[data-tick]").setAttribute("aria-pressed", String(done));
    setItem(item, done);
  }

  // The whole step, at its foot.
  async function finish(done) {
    const section = here();
    if (!(await noteDone(done, section))) return false;
    holding(section.querySelector(".guide-on"), () => {
      for (const item of section.querySelectorAll(".guide-item")) setDone(item, done);
      if (done) section.dataset.done = "";
      else delete section.dataset.done;
    });
    sayProgress();
    sayFoot(section);
    return true;
  }

  async function goOn() {
    const to = following(wanted());
    if (progress(here()).done === 0 && !(await finish(true))) return;
    go(to);
  }

  // Do something that changes how much is on the page, and leave `steady` where it is on the screen, however much comes
  // or goes above it.
  function holding(steady, change) {
    const was = steady?.getBoundingClientRect().top;
    change();
    if (steady?.isConnected) window.scrollBy(0, steady.getBoundingClientRect().top - was);
  }

  // What is at the top of what you can see, for holding, leaving out what is about to change.
  function topmost(besides) {
    const under = underBar();
    return [...here().querySelectorAll("tr, p, h1, h2, h3, header, .guide-whole")].find(
      (each) => each.offsetParent && !each.closest(besides) && each.getBoundingClientRect().bottom > under,
    );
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
    keepingHeading(item, () => setItem(item, closed));
    keepSo(item);
  }

  // You have said how you want this one, so the questions leave it so, and so does what you find.
  function keepSo(item) {
    delete item.dataset.reopened;
    delete item.dataset.found;
    send(`${address}/marks`, { session: guide.dataset.session, item: item.dataset.item, closed: "closed" in item.dataset ? "1" : "0" });
  }

  function keepingHeading(item, change) {
    const was = item.querySelector("header").getBoundingClientRect().top;
    change();
    window.scrollBy(0, item.getBoundingClientRect().top + item.clientTop - was);      // the heading is inside its border
    widen(item.closest(".guide-page"));
  }

  // Open a question in an item, or close it to its first line: one Claude answered as it made the guide, one for the author,
  // or what you asked. Those of Claude's own begin closed, so it is the ones you opened that are kept track of.
  function toggleFold(fold) {
    setFold(fold, !("closed" in fold.dataset));
    keepFoldSo(fold);
  }

  function setFold(fold, closed) {
    if (closed) fold.dataset.closed = "";
    else delete fold.dataset.closed;
    fold.querySelector("[data-open-fold]").setAttribute("aria-expanded", String(!closed));
  }

  function keepFoldSo(fold) {
    delete fold.dataset.found;
    const closed = "closed" in fold.dataset;
    const how = "beginsClosed" in fold.dataset ? { opened: closed ? "0" : "1" } : { closed: closed ? "1" : "0" };
    send(`${address}/marks`, { session: guide.dataset.session, item: fold.dataset.fold, ...how });
  }

  // Code that is wider than the page's column gets the room beside it, up to all that the panel has, before it scrolls. All
  // the items of a step are as wide as its widest needs.
  function widen(section) {
    section.style.removeProperty("--wider");
    const codes = [...section.querySelectorAll(".guide-item:not([data-closed]) .guide-code")];
    const needs = Math.max(0, ...codes.map((code) => code.scrollWidth - code.clientWidth));
    if (!needs) return;
    const item = section.querySelector(".guide-item").getBoundingClientRect();
    const beside = document.documentElement.clientWidth - item.right - parseFloat(getComputedStyle(section).paddingRight);
    section.style.setProperty("--wider", `${Math.max(0, Math.min(Math.ceil(needs), Math.floor(beside)))}px`);
  }

  // Show the questions for the author, or put them away. What you are looking at stays where it is on the screen. An item
  // you had closed that has a question opens, since the question would not be seen otherwise, and closes again as the
  // questions go. The others stay as you left them.
  function switchQuestions(button) {
    openFor(null);                           // what is open for a match is not open by itself, and is opened again after this
    const steady = topmost("[data-ask], [data-reopened] .guide-inside");
    const on = !("questions" in guide.dataset);
    holding(steady, () => {
      if (on) guide.dataset.questions = "";
      else delete guide.dataset.questions;
      for (const item of guide.querySelectorAll(on ? "[data-has-ask][data-closed]" : "[data-reopened]")) {
        setItem(item, !on);
        if (on) item.dataset.reopened = "";
        else delete item.dataset.reopened;
      }
    });
    button.setAttribute("aria-pressed", String(on));
    send(`${address}/marks`, { session: guide.dataset.session, questions: on ? "1" : "0" });
    findAgain();
  }

  // ------------------------------------- choosing lines, to ask about or comment on

  const rowsOf = (item) => [...item.querySelectorAll("tr[data-row]")];
  const canAsk = () => "canAsk" in guide.dataset;
  const canComment = (item) => "canComment" in guide.dataset && !("unchanged" in item.dataset);
  const canChoose = (item) => canAsk() || canComment(item) || isComment(box);
  const isComment = (form) => Boolean(form?.matches("[data-guide-comment]"));
  const fieldOf = (form) => form.querySelector("textarea");
  let box = null;              // the box to ask about lines with, or to comment on them, while it is open
  let picking = null;          // the lines being dragged over by their numbers
  let offer = null;            // the button by a selection in the code

  // "lines 3 to 5", as the server says it too.
  function inWords(item, first, last) {
    const rows = rowsOf(item).slice(first, last + 1);
    const now = rows.filter((row) => !row.classList.contains("is-old"));
    const numbers = (now.length ? now : rows).map((row) => row.cells[0].textContent);
    const said = numbers[0] === numbers.at(-1) ? `line ${numbers[0]}` : `lines ${numbers[0]} to ${numbers.at(-1)}`;
    return now.length ? said : `removed ${said}`;
  }

  function paint(item, first, last) {
    for (const row of guide.querySelectorAll(".is-picked")) row.classList.remove("is-picked");
    if (item) for (const row of rowsOf(item).slice(first, last + 1)) row.classList.add("is-picked");
  }

  // A row of an item's code that holds something else than code, as wide as what you can see of it.
  function insertUnder(row, thing) {
    const made = element("tr", "guide-between", element("td", "", element("div", "guide-under", thing)));
    made.cells[0].colSpan = 3;
    let last = row;
    while (last.nextElementSibling?.querySelector(".guide-talk")) last = last.nextElementSibling;      // after what was asked there
    last.after(made);
  }

  const newBox = (name) => document.importNode(guide.querySelector(name).content.querySelector("form"), true);

  // Open the box under some lines, or move it there with what you have written in it. It is the one to ask with, unless you
  // have begun a comment, or can only comment.
  function openBox(item, first, last) {
    if (!box) {
      box = newBox(canAsk() ? "#ask-lines" : "#comment-lines");
      setBusy();
    }
    takeOut(box);
    Object.assign(box.dataset, { step: item.closest(".guide-page").dataset.mark, item: item.dataset.item, first, last });
    box.querySelector("[data-about]").textContent = `${isComment(box) ? "Review comment on" : "Ask about"} ${inWords(item, first, last)}`;
    refuse(box, "");
    if (isComment(box)) sayWhere(box);
    else {
      sayLater(box);
      box.querySelector("[data-comment-instead]")?.toggleAttribute("hidden", !canComment(item));
    }
    insertUnder(rowsOf(item)[last], box);
    paint(item, first, last);
    showBox();
  }

  function showBox() {
    if (offer) offer.hidden = true;
    size(fieldOf(box));
    box.scrollIntoView({ block: "nearest" });
    fieldOf(box).focus({ preventScroll: true });
  }

  const takeOut = (thing) => (thing.closest(".guide-between") ?? thing).remove();

  function closeBox() {
    if (box) takeOut(box);
    box = null;
    paint();
  }

  // The page has been drawn anew in part: put the box back where it was, if that is still there.
  function keepBox() {
    if (!box || box.isConnected) return;
    const item = guide.querySelector(`.guide-item[data-item="${box.dataset.item}"]`);
    const [first, last] = [Number(box.dataset.first), Number(box.dataset.last)];
    if (isComment(box)) {
      if (!("canComment" in guide.dataset)) return closeBox();
      if (item && rowsOf(item)[last]) sayWhere(box);
      else return putByStep(box);
    } else if (!item || !rowsOf(item)[last] || !canAsk()) {
      // Its lines are not in the guide any more. What you wrote goes to the step's own box, if there is nothing in that.
      const text = fieldOf(box).value;
      const field = here()?.querySelector(":scope > .guide-question textarea");
      if (text && field && !field.value) field.value = text;
      return closeBox();
    }
    insertUnder(rowsOf(item)[last], box);
    paint(item, first, last);
  }

  function askAll(item) {
    if ("closed" in item.dataset) toggle(item);
    openBox(item, 0, rowsOf(item).length - 1);
  }

  // By their numbers: press on one, drag to another, or press on another with Shift.
  root.addEventListener("pointerdown", (event) => {
    if (offer && !event.target.closest(".guide-offer")) offer.hidden = true;
    const cell = event.target.closest(".guide-item tr[data-row] > td:nth-child(-n+2)");
    const item = cell?.closest(".guide-item");
    if (!item || event.button !== 0 || !canChoose(item)) return;
    event.preventDefault();                  // it is no selection of text
    const at = rowsOf(item).indexOf(cell.parentElement);
    const from = event.shiftKey && box?.isConnected && box.dataset.item === item.dataset.item ? Number(box.dataset.first) : at;
    picking = { item, from, to: at };
    paint(item, Math.min(from, at), Math.max(from, at));
  });

  window.addEventListener("pointermove", (event) => {
    if (!picking) return;
    const row = document.elementFromPoint(event.clientX, event.clientY)?.closest("tr[data-row]");
    const at = row ? rowsOf(picking.item).indexOf(row) : -1;
    if (at < 0) return;
    picking.to = at;
    paint(picking.item, Math.min(picking.from, at), Math.max(picking.from, at));
  });

  window.addEventListener("pointerup", () => {
    if (!picking) return setTimeout(offerSelected, 0);         // once the selection is what the click makes it
    const { item, from, to } = picking;
    picking = null;
    openBox(item, Math.min(from, to), Math.max(from, to));
  });

  window.addEventListener("pointercancel", () => {
    if (!picking) return;
    picking = null;
    paint();
    keepBox();
  });

  // By selecting code, as you would to copy it: a button by the end of the selection is for the lines it is in.
  function offerSelected() {
    const selection = window.getSelection();
    if (!selection.rangeCount || selection.isCollapsed) return;
    const range = selection.getRangeAt(0);
    const rowAt = (node) => (node instanceof Element ? node : node.parentElement)?.closest("tr[data-row]");
    const [start, end] = [rowAt(range.startContainer), rowAt(range.endContainer)];
    const item = start?.closest(".guide-item");
    if (!item || item !== end?.closest(".guide-item") || !canChoose(item)) return;
    const rows = rowsOf(item);
    const first = rows.indexOf(start);
    const last = Math.max(first, rows.indexOf(end) - (range.endOffset === 0 && end !== start ? 1 : 0));
    if (!offer) {
      offer = element("button", "guide-offer");
      offer.type = "button";
      offer.addEventListener("pointerdown", (event) => event.preventDefault());        // which would take the selection away
      offer.addEventListener("click", () => {
        window.getSelection().removeAllRanges();
        openBox(...offer.about);
      });
      root.append(offer);
    }
    offer.about = [item, first, last];
    offer.textContent = `${isComment(box) || !canAsk() ? "Comment on" : "Ask about"} ${inWords(item, first, last)}`;
    offer.hidden = false;
    const at = rows[last].getBoundingClientRect();
    const code = item.querySelector(".guide-code").getBoundingClientRect();
    const whole = root.getBoundingClientRect();
    Object.assign(offer.style, { top: `${at.bottom - whole.top + 4}px`, left: `${Math.max(code.left, rows[last].cells[2].getBoundingClientRect().left) - whole.left}px` });
  }

  // ------------------------------------------------------------- asking

  function refuse(form, words, choice = false) {
    const line = form.querySelector(".guide-refused");
    line.replaceChildren(words);
    if (choice) {
      const button = element("button", "", form.matches("[data-guide-update]") ? "End the terminal and update" : "End the terminal and ask");
      button.type = "button";
      button.dataset.endTerminal = "";
      line.append(" ", button);
    }
    line.hidden = !words;
    if (words) line.scrollIntoView({ block: "nearest" });
  }

  async function ask(form, more = {}) {
    if (form.matches("[data-change]")) return change(form, more);
    const field = form.elements.question;
    if (!field.value.trim()) return field.focus();
    if ("answering" in guide.dataset) return refuse(form, "Claude is still answering your last question. Ask this one once it has.");
    if ("updating" in guide.dataset) return refuse(form, "Claude is updating the guide. Ask this once it has.");
    refuse(form, "");
    const { step, item = "", first = 0, last = 0, why = "", again = "" } = form.dataset;
    const fields = { session: guide.dataset.session, step, item, first, last, why, again, question: field.value, ...more };
    if (!(await send(`${address}/ask`, fields, refusing(form, more)))) return;
    field.value = "";
    delete form.dataset.again;
    size(field);
    if (form === box) closeBox();
    await refreshTalks();
    // Where you would go on from it, and so that this page has the keyboard as the answer comes.
    const talk = [...guide.querySelectorAll(".guide-page .guide-talk")].find((each) => each.querySelector("[data-waiting]"));
    talk?.scrollIntoView({ block: "nearest" });
    formOf(talk)?.elements.question.focus({ preventScroll: true });
    look(ANSWERING);
  }

  // Says why the server would not. Where that is an open terminal, the way on is to end it and then do the same.
  const refusing = (form, more) => (words, status) => {
    form.dataset.more = JSON.stringify(more);
    refuse(form, words, status === 423);
  };

  function askQuickly(button) {
    const form = button.closest("form");
    form.elements.question.value = button.dataset.quick;
    ask(form);
  }

  // Where you go on with a conversation: its own box, or that of the question of Claude's it is under.
  const formOf = (talk) => talk?.querySelector("form:not([data-change], [data-measure])") ?? talk?.closest(".guide-why")?.querySelector("form[data-why]");

  // The same question, in the place of the one that got no answer.
  function askAgain(button) {
    const exchange = button.closest(".guide-exchange");
    const form = formOf(exchange.closest(".guide-talk"));
    if (!form) return;
    form.dataset.again = exchange.dataset.question;
    form.elements.question.value = exchange.querySelector("[data-said]").textContent;
    ask(form, "makes" in exchange.dataset ? { make: "interactive" } : {});
  }

  async function settle(button, how) {
    button.disabled = true;
    const question = button.closest(".guide-exchange").dataset.question;
    if (await send(`${address}/ask/${how}`, { session: guide.dataset.session, question })) await refreshTalks();
    button.disabled = false;
  }

  function size(field) {
    field.style.height = "auto";
    field.style.height = `${field.scrollHeight + 2}px`;       // and its border
  }

  root.addEventListener("input", (event) => {
    if (event.target.matches(".guide-comment textarea")) return size(event.target);
    if (!event.target.matches(".guide-question textarea")) return;
    size(event.target);
    delete event.target.form.dataset.again;      // it is another question now
  });

  // Enter asks, and Shift+Enter begins a line, as in Claude Code. Escape puts the box away.
  // In a comment Enter begins a line, and with Ctrl or Command it sends, as on GitHub.
  root.addEventListener("keydown", (event) => {
    if (event.target.matches(".guide-comment textarea") && !event.isComposing) {
      if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
        event.preventDefault();
        addComment(event.target.form);
      } else if (event.key === "Escape" && !isWritten(event.target.form)) {
        event.preventDefault();
        closeBox();
      }
      return;
    }
    if (!event.target.matches(".guide-question textarea") || event.isComposing) return;
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      ask(event.target.form);
    } else if (event.key === "Escape" && event.target.form === box) {
      event.preventDefault();
      closeBox();
    }
  });

  // An hour after the session last worked, the next question has Claude read all of it again, and costs more for that. The
  // box says so before you ask, and not before it is so.
  function sayLater(form) {
    const { later, laterCost } = guide.dataset;
    const line = form.querySelector(".guide-later");
    line.hidden = !later || "answering" in guide.dataset || "updating" in guide.dataset || Date.now() < Date.parse(later);
    line.textContent = `It has been over an hour, so Claude has to read this session again first. That adds about ${laterCost}, for this question only.`;
  }

  root.addEventListener("focusin", (event) => {
    if (event.target.matches(".guide-question textarea")) sayLater(event.target.form);
  });

  // One thing at a time: while Claude answers a question or updates the guide, you can write the next one, and not send it.
  function setBusy() {
    const busy = "answering" in guide.dataset || "updating" in guide.dataset;
    for (const form of [...guide.querySelectorAll(".guide-question"), ...(box && !isComment(box) ? [box] : [])]) {
      for (const button of form.querySelectorAll("button[type=submit], [data-quick], [data-make]")) {
        button.dataset.title ??= button.title;
        button.disabled = busy;
        button.title = !busy ? button.dataset.title : "updating" in guide.dataset ? "Claude is updating the guide" : "Claude is still answering your last question";
      }
    }
  }

  // ------------------------------------------------------- interactives

  // A page that Claude wrote for you to click through, in a frame of its own. The frame may run script and do nothing else: it
  // has no origin, and what it is served with keeps it from everything outside of it. What it says to this page is taken as a
  // stranger's words: how tall it is, within limits, and what went wrong in it, as text.
  const TALLEST = 2400;        // pixels, past which one scrolls in its frame
  const ASKING = 2000;         // milliseconds between asking each on show whether it is still there
  const SILENT = 4;            // times that one can leave that unanswered. Then its script is stuck, and it is closed.
  const opened = new Set();    // those you have open, by the question that asked for each
  const coming = new Set();    // those Claude was writing when this page last looked. Each opens as it comes.
  const larger = document.getElementById("larger");

  const holderOf = (name) => guide.querySelector(`.guide-page [data-interactive="${name}"]`);

  function makeInteractive(form) {
    const field = form.elements.question;
    if (!field.value.trim()) field.value = "Show how this works.";
    ask(form, { make: "interactive" });
  }

  // Each is closed when you come to the guide, so that nothing of it runs before you ask for it.
  function showFrames() {
    for (const exchange of guide.querySelectorAll(".guide-page .guide-exchange[data-makes]")) {
      const name = exchange.dataset.question;
      const holder = exchange.querySelector("[data-interactive]");
      if (!holder) {
        if ("waiting" in exchange.dataset) coming.add(name);
      } else {
        if (coming.delete(name)) opened.add(name);
        if (larger.dataset.name !== name) setFrame(holder, opened.has(name));
      }
    }
  }

  function setFrame(holder, open) {
    const button = holder.querySelector("[data-open-interactive]");
    const place = holder.querySelector("[data-frame]");
    button.textContent = open ? "Close" : "Open";
    button.setAttribute("aria-expanded", String(open));
    holder.querySelector("[data-larger]").hidden = !open;
    place.hidden = !open;
    if (!open) return place.replaceChildren();
    if (place.firstChild?.dataset.of === holder.dataset.src) return;
    const frame = element("iframe");
    Object.assign(frame.dataset, { of: holder.dataset.src, name: holder.dataset.interactive, unanswered: 0 });
    frame.setAttribute("sandbox", "allow-scripts");
    frame.setAttribute("referrerpolicy", "no-referrer");
    frame.title = holder.getAttribute("aria-label");
    frame.src = holder.dataset.src;
    sayBroken(holder, "");
    place.replaceChildren(frame);
  }

  function openInteractive(holder) {
    const name = holder.dataset.interactive;
    if (!opened.delete(name)) opened.add(name);
    sayBroken(holder, "");
    setFrame(holder, opened.has(name));
  }

  // Move a frame without its page beginning anew, where the browser can.
  function moveFrame(frame, to) {
    if (!to.moveBefore) return to.replaceChildren(frame);
    to.replaceChildren();
    to.moveBefore(frame, null);
  }

  // The conversation around one is drawn anew, as when you ask something after it: what you had picked in it stays picked.
  function keepFrames(was, now) {
    for (const frame of was.querySelectorAll("[data-frame] > iframe")) {
      const holder = now.querySelector(`[data-interactive="${frame.dataset.name}"]`);
      if (holder?.dataset.src !== frame.dataset.of) continue;
      const broken = was.querySelector(`[data-interactive="${frame.dataset.name}"] [data-broken]`);
      if (!broken.hidden) sayBroken(holder, broken.dataset.error, broken.querySelector("span").textContent);
      moveFrame(frame, holder.querySelector("[data-frame]"));
    }
  }

  function enlarge(holder) {
    const frame = holder.querySelector("[data-frame] > iframe");
    if (!frame) return;
    larger.dataset.name = frame.dataset.name;
    larger.querySelector("h2").textContent = holder.querySelector("header b").textContent;
    larger.showModal();
    moveFrame(frame, larger.querySelector("[data-larger-frame]"));
    frame.focus();
  }

  larger.addEventListener("close", () => {
    const frame = larger.querySelector("iframe");
    const holder = holderOf(larger.dataset.name);
    delete larger.dataset.name;
    if (frame && holder?.dataset.src === frame.dataset.of) moveFrame(frame, holder.querySelector("[data-frame]"));
    larger.querySelector("[data-larger-frame]").replaceChildren();
    showFrames();
    holder?.querySelector("[data-larger]").focus({ preventScroll: true });
  });

  // `words` is what to say in place of the error, which is what Claude is told if you have it fix that.
  function sayBroken(holder, error, words = `Something in it went wrong, so some of it may not work: ${error}`) {
    const line = holder.querySelector("[data-broken]");
    line.hidden = !error;
    line.dataset.error = error;
    line.querySelector("span").textContent = error && words;
  }

  window.addEventListener("message", (event) => {
    const said = event.data?.interactive;
    const frame = said && [...root.querySelectorAll(".guide-frame > iframe")].find((each) => each.contentWindow === event.source);
    if (!frame) return;
    frame.dataset.unanswered = 0;
    if (Number.isFinite(said.height)) frame.style.height = `${Math.min(Math.max(Math.round(said.height), 40), TALLEST)}px`;
    const holder = holderOf(frame.dataset.name);
    if (holder && typeof said.error === "string" && said.error && holder.querySelector("[data-broken]").hidden) sayBroken(holder, said.error.slice(0, 300));
  });

  setInterval(() => {
    if (document.hidden) return;
    for (const frame of root.querySelectorAll(".guide-frame > iframe")) {
      if (!frame.offsetParent) continue;
      if (Number(frame.dataset.unanswered) < SILENT) {
        frame.dataset.unanswered = Number(frame.dataset.unanswered) + 1;
        frame.contentWindow.postMessage({ interactive: "there?" }, "*");
        continue;
      }
      const holder = holderOf(frame.dataset.name);
      opened.delete(frame.dataset.name);
      frame.remove();
      if (larger.open) larger.close();
      if (!holder) continue;
      setFrame(holder, false);
      sayBroken(holder, "its script runs without end, and nothing in it answers.", "It stopped answering, so it was closed.");
    }
  }, ASKING);

  // ................................ having one changed, or made with real numbers

  const formIn = (holder, name) => holder.querySelector(`form[data-${name}]`);

  function showForm(holder, name, focus = true) {
    const form = formIn(holder, name);
    const shown = !form.hidden;
    hideForms(holder);
    if (shown && focus) return;
    form.hidden = false;
    holder.querySelector(`[data-show-form="${name}"]`).setAttribute("aria-expanded", "true");
    if (!focus) return;
    form.scrollIntoView({ block: "nearest" });
    form.querySelector("textarea, input, button").focus({ preventScroll: true });
  }

  function hideForms(holder) {
    for (const form of holder.querySelectorAll("form")) form.hidden = true;
    for (const button of holder.querySelectorAll("[data-show-form]")) button.setAttribute("aria-expanded", "false");
  }

  // One of the changes that a button asks for. It goes by the box for them, which says so if it cannot be asked now.
  function changeTo(button, words) {
    const holder = button.closest("[data-interactive]");
    const form = formIn(holder, "change");
    showForm(holder, "change", false);
    form.elements.question.value = words;
    size(form.elements.question);
    change(form);
  }

  async function change(form, more = {}) {
    const field = form.elements.question;
    if (!field.value.trim()) return field.focus();
    if ("answering" in guide.dataset) return refuse(form, "Claude is still answering your last question. Ask for this once it has.");
    if ("updating" in guide.dataset) return refuse(form, "Claude is updating the guide. Ask for this once it has.");
    refuse(form, "");
    const fields = { session: guide.dataset.session, question: form.closest("[data-interactive]").dataset.interactive, words: field.value, ...more };
    if (!(await send(`${address}/interactive/change`, fields, refusing(form, more)))) return;
    field.value = "";
    form.hidden = true;
    await refreshTalks();
    look(ANSWERING);
  }

  async function measure(form, more = {}) {
    refuse(form, "");
    const fields = [
      ["session", guide.dataset.session], ["question", form.closest("[data-interactive]").dataset.interactive],
      ...[...form.querySelectorAll("input:checked")].map((box) => ["environment", box.value]), ...Object.entries(more),
    ];
    if (!(await send(`${address}/interactive/measure`, fields, refusing(form, more)))) return;
    form.querySelector("[data-terminal]").click();
    await refreshTalks();
    look(WRITING);
  }

  // ------------------------------------------------- your notes, and your review

  // Put something the guide says at the end of your notes. The button for it then goes to them. The page they are open in, if
  // one is, hears of it, and shows it without being asked.
  async function toNotes(button) {
    button.disabled = true;
    const { toNotes: what, mark } = button.dataset;
    const step = button.closest(".guide-page").dataset.mark ?? "";
    const done = await send(`${address}/note`, { session: guide.dataset.session, step, [what]: mark });
    button.disabled = false;
    if (!done) return;
    const link = document.importNode(guide.querySelector("#in-notes").content.firstElementChild, true);
    button.replaceWith(link);
    link.focus({ preventScroll: true });
    document.getElementById("told").textContent = "It is in your notes.";
    const channel = new BroadcastChannel("review-docket-notes");
    channel.postMessage(id);
    channel.close();
  }

  // Whether you have written anything in a comment that would be lost with it.
  const isWritten = (form) => isComment(form) && fieldOf(form).value.trim() !== (form.dataset.began ?? "").trim();

  // Begin a comment with some text. One you are writing already is not put away for it.
  function beginComment(text) {
    if (isWritten(box)) {
      const number = box.closest(".guide-page")?.dataset.step;
      if (number && Number(number) !== wanted()) go(Number(number));
      setTimeout(() => {
        refuse(box, "You have begun this comment. Add it to your review, or cancel it, and then begin another.");
        showBox();
      }, 0);
      return false;
    }
    closeBox();
    box = newBox("#comment-lines");
    const field = fieldOf(box);
    field.value = box.dataset.began = text;
    // To go on from the question, before the line that says whose it was.
    const end = text.lastIndexOf("\n\n<sub>");
    field.setSelectionRange(end < 0 ? text.length : end, end < 0 ? text.length : end);
    return true;
  }

  // From a question: on the lines it is about. One about a whole step is on none until you choose them.
  function commentFrom(button) {
    if (!beginComment(button.dataset.starts)) return;
    const talk = button.closest(".guide-talk[data-item]");
    const item = button.closest(".guide-item");
    box.dataset.step = button.closest(".guide-page").dataset.mark;
    if (!item) putByStep(box);
    else if (talk) openBox(item, Number(talk.dataset.first), Number(talk.dataset.last));
    else openBox(item, 0, rowsOf(item).length - 1);
  }

  function commentAll(item) {
    if ("closed" in item.dataset) toggle(item);
    if (isComment(box) || beginComment("")) openBox(item, 0, rowsOf(item).length - 1);
  }

  // From the box to ask with, on the same lines and with what you have written there.
  function commentInstead() {
    const { item, first, last } = box.dataset;
    const text = fieldOf(box).value;
    const on = box.closest(".guide-item");
    beginComment("");
    fieldOf(box).value = text;
    if (on?.dataset.item === item) openBox(on, Number(first), Number(last));
  }

  // A comment that is on no lines yet is over the step's code.
  function putByStep(form) {
    for (const name of ["item", "first", "last"]) delete form.dataset[name];
    const section = guide.querySelector(`.guide-page[data-mark="${form.dataset.step}"]`) ?? here();
    if (!section.dataset.mark) return closeBox();
    form.querySelector("[data-about]").textContent = "Review comment";
    section.querySelector("[data-whole]").after(form);
    paint();
    sayWhere(form);
    showBox();
  }

  let looks = 0;

  // Say where on GitHub the comment would go, which takes asking GitHub. It cannot be sent until that is known, and it goes
  // there or nowhere.
  async function sayWhere(form) {
    const line = form.querySelector("[data-where]");
    const look = ++looks;
    delete form.dataset.seal;
    form.querySelector("button[type=submit]").disabled = true;
    line.hidden = false;
    if (!form.dataset.item) {
      line.textContent = "Which lines is it about? Drag over their numbers, in any step, and this box goes there.";
      return;
    }
    line.textContent = "Looking at where on GitHub this can go…";
    const { step, item, first, last } = form.dataset;
    let found;
    try {
      const response = await fetch(`${address}/comment?${new URLSearchParams({ session: guide.dataset.session, step, item, first, last })}`, { headers: { "X-Requested-With": "fetch" } });
      found = response.ok ? await response.json() : { says: (await response.text()).slice(0, 600) };
    } catch {
      found = { says: "Could not reach the app. Is it still running?" };
    }
    if (look === looks && form === box) goesOn(form, found);
  }

  // Where it cannot go on the lines themselves, it begins with a link to them, which you see as it will be sent. A link that
  // was there for other lines goes.
  function goesOn(form, { says, can = false, seal = "", link = null }) {
    const field = fieldOf(form);
    const had = form.dataset.link ? `${form.dataset.link}\n\n` : "";
    const has = link ? `${link}\n\n` : "";
    if (had !== has) {
      const at = field.selectionStart;
      const rest = had && field.value.startsWith(had) ? field.value.slice(had.length) : field.value;
      const kept = field.value.length - rest.length;
      field.value = has + rest;
      if (form.dataset.began !== undefined) form.dataset.began = has + (form.dataset.began.startsWith(had) ? form.dataset.began.slice(had.length) : form.dataset.began);
      field.setSelectionRange(Math.max(0, at - kept) + has.length, Math.max(0, at - kept) + has.length);
      size(field);
      if (link) form.dataset.link = link;
      else delete form.dataset.link;
    }
    form.dataset.seal = seal;
    form.querySelector("[data-where]").textContent = says;
    form.querySelector("button[type=submit]").disabled = !can;
    if (form.contains(document.activeElement)) form.scrollIntoView({ block: "nearest" });      // it is taller now
  }

  async function addComment(form) {
    const field = fieldOf(form);
    const button = form.querySelector("button[type=submit]");
    if (button.disabled) return;
    if (!field.value.trim()) return field.focus();
    refuse(form, "");
    button.disabled = true;
    const { step, item, first, last, seal } = form.dataset;
    try {
      const response = await fetch(`${address}/comment`, {
        method: "POST",
        headers: { "X-Requested-With": "fetch", "Content-Type": "application/x-www-form-urlencoded" },
        body: new URLSearchParams({ session: guide.dataset.session, step, item, first, last, seal, body: field.value }),
      });
      if (response.status === 412) {
        goesOn(form, await response.json());
        return refuse(form, "Nothing was added yet: where this would go has changed since you opened this box. See where it goes now.");
      }
      if (!response.ok) refuse(form, (await response.text()).slice(0, 600) || `The server answered ${response.status}.`);
      else return added(form, await response.json());
    } catch {
      refuse(form, "Could not reach the app, so there is no telling whether this was added. Look at your pending review on GitHub before you try again.");
    }
    button.disabled = false;
  }

  // In the box's place, that it is in your review, and the way there. The list is told, since the pull request's row says that
  // you have begun one.
  function added(form, { on, href }) {
    const link = element("a", "button guide-item-act", "See it on GitHub");
    Object.assign(link, { href, target: "_blank", rel: "noopener" });
    link.dataset.beside = "exact";
    const dismiss = element("button", "quiet", "Dismiss");
    dismiss.type = "button";
    dismiss.dataset.dismiss = "";
    const said = element("p", "guide-added", element("span", "", `In your pending review, on ${on}. Only you can see it until you submit the review on GitHub.`), link, dismiss);
    form.replaceWith(said);
    if (form === box) box = null;
    paint();
    document.getElementById("told").textContent = "The comment is in your pending review.";
    link.focus({ preventScroll: true });
    const [repo, number] = guide.dataset.ref.split("#");
    fetch("/refresh", { method: "POST", headers: { "X-Requested-With": "fetch" }, body: new URLSearchParams({ repo, number }) }).then(tellWindow, () => {});
  }

  // ------------------------------------------------- what you asked, in its place

  const talks = new Map();     // each conversation as it is on the page, and as the server sent it, by its key

  // Put each conversation the server sent where it belongs, and take away those it did not. One that is as it was stays
  // as it is. What you are looking at does not move, and what you have written in a box goes with it.
  function placeTalks() {
    const sent = [...(guide.querySelector(".guide-asked")?.children ?? [])];
    const begins = (talk) => talk.querySelector(".guide-exchange").dataset.question;
    holding(topmost(".guide-under, .guide-whole *, [data-following] *"), () => {
      // One that is somewhere else since the guide was updated goes by another key, and is the same by its first question.
      for (const each of sent.filter((one) => !talks.has(one.dataset.talk))) {
        const moved = [...talks].find(([key, { talk }]) => begins(talk) === begins(each) && !sent.some((other) => other.dataset.talk === key));
        if (!moved) continue;
        const [key, { talk }] = moved;
        (talk.closest(".guide-between") ?? talk).remove();
        talks.delete(key);
        talks.set(each.dataset.talk, { talk, sent: "" });
      }
      for (const [key, { talk }] of talks) {
        if (sent.some((each) => each.dataset.talk === key)) continue;
        (talk.closest(".guide-between") ?? talk).remove();
        talks.delete(key);
      }
      for (const each of sent) {
        const key = each.dataset.talk;
        const was = talks.get(key);
        let talk = was?.talk;
        if (was?.sent !== each.outerHTML) {
          talk = each.cloneNode(true);
          const typing = was && keepWritten(was.talk, talk);
          if (was?.talk.isConnected) {
            was.talk.after(talk);
            keepFrames(was.talk, talk);          // while both are on the page
            was.talk.remove();
          }
          if (typing?.field.isConnected) {
            typing.field.focus({ preventScroll: true });
            typing.field.setSelectionRange(...typing.at);
          }
          talks.set(key, { talk, sent: each.outerHTML });
        }
        if (!talk.isConnected) place(talk);
      }
    });
    for (const row of guide.querySelectorAll(".is-asked")) row.classList.remove("is-asked");
    for (const { talk } of talks.values()) {
      const item = talk.dataset.why ? null : talk.closest(".guide-item");
      if (item) for (const row of rowsOf(item).slice(Number(talk.dataset.first), Number(talk.dataset.last) + 1)) row.classList.add("is-asked");
    }
    for (const why of guide.querySelectorAll(".guide-why")) {
      const asked = why.querySelectorAll(".guide-exchange").length;
      why.querySelector("[data-follow-ups]").textContent = asked ? `${asked} follow-up${asked === 1 ? "" : "s"}` : "";
    }
    for (const field of guide.querySelectorAll(".guide-page .guide-question textarea")) if (field.value) size(field);
    keepBox();
    setBusy();
    showFrames();
    listTalks();
    sayNews();
  }

  // What you have written in the boxes of a conversation, for when it is drawn anew. Gives back the one you are typing in.
  function keepWritten(was, now) {
    const nameOf = (form) => (form.matches("[data-change]") ? form.closest("[data-interactive]").dataset.interactive : "");
    const boxes = (talk) => [...talk.querySelectorAll(".guide-question")];
    let typing = null;
    for (const form of boxes(now)) {
      const before = boxes(was).find((each) => nameOf(each) === nameOf(form));
      if (!before) continue;
      const [from, to] = [before.elements.question, form.elements.question];
      to.value = from.value;
      if (form.hidden && !before.hidden) showForm(form.closest("[data-interactive]"), "change", false);
      if (document.activeElement === from) typing = { field: to, at: [from.selectionStart, from.selectionEnd] };
    }
    return typing;
  }

  function place(talk) {
    if (talk.dataset.n === "0") return guide.querySelector("[data-gone]")?.append(talk);       // its step is not in the guide any more
    const section = guide.querySelector(`.guide-page[data-mark="${talk.dataset.step}"]`);
    if (talk.dataset.why) return section?.querySelector(`.guide-why[data-fold="${talk.dataset.why}"] [data-following]`)?.append(talk);
    const item = talk.dataset.item && section?.querySelector(`.guide-item[data-item="${talk.dataset.item}"]`);
    const row = item && rowsOf(item)[Number(talk.dataset.last)];
    if (row) insertUnder(row, talk);
    else section?.querySelector("[data-whole]")?.append(talk);
  }

  // On the overview: what you asked, by step and in the order you asked it, with the file and lines each is about, and
  // the way to it.
  function listTalks() {
    const list = guide.querySelector(".guide-yours");
    if (!list) return;
    const asked = [...guide.querySelectorAll(".guide-page .guide-exchange")];
    list.hidden = !asked.length;
    const groups = sections().slice(1).map((section) => {
      const mine = asked.filter((exchange) => section.contains(exchange));
      const order = [...guide.querySelectorAll(".guide-asked .guide-exchange")].map((exchange) => exchange.dataset.question);
      mine.sort((one, other) => order.indexOf(one.dataset.question) - order.indexOf(other.dataset.question));
      if (!mine.length) return null;
      const heading = element("h3", "", `${section.dataset.step}. ${titleOf(Number(section.dataset.step))}`);
      return element("section", "", heading, element("ol", "plain", ...mine.map(rowFor)));
    });
    list.querySelector("[data-yours]").replaceChildren(...groups.filter(Boolean));
  }

  function rowFor(exchange) {
    const state = "waiting" in exchange.dataset ? " (being answered)" : exchange.querySelector(".session-error") ? " (not answered)" : "";
    const button = element(
      "button", "guide-yours-row", element("span", "", exchange.querySelector("[data-said]").textContent),
      element("span", "fine", `${exchange.dataset.askedOf}${state}`),
    );
    button.type = "button";
    button.title = exchange.dataset.in;                 // the whole path, where the row has room for the file's name
    button.dataset.toQuestion = exchange.dataset.question;
    return element("li", "", button);
  }

  const exchangeOf = (question) => guide.querySelector(`.guide-page .guide-exchange[data-question="${question}"]`);

  function goToQuestion(question) {
    const exchange = exchangeOf(question);
    if (!exchange) return;
    goAnd(Number(exchange.closest(".guide-talk").dataset.n), () => {
      const item = exchange.closest(".guide-item");
      if (item && "closed" in item.dataset) toggle(item);
      const talk = exchange.closest(".guide-fold");
      if ("closed" in talk.dataset) toggleFold(talk);
      exchange.scrollIntoView({ block: "center" });
    });
  }

  // The bar says that Claude is answering, and then that it has, until you have the answer in front of you: by then you may
  // well be reading something else. Either is the way to it.
  let awaited = "";            // the question whose answer you have not seen
  const watcher = new IntersectionObserver((seenNow) => {
    if (!seenNow.some((entry) => entry.isIntersecting) || "answering" in guide.dataset) return;
    awaited = "";
    sayNews();
  });

  function sayNews() {
    const button = guide.querySelector("[data-news]");
    if (!button) return;
    const waiting = guide.querySelector(".guide-page .guide-exchange[data-waiting]");
    const before = awaited;
    if (waiting) awaited = waiting.dataset.question;
    const exchange = awaited && exchangeOf(awaited);
    button.hidden = !exchange;
    watcher.disconnect();
    if (!exchange) {
      awaited = "";
      return;
    }
    button.dataset.toQuestion = awaited;
    // In a narrow panel it is the dot alone, which is still once Claude has answered.
    button.replaceChildren(element("span", waiting ? "guide-pulse" : "guide-pulse is-still"), element("span", "guide-wide", waiting ? "Answering" : "Answered"));
    button.setAttribute("aria-label", waiting ? "Answering" : "Answered");
    button.title = waiting ? "Go to the question Claude is answering" : "Go to Claude’s answer";
    if (waiting) return;
    if (before) document.getElementById("told").textContent = "Claude has answered.";
    watcher.observe(exchange);
  }

  // Take in what was asked and answered since, and nothing else of the page.
  async function refreshTalks() {
    const fresh = await fetchGuide();
    if (!fresh) return;
    if (fresh.dataset.session !== guide.dataset.session) return takeIn(fresh);
    const now = fresh.querySelector(".guide-asked");
    const was = parts.get("guide-asked");
    if (!now || !was) return;
    const answered = "answering" in guide.dataset && !("answering" in fresh.dataset);
    for (const name of ["asked", "answering", "canAsk", "later", "laterCost"]) {
      if (name in fresh.dataset) guide.dataset[name] = fresh.dataset[name];
      else delete guide.dataset[name];
    }
    const sent = now.outerHTML;
    const part = document.adoptNode(now);
    was.part.replaceWith(part);
    parts.set("guide-asked", { part, sent });
    placeTalks();
    findAgain();
    if (answered) {
      seen = "";                             // it is news on its row, unless you have the keyboard here
      noteSeen();
    }
  }

  // ------------------------------------------------------- making one

  // Bring the guide up to date with new commits. What Claude has to read again first is said before you press the button.
  function openUpdate() {
    const dialog = guide.querySelector("#update-guide");
    const form = dialog.querySelector("form");
    refuse(form, "");
    sayReading(form);
    dialog.showModal();
  }

  function sayReading(form) {
    const line = form.querySelector("[data-reading-again]");
    const [until, cost] = JSON.parse(form.dataset.reading)[form.elements.model.value] ?? [];
    const why = until ? "It has been over an hour since Claude last worked on this guide" : "Another model worked on this guide last";
    line.hidden = !cost || Boolean(until && Date.now() < Date.parse(until));
    line.textContent = `${why}, so Claude has to read all of it again first. That adds about ${cost}.`;
  }

  async function update(form, more = {}) {
    refuse(form, "");
    const button = form.querySelector("button[type=submit]");
    button.disabled = true;
    const done = await send(form.action, { ...Object.fromEntries(new FormData(form)), ...more }, (words, status) => refuse(form, words, status === 423));
    button.disabled = false;
    if (!done) return;
    form.closest("dialog")?.close();
    await refresh();
    look(WRITING);
    tellWindow();
  }

  root.addEventListener("submit", async (event) => {
    const form = event.target;
    if (form.matches("[data-guide-update]")) {
      event.preventDefault();
      return update(form);
    }
    if (form.matches("[data-guide-comment]")) {
      event.preventDefault();
      return addComment(form);
    }
    if (form.matches("[data-measure]")) {
      event.preventDefault();
      return measure(form);
    }
    if (form.matches("[data-guide-question], [data-change]")) {
      event.preventDefault();
      return ask(form);
    }
    if (!form.matches("[data-guide-make], [data-guide-stop]")) return;
    event.preventDefault();
    const button = form.querySelector("button[type=submit]");
    button.disabled = true;                 // it takes a moment, and one click is enough
    const done = await send(form.action, Object.fromEntries(new FormData(form)));
    button.disabled = false;
    if (!done) return;
    say("");
    form.closest("dialog")?.close();
    await refresh();
    look(WRITING);
    tellWindow();
  });

  // What earlier guides came to with the model and effort chosen, once there have been any.
  function sayCost(form) {
    const line = form.querySelector("[data-cost-of]");
    const words = JSON.parse(form.dataset.costs)[`${form.elements.model.value} ${form.elements.effort.value}`] ?? "";
    line.textContent = words;
    line.hidden = !words;
  }

  root.addEventListener("change", (event) => {
    const form = event.target.closest("[data-guide-make]");
    if (form) sayCost(form);
    const other = event.target.closest("[data-guide-update]");
    if (other) sayReading(other);
  });

  // ------------------------------------------------------ keeping current

  // The page's contents, as the server has them now.
  async function fetchGuide() {
    try {
      const response = await fetch(`${address}?partial=1`, { headers: { "X-Requested-With": "fetch" } });
      return response.ok ? new DOMParser().parseFromString(await response.text(), "text/html").querySelector(".guide") : null;
    } catch {
      return null;                          // the next look will do
    }
  }

  async function refresh() {
    const fresh = await fetchGuide();
    if (fresh) takeIn(fresh);
  }

  // Take in what is new on the server's page. A part that is as it was stays as it is, with your place in it.
  function takeIn(fresh) {
    if (!sections().length || !fresh.querySelector(".guide-page") || fresh.dataset.session !== guide.dataset.session) {
      // Another guide opens at the step it was left at, or at the overview, and not at the one you had open in this one.
      history.replaceState(null, "", location.pathname + location.search);
      guide.replaceWith(document.adoptNode(fresh));
      guide = root.querySelector(".guide");
      parts = partsOf(guide);
    } else {
      const reading = whereReading();
      const written = whatWritten();
      const choosing = whatChoosing();
      // Once the guide has been updated, the step you are at can have another number, or be gone.
      const renewed = fresh.dataset.updatedFrom && fresh.dataset.updatedFrom === guide.dataset.commit;
      const now = partsOf(fresh);
      for (const name of Object.keys(guide.dataset)) if (!(name in fresh.dataset)) delete guide.dataset[name];
      Object.assign(guide.dataset, fresh.dataset);
      for (const [name, was] of parts) if (!now.has(name)) was.part.remove();
      let last = null;
      for (const [name, is] of now) {
        const was = parts.get(name);
        const part = was && was.sent === is.sent ? was.part : document.adoptNode(is.part);
        if (was && part !== was.part) was.part.replaceWith(part);
        else if (!was) last ? last.after(part) : guide.prepend(part);
        is.part = last = part;
      }
      parts = now;
      const stepNow = (step) => sections().find((section) => (renewed ? section.dataset.was : section.dataset.step) === step);
      if (renewed && wanted()) history.replaceState(null, "", `#at-${stepNow(String(wanted()))?.dataset.step ?? 0}`);
      putBack(written, stepNow);
      if (choosing) goOnChoosing(choosing);
      start();
      return goOnReading(reading);
    }
    start();
  }

  // The list of the steps, if you have it open, and which of them the keyboard is on. The bar is drawn anew with each step
  // that Claude has written.
  function whatChoosing() {
    const menu = guide.querySelector(".step-menu[open]");
    if (!menu) return null;
    const field = menu.querySelector("input");
    const typing = field === document.activeElement ? [field.selectionStart, field.selectionEnd] : null;
    return { menu, words: field.value, typing, on: menu.contains(document.activeElement) ? document.activeElement.dataset.go ?? "" : null };
  }

  function goOnChoosing({ menu, words, typing, on }) {
    if (menu.isConnected) return;
    const now = guide.querySelector(".step-menu");
    const field = now.querySelector("input");
    now.dataset.goesOn = "";                 // you had it open already: see where it is opened
    now.open = true;
    field.value = words;
    narrow(now);
    if (typing) {
      field.focus({ preventScroll: true });
      field.setSelectionRange(...typing);
    } else if (on !== null) (on ? choiceOf(on) : now.querySelector("summary"))?.focus({ preventScroll: true });
  }

  // ---------------------------------------- a file or a function, by its name

  // The box over the list of the steps. The list is as it always is until you type in it. Then it is of the steps that have
  // that in their own names or in those of the functions and files they show, which are under them. The keyboard stays in
  // the box: the arrows go up and down the list, and Enter goes to the row that is filled.
  let filled = null;           // that row

  function fill(row) {
    filled?.classList.remove("is-picked");
    filled = row ?? null;
    filled?.classList.add("is-picked");
  }

  function narrow(menu) {
    const words = plain(menu.querySelector("input").value.trim());
    const has = (text) => Boolean(words) && plain(text).includes(words);
    const marked = [];
    const mark = (place) => {
      const { text, nodes } = textIn(place);
      if (has(text)) marked.push(rangeIn(nodes, plain(text).indexOf(words), words.length));
    };
    let first = null;
    for (const old of menu.querySelectorAll(".step-name")) old.remove();
    menu.querySelector(".step-choices").classList.toggle("is-looking", Boolean(words));
    for (const choice of menu.querySelectorAll(".step-choice")) {
      const { names, files } = JSON.parse(choice.dataset.held ?? '{"names": [], "files": []}');
      const under = [
        ...names.filter(([name]) => has(name)).map(([name, path, item, row]) => namedRow(choice, { name, path, item, row, where: path.split("/").at(-1) })),
        ...files.filter(([path]) => has(path)).map(([path, item]) => namedRow(choice, { name: path, path, item, where: "file" })),
      ];
      const own = has(choice.dataset.title);
      choice.hidden = Boolean(words) && !own && !under.length;
      choice.after(...under);
      mark(choice.querySelector(".step-what"));
      for (const row of under) mark(row.firstElementChild);
      first ??= own ? choice : under[0];
    }
    menu.querySelector(".step-none").hidden = !words || Boolean(first);
    fill(first);
    paintRanges("guide-named", marked);
  }

  function namedRow(choice, { name, path, item, row, where }) {
    const there = guide.querySelector(`.guide-page[data-step="${choice.dataset.go}"] .guide-item[data-item="${item}"]`);
    const done = there && "done" in there.dataset ? [element("span", "is-done", "Done")] : [];
    const made = element("button", "step-name", element("span", "", name), ...done, element("span", "", where));
    made.type = "button";
    made.title = path;
    Object.assign(made.dataset, { go: choice.dataset.go, item }, row === undefined ? {} : { row, name });
    return made;
  }

  root.addEventListener("input", (event) => {
    const menu = event.target.closest(".step-menu");
    if (menu) narrow(menu);
  });

  // Opened, it has the keyboard in the box. Closed, it is put back to the whole list, for the next time.
  root.addEventListener("toggle", (event) => {
    const menu = event.target;
    if (!menu.matches(".step-menu")) return;
    const field = menu.querySelector("input");
    if (!menu.open) {
      field.value = "";
      narrow(menu);
    } else if ("goesOn" in menu.dataset) delete menu.dataset.goesOn;
    else field.focus({ preventScroll: true });
  }, true);

  root.addEventListener("keydown", (event) => {
    if (!event.target.closest(".step-find input") || event.isComposing) return;
    const menu = event.target.closest(".step-menu");
    if (event.key === "Escape" && event.target.value) {
      event.preventDefault();
      event.stopPropagation();               // or the list would close: what you typed goes first
      event.target.value = "";
      narrow(menu);
    } else if (event.key === "Enter") {
      event.preventDefault();
      filled?.click();
    } else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      const rows = [...menu.querySelectorAll(".step-choice:not([hidden]), .step-name")];
      if (!rows.length) return;
      const from = filled ? rows.indexOf(filled) : rows.findIndex((row) => row.hasAttribute("aria-current"));
      fill(rows[Math.max(0, Math.min(rows.length - 1, from + (event.key === "ArrowDown" ? 1 : -1)))]);
      filled.scrollIntoView({ block: "nearest" });
      document.getElementById("told").textContent = filled.getAttribute("aria-label") ?? [...filled.children].map((part) => part.textContent).join(", ");
    }
  });

  // What you have gone to by its name: an item, at the top of the page, or a function, by the line of the item that begins it
  // or says that the item is inside of it. Its name is marked there until you go to another step or find something.
  function land({ item: mark, row, name }) {
    const item = here().querySelector(`.guide-item[data-item="${mark}"]`);
    if (!item) return;
    if ("closed" in item.dataset) toggle(item);
    const line = row === undefined ? null : [...item.querySelectorAll(".guide-code .guide-within"), ...rowsOf(item)][Number(row)];
    const { text, nodes } = line ? textIn(line.cells[2]) : { text: "", nodes: [] };
    if (!line || !text.includes(name)) return window.scrollBy(0, item.getBoundingClientRect().top - underBar() - 12);
    const range = rangeIn(nodes, text.indexOf(name), name.length);
    paintRanges("guide-landed", [range]);
    bring(range, line.cells[2]);
  }

  // What you have written about a step, or after a question in it, and not sent yet, for when the step is drawn anew.
  function whatWritten() {
    return [...guide.querySelectorAll(".guide-page .guide-question:not([data-item]) textarea")]
      .filter((field) => field.value || field === document.activeElement)
      .map((field) => ({
        step: field.closest(".guide-page").dataset.step, why: field.form.dataset.why, value: field.value, field,
        typing: field === document.activeElement ? [field.selectionStart, field.selectionEnd] : null,
      }));
  }

  function putBack(written, stepNow) {
    for (const { step, why, value, field, typing } of written) {
      if (field.isConnected) continue;
      const forms = [...(stepNow(step)?.querySelectorAll(".guide-question:not([data-item])") ?? [])];
      const to = (forms.find((form) => form.dataset.why === why) ?? forms.find((form) => !form.dataset.why))?.elements.question;
      if (!to || to.value) continue;
      to.value = value;
      if (typing) setTimeout(() => { to.focus({ preventScroll: true }); to.setSelectionRange(...typing); }, 0);      // once it is on show
    }
  }

  // The line at the top of what you can see, so that it can be found again when the step is drawn anew: by the item it is in,
  // or else by what it says. In case it is not there any more, the first item under it comes along.
  function whereReading() {
    const steady = here() && topmost("dialog");
    if (!steady) return [];
    const under = [...here().querySelectorAll(".guide-item > header")].find((header) => header.getBoundingClientRect().top > steady.getBoundingClientRect().top);
    return [steady, under].filter(Boolean).map((part) => {
      const item = part.closest(".guide-item");
      const row = item ? rowsOf(item).indexOf(part.closest("tr[data-row]")) : -1;
      return { part, item: item?.dataset.item, row, says: part.textContent, name: part.localName, top: part.getBoundingClientRect().top };
    });
  }

  function goOnReading(places) {
    for (const { part, item, row, says, name, top } of places) {
      let now = part.isConnected ? part : null;
      if (!now && item) {
        const found = here().querySelector(`.guide-item[data-item="${item}"]`);
        now = found && (rowsOf(found)[row] ?? found.querySelector("header"));
      }
      now ??= item ? null : [...here().querySelectorAll(name)].find((each) => each.textContent === says);
      if (now?.offsetParent) return window.scrollBy(0, now.getBoundingClientRect().top - top);
    }
  }

  let timer = null;
  const pace = () => {
    if ("answering" in guide.dataset) return ANSWERING;
    return "making" in guide.dataset || "looking" in guide.dataset || guide.querySelector("[data-measuring]") ? WRITING : RESTING;
  };

  function look(wait) {
    clearTimeout(timer);
    timer = setTimeout(async () => {
      if (!document.hidden) await check();
      look(pace());
    }, wait);
  }

  async function check() {
    let now;
    try {
      const about = new URLSearchParams({ session: guide.dataset.session ?? "", looking: document.hasFocus() ? "1" : "0" });
      const response = await fetch(`${address}/status?${about}`, { headers: { Accept: "application/json" } });
      if (!response.ok) return;
      now = await response.json();
    } catch {
      return;
    }
    if (now.version !== guide.dataset.version) {
      const [updating, was] = ["updating" in guide.dataset, guide.dataset.commit];
      await refresh();
      if (updating && !("updating" in guide.dataset)) {
        document.getElementById("told").textContent = guide.dataset.commit === was ? "The guide was not updated." : "The guide has been updated.";
        seen = "";                           // it is news on its row, unless you have the keyboard here
        noteSeen();
      }
    }
    else if ("asked" in now && now.asked !== guide.dataset.asked) await refreshTalks();
    for (const line of guide.querySelectorAll(".guide-page [data-doing]")) if (now.doing) line.textContent = `${now.doing}…`;
    const cost = guide.querySelector("[data-cost]");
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

  // A finished guide is news on its row until you have looked at it: until this page has it on show with the keyboard,
  // or you do something in it. Being on the screen is not enough, since it may have finished with nobody there.
  async function noteSeen() {
    const session = guide.dataset.session;
    if (!session || session === seen || document.hidden || "making" in guide.dataset || !document.hasFocus()) return;
    seen = session;
    if (await send(`/session/${encodeURIComponent(session)}/seen`)) tellWindow();
  }
  for (const doing of ["focus", "pointerdown", "keydown", "wheel"]) window.addEventListener(doing, () => setTimeout(noteSeen, 0), { passive: true });

  // -------------------------------------------- where lines are in their file

  // The whole file that an item's lines are from, in a dialog over the guide: at those lines, which are marked, with what
  // the pull request changes. It is there to look around in, and nothing in it can be asked about or changed.
  const dialog = document.getElementById("whole-file");

  async function openFile(item) {
    let text;
    try {
      const about = new URLSearchParams({ session: guide.dataset.session, item: item.dataset.item });
      const response = await fetch(`${address}/file?${about}`, { headers: { "X-Requested-With": "fetch" } });
      text = await response.text();
      if (!response.ok) return say(text.slice(0, 600));
    } catch {
      return say("Could not reach the app. Is it still running?");
    }
    say("");
    const view = document.adoptNode(new DOMParser().parseFromString(text, "text/html").querySelector(".file-view"));
    dialog.replaceChildren(view);
    dialog.showModal();
    lookAround(view);
  }

  dialog.addEventListener("close", () => dialog.replaceChildren());         // a long file is a lot of page to keep

  // The backdrop beside a dialog is the dialog's own, and a click on it closes the dialog.
  root.addEventListener("click", (event) => {
    if (event.target.nodeName !== "DIALOG") return;
    const box = event.target.getBoundingClientRect();
    if (event.clientX < box.left || event.clientX > box.right || event.clientY < box.top || event.clientY > box.bottom) event.target.close();
  });

  // While the file is open, the wheel is for it, wherever the browser would send it. A browser goes on sending the wheel to
  // what it last scrolled until the pointer has moved or some time has passed: to the guide, that is, if you scrolled that
  // and then opened the file. So this scrolls the file itself.
  window.addEventListener("wheel", (event) => {
    const scroller = dialog.open && !event.ctrlKey && dialog.querySelector(".file-scroll");
    if (!scroller) return;
    event.preventDefault();
    const unit = event.deltaMode === WheelEvent.DOM_DELTA_LINE ? 18 : event.deltaMode === WheelEvent.DOM_DELTA_PAGE ? scroller.clientHeight : 1;
    scroller.scrollBy({ left: event.deltaX * unit, top: event.deltaY * unit, behavior: "instant" });
  }, { passive: false, capture: true });

  function lookAround(view) {
    const scroller = view.querySelector(".file-scroll");
    const where = view.querySelector(".file-where");
    const map = view.querySelector(".file-map");
    const count = view.querySelector("[data-change-at]");
    const rows = scroller.querySelectorAll("tr");
    const [first, last] = [Number(view.dataset.first), Number(view.dataset.last)];
    const changes = JSON.parse(view.dataset.changes);
    const scopes = JSON.parse(view.dataset.scopes);
    const high = scroller.querySelector("table").offsetHeight / rows.length;        // no line wraps, so all are as high
    let change = -1;                           // the change you were last taken to, until you scroll by yourself

    // Bring some rows a third of the way down, or as near the top as they need to be for all of them to be seen.
    function bring(from, to) {
      const room = scroller.clientHeight - (to - from + 1) * high;
      scroller.scrollTop = from * high - Math.max(Math.min(room / 2, scroller.clientHeight / 3), high * 4);
    }

    // The lines that begin what the top line you can see is inside of stay over it.
    function sayWhere() {
      let held = [];
      for (let lines = 0; lines < 4; lines = held.length) {
        const top = Math.floor(scroller.scrollTop / high + 0.01) + lines;
        held = scopes.filter(([from, to]) => from < top && top <= to).slice(-4);
        if (held.length <= lines) break;
      }
      const said = held.map(([row]) => row).join();
      if (where.dataset.said === said) return;
      where.dataset.said = said;
      const table = element("table", "", element("tbody", "", ...held.map(([row]) => {
        const line = rows[row].cloneNode(true);
        line.className = "";
        // Its columns as wide as those under it, which the longest numbers and the signs make them.
        [0, 1].forEach((at) => Object.assign(line.cells[at].style, { boxSizing: "border-box", minWidth: `${rows[row].cells[at].offsetWidth}px` }));
        line.addEventListener("click", () => { scroller.scrollTop = (row - held.length) * high; });
        return line;
      })));
      where.replaceChildren(...(held.length ? [table] : []));
    }

    // The change each button goes to: the one after or before the one you were taken to, or, once you have scrolled by
    // yourself, the first that begins below or above the middle of what you can see. There may be none that way.
    function changeBy(by) {
      if (change >= 0) return changes[change + by] ? change + by : -1;
      const middle = (scroller.scrollTop + scroller.clientHeight / 2) / high;
      return by > 0 ? changes.findIndex(([from]) => from > middle) : changes.findLastIndex(([from]) => from < middle);
    }

    function sayChange() {
      if (!count) return;
      const middle = (scroller.scrollTop + scroller.clientHeight / 2) / high;
      const at = change >= 0 ? change : changes.findIndex(([from, to]) => from <= middle && middle < to + 1);
      count.textContent = at < 0 ? `${changes.length} change${changes.length === 1 ? "" : "s"}` : `Change ${at + 1} of ${changes.length}`;
      for (const button of view.querySelectorAll("[data-change]")) button.disabled = changeBy(Number(button.dataset.change)) < 0;
    }

    function goToChange(by) {
      const to = changeBy(by);
      if (to < 0) return;
      change = to;
      bring(...changes[to]);
      sayChange();
    }

    // Beside the scrollbar, the whole file at once: what the pull request changes, and the lines you came from.
    const mark = (name, from, to) => {
      const made = element("span", name);
      Object.assign(made.style, { top: `${from / rows.length * 100}%`, height: `${(to - from + 1) / rows.length * 100}%` });
      return made;
    };
    const kinds = ["", "is-new", "is-old", "is-both"];
    map.append(...changes.map(([from, to, kind]) => mark(kinds[kind], from, to)), mark("is-here", first, last));
    map.addEventListener("click", (event) => {
      const box = map.getBoundingClientRect();
      const row = Math.round((event.clientY - box.top) / box.height * rows.length);
      bring(row, row);
    });

    view.addEventListener("click", (event) => {
      const button = event.target.closest("button");
      if (button?.dataset.change) goToChange(Number(button.dataset.change));
      else if (button && "backToLines" in button.dataset) {
        change = -1;
        bring(first, last);
      }
    });
    for (const doing of ["wheel", "keydown", "pointerdown"]) {
      scroller.addEventListener(doing, () => { change = -1; }, { passive: true });
    }
    // The lines over the top scroll sideways with the rest.
    scroller.addEventListener("scroll", () => { sayWhere(); sayChange(); where.scrollLeft = scroller.scrollLeft; }, { passive: true });
    bring(first, last);
    sayWhere();
    sayChange();
    scroller.focus({ preventScroll: true });
  }

  // ------------------------------------------------------------- finding

  // Ctrl+F, or ⌘F on a Mac. The box is as the window's GitHub panel has it: it finds as you type, says which match you are at
  // and of how many, and Enter and Shift+Enter go from one to the next. A browser's own find would see only the step that is
  // on show, and nothing that is closed in it, so this one has the words of the whole guide, and goes from step to step.
  //
  // A match in something closed opens that, and it closes again as you go on to the next, unless you have pressed or typed in
  // it by then. What you are at as you close the box stays open, since that is what you were looking for. None of this
  // changes what you are done with.
  //
  // The matches are marked with no change to the page: they are ranges of its text, and the stylesheet has their colors.
  const finder = document.getElementById("guide-find");
  const sought = finder.querySelector("input");
  const isMac = /mac/i.test(navigator.platform);
  const MOST_TICKS = 24;       // over a step's stretch of the bar, where more would run together
  // What there is to read in a guide, piece by piece. What its buttons say is not, nor is what is in the boxes you write in.
  // The map is a picture of the steps, and says nothing that they do not.
  const PASSAGES = [
    "h1", ".guide-prose > p", ".guide-because", ".guide-note", ".guide-latest", ".guide-what > b", ".guide-why-here",
    ".guide-diagram h2", ".guide-flow > p", ".guide-flow li > span", ".guide-sources > a", ".guide-sources > :is(a, span) + span",
    ".guide-path", ".guide-see", ".guide-within > td:nth-child(3)", ".guide-code [data-row] > td:nth-child(3)",
    ".guide-why > h3 .guide-name > span:first-child", ".guide-folded > p:not(.guide-sources, .guide-after, .fine)",
    "[data-said]", "div.guide-said > p:not(.guide-sources, .guide-after, .guide-waiting, .session-error, .fine)", ".guide-box > header > b",
  ].join();
  let matches = [];            // each has the passage it is in, where in what that says, and the number of the step
  let at = -1;                 // the one you are at, of those
  let turned = false;          // whether finding has taken you to another step since you opened the box

  // Text as it is looked for: without its case, any space a plain one, and quotation marks straight. It is as long as it was, so
  // that a place in it is the same place in the text.
  function plain(text) {
    let low = text.toLowerCase();
    if (low.length !== text.length) low = text.replace(/[^]/gu, (each) => (each.toLowerCase().length === each.length ? each.toLowerCase() : each));
    return low.replace(/\s/g, " ").replace(/[\u2018\u2019]/g, "'").replace(/[\u201c\u201d]/g, '"');
  }

  // What a part of the page says, and the pieces of text that say it, each with where in that it begins. The tags on it, such as
  // Updated, are not of it, and nor is what the list of the steps says under a step's name.
  function textIn(place) {
    const nodes = [];
    let text = "";
    const kept = (node) => {
      if (node.nodeType === Node.TEXT_NODE) return NodeFilter.FILTER_ACCEPT;
      return node.matches(".tag, .step-about") ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_SKIP;
    };
    const walk = document.createTreeWalker(place, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT, kept);
    while (walk.nextNode()) {
      nodes.push([walk.currentNode, text.length]);
      text += walk.currentNode.data;
    }
    return { text, nodes };
  }

  function rangeIn(nodes, from, length) {
    const [first, firstAt] = nodes.findLast(([, begins]) => begins <= from);
    const [last, lastAt] = nodes.findLast(([, begins]) => begins < from + length);
    const range = document.createRange();
    range.setStart(first, from - firstAt);
    range.setEnd(last, from + length - lastAt);
    return range;
  }

  // Color some text. A browser too old to do that goes to a match without marking it.
  function paintRanges(name, ranges) {
    if (!window.Highlight) return;
    const all = new Highlight();
    for (const range of ranges) all.add(range);
    CSS.highlights.set(name, all);
  }

  // Made when it is first needed. There can be thousands of matches, as for one letter, and only those of the step on show need it.
  const rangeOf = (match) => (match.range ??= rangeIn(match.nodes, match.from, match.length));

  function seek() {
    const words = plain(sought.value);
    matches = [];
    if (!words.trim()) return;
    const asking = "questions" in guide.dataset;
    for (const section of sections()) {
      for (const place of section.querySelectorAll(PASSAGES)) {
        if (!plain(place.textContent).includes(words) || (!asking && place.closest("[data-ask]"))) continue;
        const { text, nodes } = textIn(place);
        const said = plain(text);
        for (let from = said.indexOf(words); from >= 0; from = said.indexOf(words, from + words.length)) {
          matches.push({ place, text, nodes, from, length: words.length, step: Number(section.dataset.step) });
        }
      }
    }
  }

  // What has to be open for a match to be seen: its item, unless it is in the item's heading or the line under that, and the
  // question that it is the answer to.
  const holders = ({ place }) => [place.closest(".guide-inside")?.closest(".guide-item"), place.closest(".guide-folded")?.closest(".guide-fold")].filter(Boolean);
  const setPart = (part, closed) => (part.matches(".guide-item") ? setItem(part, closed) : setFold(part, closed));
  const foundOpen = () => [...guide.querySelectorAll("[data-found]")];

  // Open what a match is in, and close what was opened for another. With no match, only close. What you are looking at stays
  // where it is on the screen.
  function openFor(match) {
    const needed = match ? holders(match) : [];
    const closed = needed.filter((part) => "closed" in part.dataset);
    for (const part of closed) {
      setPart(part, false);
      part.dataset.found = "";
    }
    const over = foundOpen().filter((part) => !needed.includes(part));
    if (over.length) {
      holding(match ? match.place : topmost("[data-found] > .guide-inside, [data-found] > .guide-folded"), () => {
        for (const part of over) {
          setPart(part, true);
          delete part.dataset.found;
        }
      });
    }
    if (wanted() && (closed.length || over.length)) widen(here());
  }

  // Something that was opened for a match is as if you had opened it, once you do anything in it.
  const keepOpen = (part) => (part.matches(".guide-item") ? keepSo(part) : keepFoldSo(part));
  for (const doing of ["pointerdown", "focusin"]) {
    root.addEventListener(doing, (event) => {
      for (const part of foundOpen()) if (part.querySelector(":scope > .guide-inside, :scope > .guide-folded").contains(event.target)) keepOpen(part);
    });
  }

  // Scroll to some text if it is out of sight, or behind the bar or the box. A long line of code scrolls sideways to it, too.
  function bring(range, place) {
    const code = place.matches("td") && place.closest(".guide-code");
    if (code) {
      const [words, edge] = [range.getBoundingClientRect(), code.getBoundingClientRect()];
      if (words.left < edge.left || words.right > edge.right) code.scrollLeft += words.left - edge.left - code.clientWidth / 3;
    }
    finder.style.translate = "";
    const words = range.getBoundingClientRect();
    const top = Math.max(underBar() + 44, finder.hidden ? 0 : finder.getBoundingClientRect().bottom + 8);      // an item's heading is under the bar
    const bottom = document.documentElement.clientHeight - 24;
    if (words.top < top || words.bottom > bottom) window.scrollBy(0, words.top - top - (bottom - top) / 3);
    // At the top of the page there is no scrolling text out from behind the box, so the box makes way.
    const [now, box] = [range.getBoundingClientRect(), finder.getBoundingClientRect()];
    if (now.bottom > box.top && now.top < box.bottom && now.right > box.left) finder.style.translate = `0 ${now.bottom + 8 - box.top}px`;
  }

  function goToMatch(index) {
    at = index;
    const match = matches[at];
    if (match.step !== wanted()) {
      // At once, since it has to be on show to be scrolled to. A browser's Back goes to where you were before you looked, however
      // many steps this has taken you through since.
      history[turned ? "replaceState" : "pushState"](null, "", `#at-${match.step}`);
      turned = true;
      show({ top: true });
    }
    openFor(match);
    bring(rangeOf(match), match.place);
    sayFound();
  }

  function sayFound() {
    const step = wanted();
    const mine = matches.filter((match) => match.step === step);
    const said = at >= 0 || !matches.length ? `${at + 1}/${matches.length}` : mine.length ? `${mine.length} of ${matches.length} here` : `${matches.length} in other steps`;
    finder.querySelector("output").textContent = sought.value.trim() ? said : "";
    if (at < 0) finder.style.translate = "";
    for (const button of finder.querySelectorAll("[data-find]")) button.disabled = !matches.length;
    paintRanges("guide-found", mine.filter((match) => match !== matches[at]).map(rangeOf));
    paintRanges("guide-found-now", at < 0 ? [] : [rangeOf(matches[at])]);
    for (const stretch of guide.querySelectorAll("[data-strip]")) {
      const there = matches.flatMap((match, index) => (match.step === Number(stretch.dataset.strip) ? [index] : []));
      const count = Math.min(there.length, MOST_TICKS);
      const now = there.includes(at) ? Math.floor(there.indexOf(at) * count / there.length) : -1;
      const ticks = Array.from({ length: count }, (_, index) => element("i", index === now ? "is-now" : ""));
      stretch.replaceChildren(...(count ? [element("span", "guide-ticks", ...ticks)] : []));
    }
  }

  // The first match in this step from where you are: from the one you were at, if you are typing more of it, or else from the
  // top of what you can see. If there is none after that, it is the first in the step, and -1 if the step has none.
  function nearest(from) {
    const step = wanted();
    const mine = matches.flatMap((match, index) => (match.step === step ? [index] : []));
    const isAfter = (match) => {
      if (!from?.place.isConnected || from.step !== match.step) {
        const seen = [...holders(match), match.place].findLast((part) => part.offsetParent) ?? match.place;      // or what it is closed in
        return seen.getBoundingClientRect().bottom > underBar();
      }
      return from.place === match.place ? match.from >= from.from : Boolean(from.place.compareDocumentPosition(match.place) & Node.DOCUMENT_POSITION_FOLLOWING);
    };
    return mine.find((index) => isAfter(matches[index])) ?? mine[0] ?? -1;
  }

  // As you type, which never takes you to another step. If this one has none, the box says how many the others have, and Enter
  // goes to them.
  function lookFor() {
    const was = matches[at];
    seek();
    const to = nearest(was);
    if (to >= 0) return goToMatch(to);
    at = -1;
    openFor(null);
    sayFound();
  }

  function findNext(by) {
    if (!matches.length) return;
    if (at >= 0) return goToMatch((at + by + matches.length) % matches.length);
    // There is none in this step, or you have come to it by yourself.
    const step = wanted();
    const near = by > 0 ? nearest() : matches.findLastIndex((match) => match.step <= step);
    const next = by > 0 ? Math.max(0, matches.findIndex((match) => match.step > step)) : matches.length - 1;
    goToMatch(near >= 0 ? near : next);
  }

  // With the words you looked for before, picked out to type over. Not over a dialog, which has the page to itself.
  function openFind() {
    if (!sections().length || document.querySelector("dialog[open]")) return false;
    const menu = guide.querySelector(".step-menu[open]");
    if (menu) menu.open = false;
    paintRanges("guide-landed", []);
    if (finder.hidden) {
      finder.hidden = false;
      turned = false;
      lookFor();
    }
    sought.focus({ preventScroll: true });
    sought.select();
    return true;
  }

  function closeFind() {
    for (const part of foundOpen()) keepOpen(part);
    matches = [];
    at = -1;
    sayFound();
    finder.hidden = true;
  }

  // You have gone to another step by yourself. What was opened in the one you left closes, and the next match is from here.
  function wentElsewhere() {
    paintRanges("guide-landed", []);
    if (finder.hidden) return;
    openFor(null);
    at = -1;
    sayFound();
  }

  // Some of the page has been drawn anew, or it shows more or less than it did. Find it all again, and stay at the match you
  // were at if it is still there.
  function findAgain() {
    if (finder.hidden) return;
    if (!sections().length) return closeFind();
    const was = matches[at];
    seek();
    const itemOf = ({ place }) => place.closest(".guide-item")?.dataset.item;
    const same = (match) => match.from === was.from && (match.place === was.place || (!was.place.isConnected && match.text === was.text && itemOf(match) === itemOf(was)));
    at = was ? matches.findIndex(same) : -1;
    openFor(matches[at]);
    sayFound();
  }

  sought.addEventListener("input", lookFor);
  finder.addEventListener("keydown", (event) => {
    if (event.isComposing) return;
    if (event.key === "Enter" && event.target === sought) findNext(event.shiftKey ? -1 : 1);
    else if (event.key === "Escape") closeFind();
    else return;
    event.preventDefault();
    event.stopPropagation();
  });
  finder.addEventListener("pointerdown", (event) => { if (event.target !== sought) event.preventDefault(); });      // the keyboard stays in the box
  finder.addEventListener("click", (event) => {
    const button = event.target.closest("button");
    if (button?.dataset.find) findNext(Number(button.dataset.find));
    else if (button) closeFind();
  });

  // In a browser, the same keys again, with the box already open, are for the browser's own find.
  document.addEventListener("keydown", (event) => {
    if (event.altKey || !(isMac ? event.metaKey && !event.ctrlKey : event.ctrlKey && !event.metaKey)) return;
    const key = event.key.toLowerCase();
    if (key === "f" && !event.shiftKey && (inDesktop || document.activeElement !== sought) && openFind()) event.preventDefault();
    else if (key === "g" && isMac && !finder.hidden) {
      event.preventDefault();
      findNext(event.shiftKey ? -1 : 1);
    }
  });

  // The window has those keys before the page does, and a Mac's Edit menu has them by name (see DocketWindow.open_find). With
  // nothing looked for yet, or the box closed, the next match is a matter of opening it.
  window.reviewDocketFind = (what) => {
    if (what === "selection") {
      const words = window.getSelection().toString().trim();
      if (!words) return;
      sought.value = words;
      if (!finder.hidden) lookFor();
    } else if (what === "open" || finder.hidden || !sought.value) openFind();
    else findNext(what === "previous" ? -1 : 1);
  };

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

  // Draw the map to fit the overview's width: it never scrolls sideways. dagre works out where each box goes and the way
  // of each arrow; the boxes are buttons that go to their steps, and the rest is lines and text. With too little room for
  // it to be read, the list of its arrows is there instead.
  function drawMap() {
    const place = guide.querySelector(".guide-map");
    if (!place || !window.dagre) return;
    const room = place.parentElement.clientWidth;
    if (!room) return;                       // not on show, so there is nothing to measure
    const map = JSON.parse(place.dataset.map);
    // The boxes come first, on the page for a moment, to be measured: each is as tall as its words need, and as wide as
    // its longest one.
    const newsOf = (step) => ["is-changed", "is-fresh", "is-unseen"].filter((name) => choiceOf(step)?.classList.contains(name));
    const next = sections().find((section) => Number(section.dataset.step) > 0 && progress(section).done < progress(section).of)?.dataset.step;
    const boxes = new Map(map.nodes.map((node) => {
      const button = element(
        "button", `guide-node${String(node.step) === next ? " is-next" : ""}`,
        element("span", "guide-n", element("span", "", String(node.step))),
        element("span", "", element("b", "", node.label), document.createTextNode(node.note)),
      );
      button.type = "button";
      button.dataset.go = node.step;
      button.title = `Go to step ${node.step}`;
      button.classList.add(...newsOf(node.step));
      return [node.id, button];
    }));
    place.replaceChildren(element("div", "guide-drawn", ...boxes.values()));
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

    const drawn = element("div", "guide-drawn");
    const at = (made, left, top, wide, high) => Object.assign(made.style, { left: `${left}px`, top: `${top}px`, width: `${wide}px`, height: `${high}px` });
    Object.assign(drawn.style, { width: `${width}px`, height: `${height}px` });
    const names = [];
    for (const group of groups) {
      const box = graph.node(`group ${group.id}`);
      const band = element("div", "guide-band");
      const name = element("span", "guide-band-name", group.label);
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
      lines.append(shape("path", { class: "guide-line", d: path }), shape("path", { class: "guide-tip", d: `M${to.x} ${to.y} L${wing(0.42)} L${wing(-0.42)} Z` }));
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
    sayProgress();
  }

  // On the next frame and not at once: this changes how high the page is, which the observer would only have to report
  // again, and the browser complains of that.
  let measured = 0;
  let fitting = 0;
  function fit() {
    if (sections().length) nameHere();
    if (root.clientWidth === measured) return;
    measured = root.clientWidth;
    if (!sections().length) return;
    if (wanted()) widen(here());
    else drawMap();
  }
  new ResizeObserver(() => {
    cancelAnimationFrame(fitting);
    fitting = requestAnimationFrame(fit);
  }).observe(root);

  // ------------------------------------------------------------- to begin

  function start() {
    for (const form of guide.querySelectorAll("[data-guide-make]")) sayCost(form);
    if (sections().length) sayProgress();
    goOnWhereLeft();
    show();
    if (sections().length) placeTalks();
    findAgain();
    noteSeen();
  }

  start();
  look(pace());
})();
