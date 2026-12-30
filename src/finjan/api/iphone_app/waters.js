// The waters on the iPhone (#54): a short shared list, and the one every brew is noted with.
//
// As with the beans, there is one water in use, so brewing takes no extra tap
// (decision 0047). The same field adds a water and renames one.

import { t } from "../i18n/strings.js";

function button(text, onTap) {
  const made = document.createElement("button");
  Object.assign(made, { type: "button", className: "button secondary", textContent: text });
  made.addEventListener("click", onTap);
  return made;
}

/** Show the water panel. ``call``, ``$``, ``profileId`` and ``lang`` are as in beans.js. */
export function showWaters({ call, $, profileId, lang }) {
  let list = null; // the hub's last answer
  let renaming = null; // the water whose name is in the field
  let problem = null; // the key of the line under the field or the list

  function render() {
    const words = (key, values) => t(lang(), key, values);
    const bad = problem === "water.bad_name";
    $("water-message").textContent = problem && !bad ? words(problem) : "";
    $("water-message").hidden = !problem || bad;
    $("error-water_name").textContent = bad ? words(problem) : "";
    $("error-water_name").hidden = !bad;
    $("water-save").textContent = words(renaming ? "water.save_name" : "water.add");
    $("water-cancel").hidden = renaming === null;
    if (!list) return;
    const used = list.waters.find((water) => water.id === list.in_use_water_id);
    $("water-line").textContent = used ? words("water.in_use", { name: used.name }) : words("water.none");
    $("water-stop").hidden = !used;
    $("waters").replaceChildren(
      ...list.waters.map((water) => {
        const item = document.createElement("li");
        item.className = "bag";
        const name = document.createElement("span");
        Object.assign(name, { className: "name", dir: "auto", textContent: water.name });
        item.append(name);
        if (water !== used) item.append(button(words("water.use"), () => use(water.id)));
        item.append(
          button(words("water.rename"), () => edit(water)),
          button(words("water.remove"), () => change(removePath(water), { method: "DELETE" })),
        );
        return item;
      }),
    );
  }

  const removePath = (water) => `/waters/${water.id}?profile_id=${encodeURIComponent(profileId)}`;

  /** Send one change, or read the list, and show the hub's answer. True when it was taken. */
  async function change(path, options) {
    let answer = null;
    try {
      answer = await call(path, options);
    } catch {
      answer = null;
    }
    const taken = Boolean(answer?.ok && answer.data);
    if (taken) {
      list = answer.data;
      problem = null;
      // The water being renamed may be gone.
      if (renaming && !list.waters.some((water) => water.id === renaming.id)) edit(null);
    } else if (answer?.data?.error?.code === "water_invalid") problem = "water.bad_name";
    else problem = options ? "beans.not_saved" : "water.unread";
    render();
    return taken;
  }

  function edit(water) {
    renaming = water;
    problem = null;
    $("field-water_name").value = water ? water.name : "";
    render();
    if (water) $("field-water_name").focus?.();
  }

  const use = (id) =>
    change("/waters/in-use", { method: "PUT", body: { water_id: id, profile_id: profileId } });

  async function save() {
    $("water-save").disabled = true;
    const body = { name: $("field-water_name").value, profile_id: profileId };
    const saved = renaming
      ? await change(`/waters/${renaming.id}`, { method: "PUT", body })
      : await change("/waters", { method: "POST", body });
    $("water-save").disabled = false;
    if (saved) edit(null);
  }

  $("water-stop").onclick = () => use(null);
  $("water-save").onclick = save;
  $("water-cancel").onclick = () => edit(null);

  return { loaded: change("/waters"), redraw: render };
}
