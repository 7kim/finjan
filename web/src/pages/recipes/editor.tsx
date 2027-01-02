// The recipe editor (#42), pour by pour: a new recipe, one shared by link, or a change to one
// made in Finjan.
//
// The phone only reads what was typed. The hub checks the machine's limits on every save and
// names each field that failed (decision 0033), which shows beside that field.

import { type ReactNode, useEffect, useRef, useState } from "react";

import {
  draftFromForm,
  DRIPPERS,
  localProblems,
  newPour,
  PATTERNS,
  saveProblem,
  TEMPERATURE_KINDS,
} from "@i18n/recipe_editor.js";

import { ask } from "@/api/ask";
import { api, FROM_IPHONE, type HubError, type Schemas } from "@/api/client";
import { Switch } from "@/components/choice";
import { Card } from "@/components/list";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { doneAt, here } from "@/route";
import { useWords, type Word } from "@/words";

type Temperature = { temperature_kind: string; temperature: string };
type Pour = Temperature & {
  water_ml: string;
  pattern: string;
  flow_ml_s: string;
  pause_s: string;
  agitate_before: boolean;
  agitate_after: boolean;
};

/** The editor's fields, each as it was typed. */
export interface Form {
  name: string;
  dripper: string;
  dose_g: string;
  ratio: string;
  ice_g: string;
  grind: string;
  grinder_speed_rpm: string;
  pours: Pour[];
  bypass_on: boolean;
  bypass: Temperature & { water_ml: string };
}

/** What is wrong: in each field, and with the whole. */
export interface Problems {
  fields: Map<string, string>;
  message?: string;
}
export const NO_PROBLEMS: Problems = { fields: new Map() };

/** Saves a form, and goes back to where the editor was opened from once it is. */
export function useSave(profile_id: string, recipe_id: number | null, start = NO_PROBLEMS) {
  const { lang, t } = useWords();
  const [problems, setProblems] = useState(start);
  const [saving, setSaving] = useState(false);

  async function save(form: Form) {
    const { draft, problems: missing } = draftFromForm(form);
    if (missing.length > 0) {
      const fields = localProblems(missing, lang) as Map<string, string>;
      return setProblems({ fields, message: t("editor.fix_fields") });
    }
    const place = here();
    setSaving(true);
    setProblems(NO_PROBLEMS);
    const body = draft as Schemas["RecipeDraft"];
    const header = FROM_IPHONE;
    const answer = await ask(
      recipe_id === null
        ? api.POST("/api/v1/profiles/{profile_id}/made-recipes", {
            params: { path: { profile_id }, header },
            body,
          })
        : api.PUT("/api/v1/profiles/{profile_id}/made-recipes/{recipe_id}", {
            params: { path: { profile_id, recipe_id }, header },
            body,
          }),
    );
    setSaving(false);
    if ("data" in answer) return doneAt(place, "recipes");
    return setProblems(hubProblems(answer.error, lang));
  }
  return { problems, saving, save, onClear: () => setProblems(NO_PROBLEMS) };
}

/** What the hub said about a recipe, by field. */
export function hubProblems(error: Partial<HubError> | null, lang: string): Problems {
  return saveProblem({ data: { error } }, lang) as Problems;
}

const KIND_WORDS: Record<string, Word> = {
  degrees: "editor.temp_degrees",
  "room temperature": "editor.temp_room",
  "boiling point": "editor.temp_boiling",
};
const NUMBERS: [keyof Form & ("dose_g" | "ratio" | "ice_g" | "grind" | "grinder_speed_rpm"), Word][] = [
  ["dose_g", "editor.dose"],
  ["ratio", "editor.ratio"],
  ["ice_g", "editor.ice"],
  ["grind", "editor.grind"],
  ["grinder_speed_rpm", "editor.grinder_speed"],
];
const POUR_NUMBERS: ["water_ml" | "flow_ml_s" | "pause_s", Word][] = [
  ["water_ml", "editor.water"],
  ["flow_ml_s", "editor.flow"],
  ["pause_s", "editor.pause"],
];

export interface EditorProps {
  form: Form;
  onChange: (form: Form) => void;
  problems: Problems;
  saving: boolean;
  onSave: () => void;
  /** A pour or the bypass is gone: what was wrong is named by the place it had. */
  onClear: () => void;
}

export function Editor({ form, onChange, problems, saving, onSave, onClear }: EditorProps) {
  const { t } = useWords();
  const shown = useRef<HTMLDivElement>(null);
  const { fields } = problems;
  // Lead to the first field with something wrong: it may be off the screen.
  useEffect(() => {
    if (fields.size > 0) shown.current?.querySelector<HTMLElement>("[aria-invalid=true]")?.focus();
  }, [fields]);

  const set = (next: Partial<Form>) => onChange({ ...form, ...next });
  const setPour = (at: number, next: Partial<Pour>) =>
    set({ pours: form.pours.map((pour, one) => (one === at ? { ...pour, ...next } : pour)) });
  return (
    <div ref={shown} className="flex flex-col gap-3.5">
      <fieldset disabled={saving} className="contents">
        <Card>
          <Field field="name" label="editor.name" problems={problems}>
            {(props) => (
              <Input
                {...props}
                dir="auto"
                value={form.name}
                placeholder={t("recipes.name_hint")}
                onChange={(event) => set({ name: event.target.value })}
              />
            )}
          </Field>
          <Pick
            field="dripper"
            label="editor.dripper"
            problems={problems}
            value={form.dripper}
            options={DRIPPERS.map((one) => [one, `dripper.${one}` as Word])}
            onPick={(dripper) => set({ dripper })}
          />
          <div className="grid grid-cols-2 items-end gap-2.5">
            {NUMBERS.map(([field, label]) => (
              <NumberField
                key={field}
                field={field}
                label={label}
                problems={problems}
                value={form[field]}
                onType={(typed) => set({ [field]: typed })}
              />
            ))}
          </div>
        </Card>
        {form.pours.map((pour, at) => (
          // oxlint-disable-next-line react/no-array-index-key -- a pour is its place in the list
          <Card key={at}>
            <h2 className="font-semibold">{t("editor.pour", { number: at + 1 })}</h2>
            <div className="grid grid-cols-2 items-end gap-2.5">
              {POUR_NUMBERS.map(([field, label]) => (
                <NumberField
                  key={field}
                  field={`pours.${at}.${field}`}
                  label={label}
                  problems={problems}
                  value={pour[field]}
                  onType={(typed) => setPour(at, { [field]: typed })}
                />
              ))}
              <Pick
                field={`pours.${at}.pattern`}
                label="editor.pattern"
                problems={problems}
                value={pour.pattern}
                options={PATTERNS.map((one) => [one, `pattern.${one}` as Word])}
                onPick={(pattern) => setPour(at, { pattern })}
              />
            </div>
            <TemperatureFields
              at={`pours.${at}.`}
              label="editor.temperature"
              problems={problems}
              value={pour}
              onChange={(next) => setPour(at, next)}
            />
            {(["agitate_before", "agitate_after"] as const).map((field) => (
              <Switch key={field} on={pour[field]} onChange={() => setPour(at, { [field]: !pour[field] })}>
                {t(`editor.${field}`)}
              </Switch>
            ))}
            <Wrong id={`pours.${at}.agitate`} problems={problems} />
            <Button
              variant="outline"
              onClick={() => {
                onClear();
                set({ pours: form.pours.filter((_, one) => one !== at) });
              }}
            >
              {t("editor.remove_pour")}
            </Button>
          </Card>
        ))}
        <Wrong id="pours" problems={problems} />
        <Button variant="outline" onClick={() => set({ pours: [...form.pours, newPour()] })}>
          {t("editor.add_pour")}
        </Button>
        <Switch
          on={form.bypass_on}
          onChange={() => {
            onClear();
            set({ bypass_on: !form.bypass_on });
          }}
        >
          {t("editor.bypass")}
        </Switch>
        {form.bypass_on && (
          <Card>
            <NumberField
              field="bypass.water_ml"
              label="editor.bypass_water"
              problems={problems}
              value={form.bypass.water_ml}
              onType={(water_ml) => set({ bypass: { ...form.bypass, water_ml } })}
            />
            <TemperatureFields
              at="bypass."
              label="editor.bypass_temperature"
              problems={problems}
              value={form.bypass}
              onChange={(next) => set({ bypass: { ...form.bypass, ...next } })}
            />
          </Card>
        )}
      </fieldset>
      <Whole form={form} problems={problems} />
      <Button size="lg" disabled={saving} onClick={onSave}>
        {t(saving ? "editor.saving" : "recipes.save_new")}
      </Button>
    </div>
  );
}

/** What is wrong with the whole, and with anything the page has no field for. */
function Whole({ form, problems: { fields, message } }: { form: Form; problems: Problems }) {
  const places = ["name", "dripper", "pours", ...NUMBERS.map(([field]) => field)];
  if (form.bypass_on) places.push("bypass.water_ml", "bypass.temperature");
  for (const at of form.pours.keys()) {
    for (const one of [...POUR_NUMBERS.map(([field]) => field), "temperature", "pattern", "agitate"]) {
      places.push(`pours.${at}.${one}`);
    }
  }
  const lines = [...fields].filter(([field]) => !places.includes(field)).map(([, words]) => words);
  if (message) lines.unshift(message);
  if (lines.length === 0) return null;
  return (
    <div role="alert" className="whitespace-pre-line text-destructive">
      {lines.join("\n")}
    </div>
  );
}

const fieldId = (field: string) => `field-${field.replaceAll(".", "-")}`;
const wrongId = (field: string) => `wrong-${field.replaceAll(".", "-")}`;

function Wrong({ id, problems }: { id: string; problems: Problems }) {
  const words = problems.fields.get(id);
  if (words === undefined) return null;
  return (
    <p id={wrongId(id)} className="text-[15px] whitespace-pre-line text-destructive">
      <bdi>{words}</bdi>
    </p>
  );
}

interface FieldProps {
  field: string;
  label: Word;
  problems: Problems;
}

interface Control {
  id: string;
  "aria-invalid": boolean;
  "aria-describedby": string | undefined;
}

/** A label over its control, with what is wrong under it. */
function Field({
  field,
  label,
  problems,
  children,
}: FieldProps & { children: (props: Control) => ReactNode }) {
  const { t } = useWords();
  const wrong = problems.fields.has(field);
  return (
    <div className="flex min-w-0 flex-col gap-1.5">
      <label htmlFor={fieldId(field)} className="text-[15px] text-muted-foreground">
        {t(label)}
      </label>
      {children({
        id: fieldId(field),
        "aria-invalid": wrong,
        "aria-describedby": wrong ? wrongId(field) : undefined,
      })}
      <Wrong id={field} problems={problems} />
    </div>
  );
}

function NumberField({
  value,
  onType,
  ...field
}: FieldProps & { value: string; onType: (typed: string) => void }) {
  return (
    <Field {...field}>
      {(props) => (
        <Input
          {...props}
          inputMode="decimal"
          autoComplete="off"
          value={value}
          onChange={(event) => onType(event.target.value)}
        />
      )}
    </Field>
  );
}

interface PickProps extends FieldProps {
  value: string;
  options: [value: string, word: Word][];
  onPick: (value: string) => void;
}

function Pick({ value, options, onPick, ...field }: PickProps) {
  const { t } = useWords();
  return (
    <Field {...field}>
      {(props) => (
        <Select {...props} value={value} onChange={(event) => onPick(event.target.value)}>
          {options.map(([one, word]) => (
            <option key={one} value={one}>
              {t(word)}
            </option>
          ))}
        </Select>
      )}
    </Field>
  );
}

interface TemperatureProps {
  /** Before the field's name: `pours.0.`, or `bypass.`. */
  at: string;
  label: Word;
  problems: Problems;
  value: Temperature;
  onChange: (next: Partial<Temperature>) => void;
}

/** In degrees, or one of the machine's two settings. */
function TemperatureFields({ at, label, problems, value, onChange }: TemperatureProps) {
  const { t } = useWords();
  const field = `${at}temperature`;
  const inDegrees = value.temperature_kind === "degrees";
  return (
    <Field field={field} label={label} problems={problems}>
      {(props) => (
        <div className="grid grid-cols-2 gap-2.5">
          <Select
            {...props}
            className={inDegrees ? "" : "col-span-2"}
            value={value.temperature_kind}
            onChange={(event) => onChange({ temperature_kind: event.target.value })}
          >
            {TEMPERATURE_KINDS.map((kind) => (
              <option key={kind} value={kind}>
                {t(KIND_WORDS[kind]!)}
              </option>
            ))}
          </Select>
          {inDegrees && (
            <Input
              {...props}
              id={`${props.id}-degrees`}
              aria-label={`${t(label)}, ${t("editor.temp_degrees")}`}
              inputMode="decimal"
              autoComplete="off"
              value={value.temperature}
              onChange={(event) => onChange({ temperature: event.target.value })}
            />
          )}
        </div>
      )}
    </Field>
  );
}
