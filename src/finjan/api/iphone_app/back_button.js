// The phone's own Back button (or swipe) goes back inside the app, instead of leaving it.
//
// The app is one page, so the browser knows nothing of its screens. While a screen other than
// home is up, the page keeps one extra entry in the browser's history. Back takes that entry
// away, and this then taps the screen's own Back or Cancel button. A screen with no such button
// now, such as a running brew, stays. On home the entry is gone, so Back leaves the app.

/** The screens Back leaves the app from. */
const OUTER = new Set(["loading", "signin", "home", "problem"]);

/** Every other screen's own way back. */
export const BACK_BUTTONS = {
  check: "check-back",
  adjust: "adjust-back",
  progress: "done",
  editor: "editor-cancel",
  history: "history-back",
  shared: "shared-cancel",
  bag: "bag-cancel",
  "bag-rest": "rest-cancel",
  "bag-coffee": "coffee-cancel",
  "care-edit": "care-cancel",
  "supply-edit": "supply-cancel",
  setup: "setup-back",
  chat: "chat-back",
  "dial-in": "dial-in-back",
  "blind-test": "blind-test-back",
  "first-recipe": "first-back",
  picks: "picks-back",
  report: "report-back",
  connect: "connect-back",
  "water-test": "water-test-close",
};

/** Call the answer with each screen shown. ``page`` is the window. */
export function backButton({ $, page = globalThis }) {
  const { history } = page;
  let view = "loading";
  let moving = false; // our own step in the history is on its way

  const inside = () => history.state?.inside === true;

  function move(step) {
    moving = true;
    history[step]();
  }

  function settle() {
    if (moving) return; // looked at again once the step is done
    if (OUTER.has(view)) {
      if (inside()) move("back");
    } else if (!inside()) {
      history.pushState({ inside: true }, "");
    }
  }

  function moved() {
    if (moving) {
      moving = false;
      settle();
      return;
    }
    if (inside() || OUTER.has(view)) {
      settle();
      return;
    }
    const button = $(BACK_BUTTONS[view]);
    moving = true; // the tap may show another screen: no new entry for it
    if (!button.hidden) button.click();
    // Still inside: take the same entry again, as browsers may skip one added with no touch.
    if (OUTER.has(view)) moving = false;
    else move("forward");
  }

  if (!history?.pushState) return () => {};
  page.addEventListener("popstate", moved);
  return (shown) => {
    view = shown;
    settle();
  };
}
