// Shared Tailwind classes so every form looks the same (RULES.md §1.11: ≥ 15px text, ≥ 44px controls).

export const inputClass =
  "mt-1 block min-h-12 w-full rounded-lg border border-slate-300 bg-white px-3 text-base text-ink placeholder:text-slate-400 focus:border-blue focus:outline-none";

export const labelClass = "block text-base font-medium text-ink";

export const primaryButtonClass =
  "flex min-h-12 w-full items-center justify-center rounded-lg bg-orange px-6 text-lg font-semibold text-white hover:bg-orange-dark disabled:cursor-not-allowed disabled:opacity-60";
