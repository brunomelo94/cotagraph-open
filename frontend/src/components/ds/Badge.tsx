import type { ReactNode } from "react";
import { cva, type VariantProps } from "class-variance-authority";

const badge = cva("text-label inline-flex items-center rounded-sm border px-2 py-0.5", {
  variants: {
    variant: {
      neutral: "border-rule text-muted-foreground",
      amendment: "border-amendment text-amendment",
      ceap: "border-ceap text-ceap",
      success: "border-success text-success",
      warning: "border-warning text-warning",
      danger: "border-danger text-danger",
    },
  },
  defaultVariants: { variant: "neutral" },
});

export function Badge({ children, variant }: { children: ReactNode } & VariantProps<typeof badge>) {
  return <span className={badge({ variant })}>{children}</span>;
}
