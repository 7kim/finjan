// The phone's own picker, in the look of Input.
import { cn } from "cn";
import type { ComponentProps } from "react";

function Select({ className, ...props }: ComponentProps<"select">) {
  return (
    <select
      data-slot="select"
      className={cn(
        "min-h-[50px] w-full min-w-0 rounded-[14px] border border-input bg-card px-3 text-[17px] outline-none focus-visible:outline-3 focus-visible:outline-offset-2 focus-visible:outline-ring disabled:opacity-45 aria-invalid:border-destructive",
        className,
      )}
      {...props}
    />
  );
}

export { Select };
