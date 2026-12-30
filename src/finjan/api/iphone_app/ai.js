// The hub's AI keys (#67), in the owner's Setup: one set for every profile. A saved key is
// never shown again: the hub only says that there is one.

import { t } from "../i18n/strings.js";

const NAMES = { gemini: "Google Gemini", claude: "Claude (Anthropic)" };
const TEST_MS = 60000; // the hub gives up on a slow AI before this
const REFUSALS = ["ai_key_refused", "ai_limit_reached", "ai_unavailable", "owner_setup_invalid"];

/** Show the panel. ``call``, ``$`` and ``lang`` as in beans.js; ``problem`` shows a lost sign-in. */
export function showAi({ call, $, lang, problem }) {
  let connections = null;
  let busy = false;
  let note = "ai.loading";

  const chosen = () => $("ai-provider").value || "gemini";

  function redraw() {
    const picked = chosen();
    $("ai-provider").replaceChildren(
      ...Object.entries(NAMES).map(([ai, name]) => {
        const option = document.createElement("option");
        option.value = ai;
        option.textContent = name;
        return option;
      }),
    );
    $("ai-provider").value = picked;
    const found = connections?.find(({ ai }) => ai === picked);
    const state = found?.connected ? (found.in_use ? "ai.in_use" : "ai.saved") : "ai.no_key";
    $("ai-status").textContent = found ? t(lang(), state) : "";
    $("ai-about").textContent = t(lang(), `ai.about_${picked}`);
    $("ai-remove").hidden = !found?.connected;
    $("ai-message").textContent = note ? t(lang(), note) : "";
    for (const id of ["ai-provider", "ai-key", "ai-save", "ai-remove"]) $(id).disabled = busy;
  }

  async function ask(method, body, done) {
    if (busy) return;
    busy = true;
    note = method === "PUT" ? "ai.testing" : "setup.saving";
    redraw();
    const path = method === "GET" ? "/phone/ai" : `/phone/ai/${chosen()}`;
    try {
      const { ok, status, data } = await call(path, { method, body, timeoutMs: TEST_MS });
      if (status === 401 || status === 403) return problem(status, data);
      if (ok) connections = data.connections;
      const code = data?.error?.code;
      note = ok ? done : REFUSALS.includes(code) ? `hub.${code}` : "setup.save_failed";
    } catch {
      note = "setup.check_saved";
    } finally {
      busy = false;
      redraw();
    }
  }

  $("ai-provider").onchange = () => {
    $("ai-key").value = "";
    note = null;
    redraw();
  };
  $("ai-form").onsubmit = (event) => {
    event.preventDefault();
    const key = $("ai-key").value.trim();
    $("ai-key").value = "";
    if (key) ask("PUT", { key }, "ai.works");
  };
  $("ai-remove").onclick = () => ask("DELETE", undefined, "ai.removed");
  $("ai-key").value = "";
  ask("GET", undefined, null);
  return { redraw };
}
