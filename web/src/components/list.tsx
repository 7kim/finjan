// A page's cards and the lines in them, as in the approved design.

import type { ComponentProps, ReactNode } from "react";

import { cn } from "cn";

import type { HubError } from "@/api/client";
import { NextIcon } from "@/components/icons";
import { Button, buttonVariants } from "@/components/ui/button";
import { useProblem, useWords } from "@/words";

export function Card({ className, ...props }: ComponentProps<"div">) {
  return (
    <div
      className={cn("flex flex-col gap-2.5 rounded-[18px] border bg-card-fill p-4 shadow-card", className)}
      {...props}
    />
  );
}

/** A card of links under a small heading. */
export function Group({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-1.5">
      <SmallHeading>{title}</SmallHeading>
      <Card className="gap-0 divide-y px-3.5 py-0">{children}</Card>
    </section>
  );
}

export function SmallHeading({ children }: { children: string }) {
  return <h2 className="text-[15px] font-medium text-muted-foreground">{children}</h2>;
}

/** One line of a group: where it leads, and what is set there now. */
export function RowLink({ to, name, value }: { to: string; name: string; value?: string | undefined }) {
  return (
    <a
      href={`#${to}`}
      className="flex min-h-12 items-center justify-between gap-3 outline-none focus-visible:outline-3 focus-visible:outline-ring active:opacity-70"
    >
      <bdi>{name}</bdi>{" "}
      <span className="flex items-center gap-1.5 text-end text-[15px] text-muted-foreground">
        <bdi>{value}</bdi>
        <NextIcon className="size-4 shrink-0 rtl:-scale-x-100" />
      </span>
    </a>
  );
}

export function Note({ children }: { children: ReactNode }) {
  return <p className="text-[15px] text-pretty text-muted-foreground">{children}</p>;
}

/** What became of a change: read out as it shows. */
export function Outcome({ good, children }: { good: boolean; children: ReactNode }) {
  return (
    <p role={good ? "status" : "alert"} className={good ? "text-good" : "text-destructive"}>
      {children}
    </p>
  );
}

/** A page whose first read failed: what went wrong, and a way to read again. */
export function Unread({ error, onRetry }: { error: HubError | null; onRetry: () => void }) {
  const { t } = useWords();
  const problem = useProblem();
  return (
    <>
      <p role="alert">{problem(error)}</p>
      <Button variant="outline" onClick={onRetry}>
        {t("action.try_again")}
      </Button>
    </>
  );
}

interface LineLinkProps {
  name: string;
  line: string;
  to?: string;
  onOpen?: () => void;
}

/** A card that leads on: a name over a quiet line. */
export function LineLink({ name, line, to, onOpen }: LineLinkProps) {
  const className = cn(buttonVariants({ variant: "outline" }), "min-h-15 justify-between py-2 text-start");
  const inside = (
    <>
      <span className="flex min-w-0 flex-col gap-0.5">
        <bdi className="text-[17px]">{name}</bdi>
        <span className="text-sm font-normal text-muted-foreground">{line}</span>
      </span>
      <NextIcon className="size-5 shrink-0 rtl:-scale-x-100" />
    </>
  );
  return to ? (
    <a href={`#${to}`} className={className}>
      {inside}
    </a>
  ) : (
    <button type="button" className={className} onClick={onOpen}>
      {inside}
    </button>
  );
}
