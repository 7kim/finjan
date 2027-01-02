// Two or three figures side by side, each over the word for it.

import { cn } from "cn";

export function Facts({ of, big = false }: { of: [value: string, word: string][]; big?: boolean }) {
  return (
    <dl className={cn("grid gap-2.5", of.length === 2 ? "grid-cols-2" : "grid-cols-3")}>
      {of.map(([value, word]) => (
        <div
          key={word}
          className={cn("flex min-w-0 flex-col-reverse justify-end", big && "text-center")}
        >
          <dt className="text-sm text-muted-foreground">{word}</dt>
          <dd
            className={cn(
              "leading-[1.15] font-medium break-words tabular-nums",
              big ? "text-[26px]" : value.length > 9 ? "text-base" : "text-[22px]",
            )}
          >
            <bdi>{value}</bdi>
          </dd>
        </div>
      ))}
    </dl>
  );
}
