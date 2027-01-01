// From shadcn/ui (https://github.com/shadcn-ui/ui), base-nova button, changed: Finjan's looks and sizes.
import { Button as ButtonPrimitive } from "@base-ui/react/button";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "cn";

const buttonVariants = cva(
  "inline-flex shrink-0 items-center justify-center gap-2 rounded-[14px] border text-center leading-tight transition-opacity outline-none select-none focus-visible:outline-3 focus-visible:outline-offset-2 focus-visible:outline-ring active:opacity-70 disabled:pointer-events-none disabled:opacity-45",
  {
    variants: {
      variant: {
        default:
          "border-primary bg-primary-fill font-semibold text-primary-foreground shadow-primary",
        outline: "border-input bg-card-fill font-medium text-foreground shadow-card",
        destructive: "border-destructive font-semibold text-destructive",
      },
      size: {
        default: "min-h-12 px-3.5 text-base",
        lg: "min-h-14 px-3.5 text-[19px]",
        icon: "size-12",
      },
    },
    defaultVariants: { variant: "default", size: "default" },
  },
);

function Button({
  className,
  variant,
  size,
  ...props
}: ButtonPrimitive.Props & VariantProps<typeof buttonVariants>) {
  return (
    <ButtonPrimitive
      data-slot="button"
      className={cn(buttonVariants({ variant, size, className }))}
      {...props}
    />
  );
}

export { Button, buttonVariants };
