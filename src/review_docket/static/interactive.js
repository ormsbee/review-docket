// Runs in an interactive's own page, before what Claude wrote (see interactive.py). It tells the page around it how tall the
// interactive is, that it still answers, and what goes wrong in its script. That page takes none of it on trust: what Claude
// wrote can say the same things.
(() => {
  "use strict";
  // What the page is served with keeps it from every request, but says nothing of calls between browsers, which can reach a server
  // too. So those go, and with them any frame in this one, which would have them again.
  for (const name of Object.getOwnPropertyNames(window)) if (/^(webkit)?RTC/.test(name)) delete window[name];
  delete Element.prototype.attachShadow;            // where a frame could not be seen
  const frames = "iframe, frame, object, embed, fencedframe";
  new MutationObserver((changes) => {
    for (const { addedNodes } of changes) {
      for (const node of addedNodes) {
        if (!(node instanceof Element)) continue;
        for (const frame of [node, ...node.querySelectorAll("*")].filter((each) => each.matches(frames))) frame.remove();
      }
    }
  }).observe(document, { childList: true, subtree: true });

  const around = window.parent;
  if (around === window) return;
  const tell = (said) => around.postMessage({ interactive: said }, "*");
  let told = 0;
  const wrong = (words) => { if (told++ < 3) tell({ error: String(words).slice(0, 300) }); };
  addEventListener("error", (event) => wrong(event.message || "Something in it could not be loaded."));
  addEventListener("unhandledrejection", (event) => wrong(event.reason?.message ?? event.reason));
  addEventListener("securitypolicyviolation", (event) => wrong(`It tried to use ${event.blockedURI || "something"} from outside its own file.`));
  addEventListener("message", (event) => { if (event.source === around && event.data?.interactive === "there?") tell({ here: true }); });
  // A link would lead this frame away, to where nothing is shown.
  addEventListener("click", (event) => { if (event.target.closest?.("a[href]:not([href^='#'])")) event.preventDefault(); }, true);
  const measure = () => tell({ height: Math.ceil(document.documentElement.getBoundingClientRect().height) });
  new ResizeObserver(measure).observe(document.documentElement);
  addEventListener("load", measure);
})();
