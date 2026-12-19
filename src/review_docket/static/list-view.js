// Whether this browser hides each row's explanation, said before the list is drawn, so that a list that hides them
// never shows them first. The page's own script, app.js, keeps it from then on: the switch in the list's bar, the w
// key, and each redraw of the list.
try {
  if (localStorage.getItem("view:explanations") === "hidden") {
    document.documentElement.classList.add("explanations-hidden");
  }
} catch {
  // Storage can be refused, as in a private window. Then the explanations show, as they do to begin with.
}
