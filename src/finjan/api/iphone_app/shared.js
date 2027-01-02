// Add a friend's recipe on the iPhone, from an xBloom share link or its QR code (#45).
//
// The person pastes a link or photographs a QR code, sees the recipe, and adds
// it to their own recipes made in Finjan with one tap. Nothing is added before
// that tap. The profile is always the one the hub named when the phone opened
// (decision 0026), so there is no profile picker. A recipe outside the machine's
// limits opens in the editor as a new recipe, to change before it is saved.

import {
  MAX_SIDE,
  answerProblem,
  asNewRecipe,
  greyLevels,
  previewLines,
  previewNote,
  readQrPath,
  scaledSize,
  sharedPath,
} from "../i18n/shared_recipe.js";
import { t } from "../i18n/strings.js";

async function pictureLevels(file) {
  const bitmap = await createImageBitmap(file);
  const { width, height } = scaledSize(bitmap.width, bitmap.height, MAX_SIDE);
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const context = canvas.getContext("2d", { willReadFrequently: true });
  context.drawImage(bitmap, 0, 0, width, height);
  bitmap.close?.();
  return { pixels: greyLevels(context.getImageData(0, 0, width, height).data), width, height };
}

/**
 * Run the "Add from a QR code or link" view. ``call`` is the app's call to the
 * hub, ``$`` finds an element by id, ``lang`` gives the app's language now,
 * ``show`` shows one of the app's views, ``home`` goes back to the home screen
 * and ``openEditor`` opens the recipe editor (#42). The answer's ``redraw``
 * shows the view again in a new language.
 */
export function showSharedRecipes({ call, $, profileId, lang, show, home, openEditor }) {
  let preview = null; // the hub's last preview
  let link = ""; // the link that preview is of
  let busy = null; // the words key while a call is out
  let problem = null; // a function of the language, for the line under the buttons

  function render() {
    $("shared-busy").textContent = busy ? t(lang(), busy) : "";
    $("shared-busy").hidden = !busy;
    for (const id of ["shared-show", "shared-scan", "shared-save"]) $(id).disabled = Boolean(busy);
    const shown = problem ? problem(lang()) : null;
    $("shared-message").textContent = shown ? [shown.message, ...shown.lines].join("\n") : "";
    $("shared-message").hidden = !shown;
    $("shared-preview").hidden = !preview;
    if (!preview) return;
    $("shared-name").textContent = preview.name;
    const lines = previewLines(preview, lang()).map((line) =>
      Object.assign(document.createElement("li"), { textContent: line }),
    );
    $("shared-lines").replaceChildren(...lines);
    const note = previewNote(preview, lang());
    $("shared-note").textContent = [note.message, ...note.lines].join("\n");
    $("shared-note").className = note.canSave ? "note" : "message";
    $("shared-save").hidden = !note.canSave;
    $("shared-save").textContent = t(lang(), busy === "shared.saving" ? "shared.saving" : "shared.save");
    $("shared-change").hidden = note.canSave || preview.unreadable.length > 0;
  }

  async function ask(path, options, words) {
    busy = words;
    problem = null;
    render();
    let answer;
    try {
      answer = await call(path, options);
    } catch {
      answer = null;
    }
    busy = null;
    if (!answer?.ok) {
      problem = (now) => answerProblem(answer, now);
      render();
      return null;
    }
    return answer.data;
  }

  async function showPreview(text) {
    if (!text.trim()) {
      problem = (now) => ({ message: t(now, "shared.empty"), lines: [] });
      preview = null;
      return render();
    }
    preview = null;
    const found = await ask(
      sharedPath(profileId, true),
      { method: "POST", body: { link: text } },
      "shared.reading",
    );
    if (found) {
      preview = found;
      link = text;
    }
    render();
  }

  async function scan(file) {
    let picture;
    try {
      picture = await pictureLevels(file);
    } catch {
      problem = (now) => ({ message: t(now, "shared.picture_unread"), lines: [] });
      preview = null;
      return render();
    }
    const read = await ask(
      readQrPath(picture.width, picture.height),
      { method: "POST", body: picture.pixels, timeoutMs: 20000 },
      "shared.reading_qr",
    );
    if (!read) return;
    $("shared-link").value = read.link;
    await showPreview(read.link);
  }

  async function save() {
    if (!preview || busy) return;
    const added = await ask(sharedPath(profileId), { method: "POST", body: { link } }, "shared.saving");
    if (added) home();
  }

  function open() {
    preview = null;
    link = "";
    busy = null;
    problem = null;
    $("shared-link").value = "";
    render();
    show("shared");
  }

  $("add-shared").onclick = open;
  $("shared-show").onclick = () => showPreview($("shared-link").value);
  $("shared-link").onkeydown = (event) => {
    if (event.key === "Enter") showPreview($("shared-link").value);
  };
  $("shared-scan").onclick = () => $("shared-photo").click();
  $("shared-photo").onchange = () => {
    const [file] = $("shared-photo").files ?? [];
    $("shared-photo").value = ""; // the same photo can be picked again
    if (file) scan(file);
  };
  $("shared-save").onclick = save;
  $("shared-change").onclick = () => openEditor(asNewRecipe(preview));
  $("shared-cancel").onclick = () => home();

  return { redraw: render, open, showPreview, save };
}
