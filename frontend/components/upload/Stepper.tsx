/** "① Upload → ② Check details → ③ Publish", always visible (RULES.md §1.3). */

const STEPS = ["Upload", "Check details", "Publish"] as const;
const CIRCLED = ["①", "②", "③"] as const;

export default function Stepper({ current, done = false }: { current: 1 | 2 | 3; done?: boolean }) {
  return (
    <ol className="flex flex-wrap items-center gap-x-2 gap-y-2 text-base sm:text-lg" aria-label="Progress">
      {STEPS.map((label, i) => {
        const n = i + 1;
        const finished = n < current || (n === current && done);
        const active = n === current && !done;
        return (
          <li key={label} className="flex items-center gap-2">
            <span
              aria-current={active ? "step" : undefined}
              className={`flex items-center gap-2 rounded-full px-4 py-2 font-semibold ${
                active
                  ? "bg-orange text-white"
                  : finished
                    ? "bg-green/15 text-green"
                    : "bg-slate-200 text-muted"
              }`}
            >
              <span aria-hidden>{finished ? "✓" : CIRCLED[i]}</span>
              {label}
            </span>
            {n < STEPS.length && (
              <span aria-hidden className="text-slate-400">
                →
              </span>
            )}
          </li>
        );
      })}
    </ol>
  );
}
