// The Recipes tab (#257): this person's own recipes in the order they like, and Sync now.

import { useCallback, useEffect, useState } from "react";

import { columnTitle, columnValue } from "@i18n/recipe_column.js";
import { formatClock, formatDay, formatGrams, formatMl, hubText } from "@i18n/strings.js";

import { ask, type Result, useRead } from "@/api/ask";
import { api, FROM_IPHONE, type Schemas, waitUpTo } from "@/api/client";
import { PressButton } from "@/components/choice";
import { PlusIcon } from "@/components/icons";
import { LineLink, Note, Outcome, SmallHeading, Unread } from "@/components/list";
import { Page } from "@/components/page";
import { Button, buttonVariants } from "@/components/ui/button";
import { ChangePage } from "@/pages/recipes/change";
import { LinkPage } from "@/pages/recipes/link";
import { MadePage } from "@/pages/recipes/made";
import { NewPage } from "@/pages/recipes/new";
import { readMade } from "@/pages/recipes/reads";
import { RecipePage } from "@/pages/recipes/recipe";
import { type Language, useProblem, useWords } from "@/words";

const SORTS = ["most_used", "recent", "rating", "favourite"] as const;
type Sort = (typeof SORTS)[number];

/** A sync reads the whole xBloom account. */
const SYNC_MS = 60_000;
const DASH = "–";

export interface RecipesProps {
  phone: Schemas["ThisPhone"];
  onProfile: (changed: Partial<Schemas["Profile"]>) => void;
  /** The usual has changed, or what it brews has. */
  onUsual: (usual: Schemas["ThisPhone"]["usual"]) => void;
}

/**
 * The tab, or a page in it: `new`, `link`, `made/<id>` for a recipe made in Finjan, or a recipe
 * by its id in the xBloom account, `<id>` and `<id>/change`.
 */
export function RecipesPage({ at, ...props }: RecipesProps & { at: string }) {
  const [id = "", ...rest] = at.split("/");
  if (id === "") return <ListPage {...props} />;
  const { profile } = props.phone;
  if (id === "new") return <NewPage profileId={profile.id} />;
  if (id === "link") return <LinkPage profileId={profile.id} />;
  if (id === "made") return <MadePage at={rest} profile={profile} />;
  const recipeId = decodeURIComponent(id);
  if (rest[0] === "change") return <ChangePage id={recipeId} profileId={props.phone.profile.id} />;
  return <RecipePage id={recipeId} {...props} />;
}

// The order is kept on the phone for each person, where today's app keeps it too.
const sortKey = (profileId: string) => `finjan.recipeSort.${profileId}`;

function keptSort(profileId: string): Sort {
  try {
    const kept = globalThis.localStorage.getItem(sortKey(profileId));
    return SORTS.find((sort) => sort === kept) ?? "most_used";
  } catch {
    return "most_used";
  }
}

function keepSort(profileId: string, sort: Sort) {
  try {
    globalThis.localStorage.setItem(sortKey(profileId), sort);
  } catch {
    // A phone that can't keep it opens on the first order next time.
  }
}

function ListPage({ phone: { profile, usual }, onUsual }: RecipesProps) {
  const { lang, t } = useWords();
  const problem = useProblem();
  const [sort, setSort] = useState(() => keptSort(profile.id));
  const read = useCallback(
    () =>
      ask(
        api.GET("/api/v1/profiles/{profile_id}/recipes", {
          params: { path: { profile_id: profile.id }, query: { sort } },
        }),
      ),
    [profile.id, sort],
  );
  const { found, again } = useRead(read);
  const made = useRead(useCallback(() => readMade(profile.id), [profile.id]));
  const [syncing, setSyncing] = useState(false);
  const [synced, setSynced] = useState<Result<Schemas["SyncOutcome"]>>();

  async function sync() {
    setSyncing(true);
    setSynced(undefined);
    setSynced(
      await ask(
        api.POST("/api/v1/profiles/{profile_id}/recipes/sync", {
          params: { path: { profile_id: profile.id }, header: FROM_IPHONE },
          fetch: waitUpTo(SYNC_MS),
        }),
      ),
    );
    setSyncing(false);
    again();
    made.again();
  }

  const list = found && "data" in found ? found.data : undefined;
  // A sync may have given the usual a new name or more water, which the Brew tab shows.
  const newest = list?.recipes.find(({ id }) => id === usual?.id);
  useEffect(() => {
    if (newest) onUsual(newest);
  }, [newest, onUsual]);
  return (
    <Page title={t("tab.recipes")} note={list ? listLine(list, lang, t) : ""}
      end={
        <a
          href="#recipes/new"
          aria-label={t("editor.new_title")}
          className={buttonVariants({ variant: "outline", size: "icon" })}
        >
          <PlusIcon className="size-6" />
        </a>
      }
    >
      <div role="group" aria-label={t("sort.label")} className="flex flex-wrap gap-2">
        {SORTS.map((one) => (
          <PressButton
            key={one}
            on={one === sort}
            className="rounded-full"
            onClick={() => {
              setSort(one);
              keepSort(profile.id, one);
            }}
          >
            {t(`sort.${one}`)}
          </PressButton>
        ))}
      </div>
      {found && "error" in found && <Unread error={found.error} onRetry={again} />}
      {list?.sort_note && <Note>{hubText(lang, `sort.note.${list.sort}`, list.sort_note)}</Note>}
      {list && (list.recipes.length > 0 ? <Table list={list} /> : <p>{t("app.no_recipes")}</p>)}
      {list && <Made list={made.found} listed={list.recipes} />}
      <div className="grid grid-cols-2 gap-2.5">
        <Button variant="outline" disabled={syncing} onClick={() => void sync()}>
          {t(syncing ? "pi.syncing" : "recipes.sync")}
        </Button>
        <a href="#recipes/link" className={buttonVariants({ variant: "outline" })}>
          {t("recipes.link")}
        </a>
      </div>
      {synced && "data" in synced && (
        <Outcome good>
          {synced.data.added > 0
            ? t("pi.synced_new", { count: synced.data.added })
            : t("pi.synced_same")}
        </Outcome>
      )}
      {synced && "error" in synced && <Outcome good={false}>{problem(synced.error)}</Outcome>}
    </Page>
  );
}

/** The recipes made in Finjan that aren't in the xBloom account yet, so not in the list. */
function Made({
  list,
  listed,
}: {
  list: Result<Schemas["MadeRecipeList"]> | undefined;
  listed: Schemas["ListedRecipe"][];
}) {
  const { t } = useWords();
  if (!list) return null;
  if ("error" in list) return <Note>{t("app.made_unread")}</Note>;
  const ids = new Set(listed.map(({ id }) => id));
  const waiting = list.data.recipes.filter(({ xbloom: { account_recipe_id: id } }) => !id || !ids.has(id));
  if (waiting.length === 0) return null;
  return (
    <section className="flex flex-col gap-2">
      <SmallHeading>{t("app.made_title")}</SmallHeading>
      {waiting.map(({ id, name, xbloom }) => (
        <LineLink key={id} to={`recipes/made/${id}`} name={name} line={t(`app.made_xbloom_${xbloom.state}`)} />
      ))}
    </section>
  );
}

/** How many recipes there are, and when they were last synced. */
function listLine(
  { recipes, last_sync: last }: Schemas["RecipeList"],
  lang: Language,
  t: ReturnType<typeof useWords>["t"],
): string {
  const count = t("recipes.count", { count: recipes.length });
  return `${count} · ${syncLine(last, lang, t)}`;
}

function syncLine(
  last: Schemas["SyncRunSummary"] | null,
  lang: Language,
  t: ReturnType<typeof useWords>["t"],
): string {
  if (last === null) return t("recipes.never_synced");
  if (!last.ok) return t("recipes.sync_failed");
  const day = formatDay(last.finished_at, lang);
  return day === formatDay(Date.now(), lang)
    ? t("recipes.synced_at", { time: formatClock(last.finished_at) })
    : t("recipes.synced_on", { day });
}

const CELL = "border-b px-1 py-1.5 text-end tabular-nums last:pe-0";

function Table({ list }: { list: Schemas["RecipeList"] }) {
  const { lang, t } = useWords();
  // What can't brew comes last, each part in the hub's order.
  const recipes = [
    ...list.recipes.filter((recipe) => recipe.brewable),
    ...list.recipes.filter((recipe) => !recipe.brewable),
  ];
  const heads = [t("recipes.coffee"), t("recipe.water"), columnTitle(list.sort, lang)];
  return (
    <table className="w-full table-fixed border-collapse">
      <colgroup>
        <col className="w-[36%]" />
        <col className="w-[17%]" />
        <col className="w-[21%]" />
        <col className="w-[26%]" />
      </colgroup>
      <thead className="text-sm text-muted-foreground">
        <tr>
          <th scope="col" className="border-b py-1.5 text-start font-normal">
            {t("recipes.recipe")}
          </th>
          {heads.map((head) => (
            <th key={head} scope="col" className={`${CELL} font-normal break-words`}>
              {head}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {recipes.map((recipe) => (
          <tr key={recipe.id} className="relative active:opacity-70">
            <th scope="row" className="border-b p-0 text-start font-medium">
              {/* The link covers the whole line. */}
              <a
                href={`#recipes/${encodeURIComponent(recipe.id)}`}
                className="flex min-h-12.5 flex-col justify-center py-1.5 outline-none after:absolute after:inset-0 focus-visible:after:outline-3 focus-visible:after:outline-ring"
              >
                <bdi className="break-words">{recipe.name}</bdi>
                {(!recipe.brewable || recipe.favourite) && (
                  <span className="text-sm font-normal text-muted-foreground">
                    {t(recipe.brewable ? "recipe.favourite" : "recipe.cant_brew")}
                  </span>
                )}
              </a>
            </th>
            {[
              recipe.dose_g === null ? DASH : formatGrams(recipe.dose_g, lang),
              recipe.water_ml === null ? DASH : formatMl(recipe.water_ml, lang),
              columnValue(recipe, list.sort, list.today, lang),
            ].map((value, at) => (
              <td key={heads[at]} className={CELL}>
                <bdi>{value}</bdi>
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}
