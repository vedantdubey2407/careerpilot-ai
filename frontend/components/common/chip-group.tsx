"use client";

import { Check } from "lucide-react";

import { cn } from "@/lib/utils";

/** Accessible toggle group. `multiple` → checkbox semantics, otherwise radio semantics. */
export function ChipGroup<T extends string>({
  label,
  options,
  value,
  onChange,
  multiple = true,
}: {
  label: string;
  options: { value: T; label: string }[];
  value: T[];
  onChange: (next: T[]) => void;
  multiple?: boolean;
}) {
  return (
    <div role={multiple ? "group" : "radiogroup"} aria-label={label} className="flex flex-wrap gap-2">
      {options.map((o) => {
        const selected = value.includes(o.value);
        return (
          <button
            key={o.value}
            type="button"
            role={multiple ? "checkbox" : "radio"}
            aria-checked={selected}
            onClick={() =>
              onChange(multiple ? (selected ? value.filter((v) => v !== o.value) : [...value, o.value]) : [o.value])
            }
            className={cn(
              "inline-flex items-center gap-1.5 rounded-md border px-3 py-1.5 text-sm transition-colors",
              selected
                ? "border-primary bg-primary/10 text-foreground"
                : "border-input bg-card text-muted-foreground hover:text-foreground",
            )}
          >
            {selected && <Check className="size-3.5 text-primary" aria-hidden />}
            {o.label}
          </button>
        );
      })}
    </div>
  );
}
