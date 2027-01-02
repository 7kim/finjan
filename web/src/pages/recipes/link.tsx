// A recipe someone shared (#45), from its xBloom link or a photo of its QR code. It shows first,
// and is saved only on a tap. One outside the machine's limits opens in the editor.

import { type ChangeEvent, type SubmitEvent, useRef, useState } from "react";

import { formFromRecipe } from "@i18n/recipe_editor.js";
import {
  answerProblem,
  asNewRecipe,
  greyLevels,
  MAX_SIDE,
  previewLines,
  previewNote,
  scaledSize,
} from "@i18n/shared_recipe.js";

import { ask, type Result } from "@/api/ask";
import { api, FROM_IPHONE, type HubError, type Schemas, waitUpTo } from "@/api/client";
import { Gem } from "@/components/icons";
import { Card, Note, Outcome } from "@/components/list";
import { Page } from "@/components/page";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Editor, type Form, hubProblems, type Problems, useSave } from "@/pages/recipes/editor";
import { doneAt, here, useKept } from "@/route";
import { useWords, type Word } from "@/words";

type Preview = Schemas["SharedRecipePreview"];

/** xBloom answers through the hub, and a photo takes a while to send. */
const SHARE_MS = 20_000;

interface Kept {
  link: string;
  preview?: Preview;
  /** Set once it is opened in the editor. */
  form?: Form;
}

export function LinkPage({ profileId }: { profileId: string }) {
  const { lang, t } = useWords();
  const [{ link, preview, form } = { link: "" }, keep] = useKept<Kept>();
  const [busy, setBusy] = useState<Word>();
  const [wrong, setWrong] = useState<{ message: string; lines: string[] }>();
  const photo = useRef<HTMLInputElement>(null);

  if (form && preview) {
    const start = hubProblems({ code: "recipe_outside_limits", fields: preview.problems }, lang);
    return (
      <Page title={t("editor.new_title")} back="recipes">
        <SharedEditor
          profileId={profileId}
          form={form}
          start={start}
          onChange={(next) => keep({ link, preview, form: next })}
        />
      </Page>
    );
  }

  /** One call to the hub, with what it is doing on the screen until it answers. */
  async function during<T>(words: Word, call: Promise<Result<T>>): Promise<T | undefined> {
    setBusy(words);
    setWrong(undefined);
    const answer = await call;
    setBusy(undefined);
    if ("data" in answer) return answer.data;
    setWrong(problemIn(answer.error, lang));
    return undefined;
  }

  async function read(text: string) {
    keep({ link: text });
    const found = await during(
      "shared.reading",
      ask(
        api.POST("/api/v1/profiles/{profile_id}/shared-recipes/preview", {
          params: { path: { profile_id: profileId } },
          body: { link: text },
          fetch: waitUpTo(SHARE_MS),
        }),
      ),
    );
    if (found) keep({ link: text, preview: found });
  }

  async function scan(event: ChangeEvent<HTMLInputElement>) {
    const [file] = event.target.files ?? [];
    event.target.value = ""; // the same photo can be picked again
    if (!file) return;
    let picture: Picture;
    try {
      picture = await greyPicture(file);
    } catch {
      return setWrong({ message: t("shared.picture_unread"), lines: [] });
    }
    const found = await during("shared.reading_qr", readQr(picture));
    if (found) await read(found.link);
  }

  async function save() {
    const place = here();
    const made = await during(
      "shared.saving",
      ask(
        api.POST("/api/v1/profiles/{profile_id}/shared-recipes", {
          params: { path: { profile_id: profileId }, header: FROM_IPHONE },
          body: { link },
          fetch: waitUpTo(SHARE_MS),
        }),
      ),
    );
    if (made) doneAt(place, "recipes");
  }

  function submit(event: SubmitEvent) {
    event.preventDefault();
    void read(link);
  }

  const note = preview && previewNote(preview, lang);
  return (
    <Page title={t("recipes.link")} note={t("recipes.link_note")} back="recipes">
      <form onSubmit={submit} className="flex flex-col gap-3.5">
        <div className="flex flex-col gap-1.5">
          <label htmlFor="link" className="text-[15px] text-muted-foreground">
            {t("recipes.link_label")}
          </label>
          <Input
            id="link"
            dir="ltr"
            inputMode="url"
            autoCapitalize="none"
            autoComplete="off"
            // Held while the hub reads one, as its answer is for that one.
            disabled={busy !== undefined}
            value={link}
            placeholder={t("recipes.paste")}
            onChange={(event) => keep({ link: event.target.value })}
          />
        </div>
        <Button type="submit" disabled={busy !== undefined || !link.trim()}>
          {t("recipes.read_link")}
        </Button>
      </form>
      <Button variant="outline" disabled={busy !== undefined} onClick={() => photo.current?.click()}>
        {t("shared.scan")}
      </Button>
      <input
        ref={photo}
        type="file"
        accept="image/*"
        capture="environment"
        hidden
        aria-label={t("shared.scan")}
        onChange={(event) => void scan(event)}
      />
      {!preview && <Note>{t("shared.scan_note")}</Note>}
      {busy && <p role="status">{t(busy)}</p>}
      {wrong && (
        <Outcome good={false}>
          {wrong.message} <bdi>{wrong.lines.join(" ")}</bdi>
        </Outcome>
      )}
      {preview && note && (
        <Card>
          <p role="status" className="flex items-center gap-2 text-[15px]">
            <Gem className="size-2.5 shrink-0 text-good" />
            {t("recipes.found")}
          </p>
          <h2 className="text-xl font-semibold">
            <bdi>{preview.name}</bdi>
          </h2>
          <ul>
            {previewLines(preview, lang).map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
          {note.canSave ? (
            <Button disabled={busy !== undefined} onClick={() => void save()}>
              {t("recipes.save_new")}
            </Button>
          ) : (
            <p className="whitespace-pre-line text-warning">{[note.message, ...note.lines].join("\n")}</p>
          )}
          {!note.canSave && preview.unreadable.length === 0 && (
            <Button
              variant="outline"
              disabled={busy !== undefined}
              onClick={() => keep({ link, preview, form: formFromRecipe(asNewRecipe(preview)) })}
            >
              {t("shared.change_first")}
            </Button>
          )}
        </Card>
      )}
    </Page>
  );
}

interface SharedEditorProps {
  profileId: string;
  form: Form;
  /** What is outside the limits already. */
  start: Problems;
  onChange: (form: Form) => void;
}

function SharedEditor({ profileId, form, start, onChange }: SharedEditorProps) {
  const { save, ...saver } = useSave(profileId, null, start);
  return <Editor {...saver} form={form} onChange={onChange} onSave={() => void save(form)} />;
}

const problemIn = (error: HubError | null, lang: string) =>
  answerProblem({ data: error && { error } }, lang) as { message: string; lines: string[] };

interface Picture {
  pixels: Uint8Array<ArrayBuffer>;
  width: number;
  height: number;
}

/** A photo as one grey level for each pixel, which is all the hub needs to read a code. */
async function greyPicture(file: File): Promise<Picture> {
  const bitmap = await createImageBitmap(file);
  const { width, height } = scaledSize(bitmap.width, bitmap.height, MAX_SIDE);
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const context = canvas.getContext("2d", { willReadFrequently: true })!;
  context.drawImage(bitmap, 0, 0, width, height);
  bitmap.close();
  return { pixels: greyLevels(context.getImageData(0, 0, width, height).data), width, height };
}

const readQr = ({ pixels, width, height }: Picture) =>
  ask(
    api.POST("/api/v1/shared-recipes/read-qr", {
      params: { query: { width, height } },
      headers: { "Content-Type": "application/octet-stream" },
      body: "", // the types have it as text: the serializer sends the picture
      bodySerializer: () => pixels,
      fetch: waitUpTo(SHARE_MS),
    }),
  );
