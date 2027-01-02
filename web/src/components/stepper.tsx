// A number a person changes with − and +.

import { Outcome } from "@/components/list";
import { Button } from "@/components/ui/button";
import { useWords, type Word } from "@/words";

/** What a button says it does, and its tap: none where the number can go no further. */
type Step = [label: Word, tap: (() => void) | undefined];

interface Props {
  name: string;
  value: string;
  less: Step;
  more: Step;
  /** What is wrong with the number, beside it. */
  problem?: string | undefined;
}

/** A number with − and + beside it. */
export function Stepper({ name, value, less, more, problem }: Props) {
  return (
    <div className="py-2.5">
    <div className="flex items-center justify-between gap-3">
      <span>{name}</span>
      <span className="flex items-center gap-2">
        <StepButton step={less}>−</StepButton>
        <output aria-label={name} className="min-w-17 text-center text-[20px] font-medium tabular-nums">
          <bdi>{value}</bdi>
        </output>
        <StepButton step={more}>+</StepButton>
      </span>
    </div>
    {problem && <Outcome good={false}>{problem}</Outcome>}
    </div>
  );
}

function StepButton({ step: [label, tap], children }: { step: Step; children: string }) {
  const { t } = useWords();
  return (
    <Button
      variant="outline"
      size="icon"
      className="text-2xl"
      aria-label={t(label)}
      disabled={tap === undefined}
      onClick={tap}
    >
      {children}
    </Button>
  );
}
