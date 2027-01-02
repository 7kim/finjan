// Picking one of a few, saved at once. Each option is a real radio button or checkbox that
// covers its whole line, so the keyboard and the screen reader work as anywhere else.

import { type ComponentProps, type ReactNode, useId, useState } from "react";

import { cn } from "cn";

import type { HubError } from "@/api/client";
import { TickIcon } from "@/components/icons";
import { Note, Outcome } from "@/components/list";
import { Page } from "@/components/page";
import { Button } from "@/components/ui/button";
import { useProblem, useWords, type Word } from "@/words";

const COVER =
  "peer absolute -inset-px appearance-none rounded-[14px] outline-none focus-visible:outline-3 focus-visible:outline-offset-2 focus-visible:outline-ring";
const LINE =
  "relative flex items-center justify-between gap-3 rounded-[14px] border bg-card-fill px-3.5 has-active:opacity-70";

/** What became of a change: saved, or why not. */
export type Saved = { saved: true } | { saved: false; error: HubError | null };

interface ChoiceProps<T extends string> {
  label: string;
  options: readonly (readonly [T, string])[];
  value: T | undefined;
  onPick: (value: T) => void;
  /** Short options side by side, such as the hours of a day. The first takes a whole line. */
  grid?: boolean;
}

export function Choice<T extends string>({ label, options, value, onPick, grid = false }: ChoiceProps<T>) {
  const name = useId();
  return (
    <div role="radiogroup" aria-label={label} className={grid ? "grid grid-cols-4 gap-2" : "flex flex-col gap-2.5"}>
      {options.map(([one, words]) => (
        <label
          key={one}
          className={cn(
            LINE,
            "min-h-14 font-medium",
            grid &&
              "min-h-12 justify-center px-1 tabular-nums first:col-span-4 has-checked:border-primary has-checked:bg-primary-fill has-checked:text-primary-foreground",
          )}
        >
          <input
            type="radio"
            name={name}
            className={COVER}
            checked={one === value}
            onChange={() => onPick(one)}
          />
          <bdi>{words}</bdi>
          {!grid && (
            <span className="invisible flex size-7 shrink-0 items-center justify-center rounded-full bg-good text-background peer-checked:visible">
              <TickIcon className="size-4" />
            </span>
          )}
        </label>
      ))}
    </div>
  );
}

interface SwitchProps {
  on: boolean;
  onChange: () => void;
  children: ReactNode;
}

/** One line that is on or off. */
export function Switch({ on, onChange, children }: SwitchProps) {
  return (
    <label className={cn(LINE, "min-h-[62px] py-2 shadow-card")}>
      <input type="checkbox" role="switch" aria-checked={on} className={COVER} checked={on} onChange={onChange} />
      <span className="flex min-w-0 flex-col gap-0.5">{children}</span>
      <span
        aria-hidden="true"
        className="flex h-[30px] w-[50px] shrink-0 items-center rounded-full border border-input bg-muted p-0.5 peer-checked:justify-end peer-checked:border-primary peer-checked:bg-primary [&>span]:bg-muted-foreground peer-checked:[&>span]:bg-primary-foreground"
      >
        <span className="size-[22px] rounded-full" />
      </span>
    </label>
  );
}

interface PressProps extends ComponentProps<typeof Button> {
  on: boolean;
  /** With no edge of its own while it is off, such as one half of a pair in a frame. */
  plain?: boolean;
}

/** A button that stays pressed while what it names is so. */
export function PressButton({ on, plain = false, className, ...props }: PressProps) {
  return (
    <Button
      variant={on ? "default" : "outline"}
      aria-pressed={on}
      className={cn("font-medium", plain && !on && "border-transparent bg-none shadow-none", className)}
      {...props}
    />
  );
}

interface ChoicePageProps<T extends string> {
  title: string;
  back: string;
  note?: string;
  options: readonly (readonly [T, string])[];
  /** What the hub has, or undefined while it isn't known. */
  value: T | undefined;
  save: (value: T) => Promise<Saved>;
  /** What to say once it is saved, and when it couldn't be. */
  done?: Word;
  failed?: Word;
  grid?: boolean;
}

/** A page with one choice. The tap shows at once, and goes back if the hub couldn't save it. */
export function ChoicePage<T extends string>(props: ChoicePageProps<T>) {
  const { title, back, note, options, value, save, grid } = props;
  const { t } = useWords();
  const problem = useProblem();
  const [picked, setPicked] = useState<T>();
  const [last, setLast] = useState<Saved>();

  async function pick(one: T) {
    if (picked !== undefined) return; // one change at a time
    setPicked(one);
    setLast(undefined);
    setLast(await save(one));
    setPicked(undefined);
  }

  return (
    <Page title={title} back={back}>
      {note && <Note>{note}</Note>}
      <Choice
        label={title}
        options={options}
        value={picked ?? value}
        onPick={(one) => void pick(one)}
        grid={grid ?? false}
      />
      {last && (
        <Outcome good={last.saved}>
          {last.saved
            ? t(props.done ?? "decaf.saved")
            : props.failed
              ? t(props.failed)
              : problem(last.error, "beans.not_saved")}
        </Outcome>
      )}
    </Page>
  );
}
