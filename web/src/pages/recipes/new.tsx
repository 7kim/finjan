// A new recipe: a name and four numbers, with every other setting behind them.

import { newForm } from "@i18n/recipe_editor.js";
import { formatGrams, formatMl, formatNumber, t as text } from "@i18n/strings.js";

import { Card, Note, Outcome } from "@/components/list";
import { Page } from "@/components/page";
import { Stepper } from "@/components/stepper";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Editor, type EditorProps, type Form, useSave } from "@/pages/recipes/editor";
import { useKept } from "@/route";
import { useWords, type Word } from "@/words";

interface Draft {
  form: Form;
  /** Every setting is shown, not only the first few. */
  all: boolean;
}

export function NewPage({ profileId }: { profileId: string }) {
  const { t } = useWords();
  const [draft = { form: newForm(), all: false }, setDraft] = useKept<Draft>();
  const { save, ...saver } = useSave(profileId, null);
  const { form, all } = draft;
  const change = (next: Form) => setDraft({ form: next, all });
  return (
    <Page title={t("editor.new_title")} note={all ? "" : t("recipes.new_note")} back="recipes">
      {all ? (
        <Editor {...saver} form={form} onChange={change} onSave={() => void save(form)} />
      ) : (
        <Simple
          {...saver}
          form={form}
          onChange={change}
          onSave={() => void save(form)}
          onAll={() => setDraft({ form, all: true })}
        />
      )}
    </Page>
  );
}

/** The water in three pours: a sixth to bloom, and two that are alike. */
function inPours(form: Form): Form {
  const total = Math.round(Number(form.dose_g) * Number(form.ratio));
  const bloom = Math.round(total / 6);
  const second = Math.round((total - bloom) / 2);
  const waters = [bloom, second, total - bloom - second];
  return {
    ...form,
    pours: form.pours.map((pour, at) => ({ ...pour, water_ml: String(waters[at]) })),
  };
}

type Key = "dose_g" | "ratio" | "heat" | "grind";
const ROWS: { key: Key; name: Word; by: number; less: Word; more: Word }[] = [
  { key: "dose_g", name: "recipes.coffee", by: 1, less: "adjust.less_dose", more: "adjust.more_dose" },
  { key: "ratio", name: "adjust.ratio", by: 0.5, less: "adjust.less_ratio", more: "adjust.more_ratio" },
  { key: "heat", name: "recipes.heat", by: 1, less: "recipes.cooler", more: "recipes.hotter" },
  { key: "grind", name: "recipes.mill", by: 1, less: "recipes.finer", more: "recipes.coarser" },
];

interface SimpleProps extends EditorProps {
  onAll: () => void;
}

function Simple({ form, onChange, problems, saving, onSave, onAll }: SimpleProps) {
  const { lang, t } = useWords();
  const heat = form.pours[0]!.temperature;
  const water = form.pours.reduce((all, pour) => all + Number(pour.water_ml), 0);
  const words: Record<Key, string> = {
    dose_g: formatGrams(Number(form.dose_g), lang),
    ratio: `1:${formatNumber(Number(form.ratio))}`,
    heat: text(lang, "unit.celsius", { value: formatNumber(Number(heat)) }),
    grind: form.grind,
  };
  function step(key: Key, by: number) {
    const value = Number(key === "heat" ? heat : form[key]) + by;
    if (value <= 0) return undefined;
    return () =>
      onChange(
        key === "heat"
          ? { ...form, pours: form.pours.map((pour) => ({ ...pour, temperature: String(value) })) }
          : inPours({ ...form, [key]: String(value) }),
      );
  }
  const { fields, message } = problems;
  const beside = new Set<string>(["name", "dose_g", "ratio", "grind"]);
  const others = new Set([...fields].filter(([field]) => !beside.has(field)).map(([, one]) => one));
  const noName = fields.get("name");
  return (
    <>
      <fieldset disabled={saving} className="contents">
        <div className="flex flex-col gap-1.5">
          <label htmlFor="new-name" className="text-[15px] text-muted-foreground">
            {t("editor.name")}
          </label>
          <Input
            id="new-name"
            dir="auto"
            autoComplete="off"
            value={form.name}
            placeholder={t("recipes.name_hint")}
            aria-invalid={noName !== undefined}
            onChange={(event) => onChange({ ...form, name: event.target.value })}
          />
          {noName && <Outcome good={false}>{noName}</Outcome>}
        </div>
        <Card className="gap-0 divide-y py-1">
          {ROWS.map(({ key, name, by, less, more }) => (
            <Stepper
              key={key}
              name={t(name)}
              value={words[key]}
              less={[less, step(key, -by)]}
              more={[more, step(key, by)]}
              problem={fields.get(key)}
            />
          ))}
        </Card>
        <Note>{t("recipes.pours_line", { ml: formatMl(water, lang) })}</Note>
        <Button variant="outline" onClick={onAll}>
          {t("recipes.every_setting")}
        </Button>
      </fieldset>
      {message && (
        <Outcome good={false}>
          {message} <bdi>{[...others].join(" ")}</bdi>
        </Outcome>
      )}
      <Button size="lg" className="mt-auto" disabled={saving || !form.name.trim()} onClick={onSave}>
        {t(saving ? "editor.saving" : "recipes.save_new")}
      </Button>
    </>
  );
}
