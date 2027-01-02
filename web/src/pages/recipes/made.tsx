// A recipe made in Finjan: its editor (#42), and every version of it (#43).

import { useCallback, useEffect, useState } from "react";

import { formFromRecipe, restoreProblem, versionView } from "@i18n/recipe_editor.js";

import { ask, type Result, useRead } from "@/api/ask";
import { api, FROM_IPHONE, type Schemas } from "@/api/client";
import { Card, Note, Outcome, Unread } from "@/components/list";
import { Page } from "@/components/page";
import { Button, buttonVariants } from "@/components/ui/button";
import { Editor, type Form, useSave } from "@/pages/recipes/editor";
import { FORGOTTEN, forgetKept, useKept } from "@/route";
import { useWords } from "@/words";

interface Props {
  profile: Schemas["Profile"];
  id: number;
}

/** `<id>` is its editor, `<id>/versions` its history. */
export function MadePage({ at: [id, page], profile }: { at: string[]; profile: Schemas["Profile"] }) {
  const props = { id: Number(id), profile };
  return page === "versions" ? <VersionsPage {...props} /> : <EditPage {...props} />;
}

function EditPage({ id, profile: { id: profile_id } }: Props) {
  const { t } = useWords();
  const read = useCallback(
    () =>
      ask(
        api.GET("/api/v1/profiles/{profile_id}/made-recipes/{recipe_id}", {
          params: { path: { profile_id, recipe_id: id } },
        }),
      ),
    [profile_id, id],
  );
  const { found, again } = useRead(read);
  const [typed, setTyped] = useKept<Form>();
  // A version restored after this opened: show that one.
  useEffect(() => {
    globalThis.addEventListener(FORGOTTEN, again);
    return () => globalThis.removeEventListener(FORGOTTEN, again);
  }, [again]);
  const { save, ...saver } = useSave(profile_id, id);
  const form = typed ?? (found && "data" in found ? (formFromRecipe(found.data) as Form) : undefined);
  return (
    <Page title={t("editor.change_title")} back="recipes">
      {!form && found && "error" in found && <Unread error={found.error} onRetry={again} />}
      {form && (
        <>
          {found && "data" in found && <Note>{t(`app.made_xbloom_${found.data.xbloom.state}`)}</Note>}
          <a href={`#recipes/made/${id}/versions`} className={buttonVariants({ variant: "outline" })}>
            {t("editor.history")}
          </a>
          <Editor {...saver} form={form} onChange={setTyped} onSave={() => void save(form)} />
        </>
      )}
    </Page>
  );
}

function VersionsPage({ id, profile: { id: profile_id, name } }: Props) {
  const { lang, t } = useWords();
  const read = useCallback(
    () =>
      ask(
        api.GET("/api/v1/profiles/{profile_id}/made-recipes/{recipe_id}/versions", {
          params: { path: { profile_id, recipe_id: id } },
        }),
      ),
    [profile_id, id],
  );
  const { found, again } = useRead(read);
  const [restoring, setRestoring] = useState<number>();
  const [restored, setRestored] = useState<{ from: number; answer: Result<Schemas["MadeRecipe"]> }>();

  async function restore(number: number) {
    setRestoring(number);
    setRestored(undefined);
    const answer = await ask(
      api.POST("/api/v1/profiles/{profile_id}/made-recipes/{recipe_id}/versions/{number}/restore", {
        params: { path: { profile_id, recipe_id: id, number }, header: FROM_IPHONE },
      }),
    );
    setRestoring(undefined);
    setRestored({ from: number, answer });
    if ("data" in answer) {
      forgetKept(`recipes/made/${id}`); // the editor shows the restored one from here on
      again();
    }
  }

  const answer = restored?.answer;
  return (
    <Page title={t("editor.history")} back={`recipes/made/${id}`} note={t("history.note")}>
      {found && "error" in found && <Unread error={found.error} onRetry={again} />}
      {answer && "data" in answer && (
        <Outcome good>{t("history.restored", { from: restored.from, to: answer.data.version })}</Outcome>
      )}
      {answer && "error" in answer && (
        <Outcome good={false}>{restoreProblem({ data: answer.error && { error: answer.error } }, lang)}</Outcome>
      )}
      {found && "data" in found && (
        <ul aria-label={t("history.list")} className="flex flex-col gap-3.5">
          {found.data.versions.map((version, at) => {
            const view = versionView(version, { newest: at === 0, lang, names: { [profile_id]: name } });
            return (
              <li key={version.number}>
                <Card>
                  <h2 className="flex items-center justify-between gap-3 font-semibold">
                    {view.title}
                    {view.current && <span className="text-[15px] font-medium text-good">{t("history.now")}</span>}
                  </h2>
                  <p>
                    <bdi>{view.name}</bdi>
                  </p>
                  <Note>{view.summary}</Note>
                  <Note>{view.saved}</Note>
                  {view.restoredFrom && <Note>{view.restoredFrom}</Note>}
                  {view.canRestore && (
                    <Button
                      variant="outline"
                      disabled={restoring !== undefined}
                      onClick={() => void restore(version.number)}
                    >
                      {t(restoring === version.number ? "history.restoring" : "history.restore")}
                    </Button>
                  )}
                </Card>
              </li>
            );
          })}
        </ul>
      )}
    </Page>
  );
}
