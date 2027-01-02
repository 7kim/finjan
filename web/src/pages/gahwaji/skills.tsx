// What Gahwaji can do (#72): the buttons of an empty chat, and the same as chips once it runs.

import { type ComponentType, useEffect, useRef, useState } from "react";

import { sentenceParts } from "@i18n/chat_lines.js";

import type { Turn } from "@/chat/chat";
import {
  BarsIcon,
  CupIcon,
  DropIcon,
  PlusIcon,
  SettingsIcon,
  SunIcon,
} from "@/components/icons";
import { Card } from "@/components/list";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useWords, type Word } from "@/words";

export interface Skill {
  id: string;
  name: Word;
  /** The design's large buttons have a picture. */
  icon?: ComponentType<{ className?: string }>;
  /** Its own page, which needs no AI. */
  opens?: string;
  /** What it asks at once. */
  says?: Word;
  /** One with neither has a sentence to fill in, or for `taste` a fault to tap. */
}

const SKILLS: readonly Skill[] = [
  { id: "coffee", name: "skill.coffee", icon: CupIcon, says: "chat.usual" },
  { id: "picks", name: "skill.picks", icon: SunIcon, opens: "brew/picks" },
  { id: "taste", name: "skill.taste", icon: DropIcon },
  { id: "dial_in", name: "skill.dial_in", icon: SettingsIcon, opens: "gahwaji/dial-in" },
  { id: "beans", name: "skill.beans", icon: PlusIcon },
  { id: "report", name: "skill.report", icon: BarsIcon, opens: "gahwaji/report" },
  { id: "recipe", name: "skill.recipe" },
  { id: "care", name: "skill.care" },
  { id: "problem", name: "skill.problem" },
];

const FAULTS = ["chat.fault_sour", "chat.fault_bitter", "chat.fault_weak", "chat.fault_strong"] as const;
const FOLLOW_UPS = ["chat.make_iced", "chat.lighter", "chat.something_else"] as const;
const CHIP = "rounded-full px-3 text-[15px] shadow-none";

export function SkillButtons({ onPick }: { onPick: (skill: Skill) => void }) {
  const { t } = useWords();
  return (
    <div role="group" aria-label={t("skill.label")} className="flex flex-col gap-2.5">
      <div className="grid grid-cols-2 gap-2.5">
        {SKILLS.map(
          (skill) =>
            skill.icon && (
              <Button
                key={skill.id}
                variant="outline"
                className="min-h-20 flex-col items-start justify-between rounded-2xl border-border py-3 text-start"
                onClick={() => onPick(skill)}
              >
                <skill.icon className="size-6 text-primary" />
                {t(skill.name)}
              </Button>
            ),
        )}
      </div>
      <div className="flex flex-wrap gap-1.5">
        {SKILLS.filter(({ icon }) => !icon).map((skill) => (
          <Button key={skill.id} variant="outline" className={CHIP} onClick={() => onPick(skill)}>
            {t(skill.name)}
          </Button>
        ))}
      </div>
    </div>
  );
}

interface ChipsProps {
  after: Turn | undefined;
  /** True to show every skill. */
  menu: boolean;
  busy: boolean;
  onMenu: () => void;
  onPick: (skill: Skill) => void;
  onSay: (text: string) => void;
}

/** What to ask next: another cup while a brew card waits, and the skills. */
export function SkillChips({ after, menu, busy, onMenu, onPick, onSay }: ChipsProps) {
  const { t } = useWords();
  const offered = after?.card?.action === "brew" && after.fate === "waiting";
  const chips: [Word, () => void][] = menu
    ? SKILLS.map((skill) => [skill.name, () => onPick(skill)])
    : [
        ...(offered ? FOLLOW_UPS : []).map((word): [Word, () => void] => [word, () => onSay(t(word))]),
        ["skill.open", onMenu],
      ];
  return (
    <div role="group" aria-label={t("skill.label")} className="flex shrink-0 flex-wrap gap-1.5">
      {chips.map(([word, tap]) => (
        <Button key={word} variant="outline" className={CHIP} disabled={busy} onClick={tap}>
          {t(word)}
        </Button>
      ))}
    </div>
  );
}

interface FormProps {
  skill: Skill;
  busy: boolean;
  onSay: (text: string) => void;
  onClose: () => void;
}

export function SkillForm(props: FormProps) {
  return props.skill.id === "taste" ? <Faults {...props} /> : <Sentence {...props} />;
}

/** The coach needs only what was wrong (#92): it knows the last cup. */
function Faults({ busy, onSay, onClose }: FormProps) {
  const { t } = useWords();
  return (
    <Card className="min-h-0 overflow-y-auto">
      <h2 className="font-semibold">{t("chat.what_wrong")}</h2>
      <div className="flex flex-wrap gap-1.5">
        {FAULTS.map((fault) => (
          <Button
            key={fault}
            variant="outline"
            className={CHIP}
            disabled={busy}
            onClick={() => onSay(t("chat.fix", { fault: t(fault).toLowerCase() }))}
          >
            {t(fault)}
          </Button>
        ))}
      </div>
      <Button variant="outline" onClick={onClose}>
        {t("chat.back")}
      </Button>
    </Card>
  );
}

/** A sentence with blanks. Filled in, it is a question like any other. */
function Sentence({ skill, busy, onSay, onClose }: FormProps) {
  const { lang, t } = useWords();
  const parts: string[] = sentenceParts(skill.id, lang); // text, then a blank's name, then text
  const [filled, setFilled] = useState<Record<string, string>>({});
  const first = useRef<HTMLInputElement>(null);
  useEffect(() => first.current?.focus(), []);
  const blanks = parts.filter((_, at) => at % 2 === 1);
  const ready = blanks.every((blank) => filled[blank]?.trim());
  return (
    <form
      className="flex min-h-0 flex-col gap-2.5 overflow-y-auto rounded-[18px] border bg-card-fill p-4 shadow-card"
      onSubmit={(event) => {
        event.preventDefault();
        if (ready) onSay(parts.map((part, at) => (at % 2 === 1 ? filled[part]!.trim() : part)).join(""));
      }}
    >
      <h2 className="font-semibold">{t(skill.name)}</h2>
      <div className="flex flex-wrap items-center gap-x-1.5 gap-y-2">
        {parts.map((part, at) => {
          if (at % 2 === 0) return /\p{L}/u.test(part) && <span key={part}>{part.trim()}</span>;
          const hint = t(`skill.${skill.id}.${part}` as Word);
          return (
            <Input
              key={part}
              ref={at === 1 ? first : undefined}
              aria-label={hint}
              placeholder={hint}
              dir={filled[part] ? "auto" : undefined}
              maxLength={200}
              autoComplete="off"
              value={filled[part] ?? ""}
              onChange={(event) => setFilled({ ...filled, [part]: event.target.value })}
            />
          );
        })}
      </div>
      <div className="grid grid-cols-[1fr_1.6fr] gap-2.5">
        <Button variant="outline" onClick={onClose}>
          {t("chat.back")}
        </Button>
        <Button type="submit" disabled={!ready || busy}>
          {t("chat.send")}
        </Button>
      </div>
    </form>
  );
}
