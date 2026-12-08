import { Slot } from "@radix-ui/react-slot";
import { cva, type VariantProps } from "class-variance-authority";
import type { ButtonHTMLAttributes } from "react";

const styles = cva("button", {
  variants: { variant: { primary: "primary", secondary: "secondary", ghost: "ghost", danger: "danger" },
    size: { default: "", small: "button-small", icon: "button-icon" } },
  defaultVariants: { variant: "primary", size: "default" },
});

type Props = ButtonHTMLAttributes<HTMLButtonElement> & VariantProps<typeof styles> & { asChild?: boolean };
export function Button({ className, variant, size, asChild, ...props }: Props) {
  const Component = asChild ? Slot : "button";
  return <Component className={styles({ variant, size, className })} {...props} />;
}
