// A screen that says one thing in the middle, with its buttons at the bottom: a brew that waits,
// ended or couldn't start.

import type { ReactNode } from "react";

interface Props {
  title: string;
  icon?: ReactNode;
  children?: ReactNode;
  /** The buttons, the main one last, where the thumb is. */
  actions?: ReactNode;
}

export function Screen({ title, icon, children, actions }: Props) {
  return (
    <main className="mx-auto flex min-h-0 w-full max-w-[480px] flex-1 flex-col gap-3.5 overflow-y-auto px-5 pt-5 pb-3.5">
      <div className="my-auto flex flex-col items-center gap-4 text-center">
        {icon}
        {/* Read out when it changes, as nobody tapped for it. */}
        <div role="status" className="flex max-w-full flex-col items-center gap-3">
          <h1 className="-mb-[0.14em] max-w-full bg-heading-fill bg-clip-text pb-[0.14em] font-serif text-[38px] leading-[1.05] font-semibold text-balance break-words text-transparent lining-nums rtl:leading-[1.3]">
            <bdi>{title}</bdi>
          </h1>
          {children}
        </div>
      </div>
      {actions}
    </main>
  );
}

/** What went wrong, as a picture in a ring. */
export function Trouble({ children }: { children: ReactNode }) {
  return (
    <div className="flex size-22 items-center justify-center rounded-full border-2 border-warning text-warning [&_svg]:size-11">
      {children}
    </div>
  );
}
