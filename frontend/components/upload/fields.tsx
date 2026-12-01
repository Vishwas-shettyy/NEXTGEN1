"use client";

import type { ReactNode } from "react";

import { formatNumber, formatRupees, parseNumber } from "@/lib/format";
import type { ThresholdOp } from "@/types/api";

import EvidenceQuote from "./EvidenceQuote";

/** Where a value came from in the PDF; null = the PDF did not have it. */
export interface Source {
  evidence: string;
  page: number | null;
}

const AMBER_BOX = "border-amber-400 bg-amber-50";

/** "From the document" quote, "Changed by you", or the amber "Not in document" note. */
export function SourceNote({
  source,
  changed,
  onShowPage,
}: {
  source: Source | null;
  changed: boolean;
  onShowPage: (page: number) => void;
}) {
  if (source && !changed) return <EvidenceQuote evidence={source.evidence} page={source.page} onShowPage={onShowPage} />;
  if (source && changed) {
    return (
      <p className="mt-1 text-[15px] text-slate-500">
        ✏️ Changed by you (the document said: “{source.evidence}”)
      </p>
    );
  }
  return null;
}

export function Tooltip({ text }: { text: string }) {
  return (
    <span
      tabIndex={0}
      title={text}
      aria-label={text}
      className="ml-1 inline-flex h-6 w-6 cursor-help items-center justify-center rounded-full bg-slate-200 text-sm font-semibold text-muted"
    >
      i
    </span>
  );
}

/**
 * One labelled field of the review form. Amber when the document didn't contain it and the user
 * hasn't typed it yet; red text when the user tried to publish without it.
 */
export function FieldShell({
  id,
  label,
  tooltip,
  missing,
  error,
  helper,
  note,
  children,
}: {
  id: string;
  label: string;
  tooltip?: string;
  missing: boolean;
  error?: string;
  helper?: ReactNode;
  note?: ReactNode;
  children: ReactNode;
}) {
  return (
    <div id={`field-${id}`} className={`rounded-xl border-2 p-4 ${missing ? AMBER_BOX : "border-transparent bg-white"}`}>
      <label htmlFor={id} className="flex items-center text-lg font-semibold text-ink">
        {label}
        {tooltip && <Tooltip text={tooltip} />}
      </label>
      {missing && (
        <p className="mt-1 text-base font-medium text-amber-800">⚠️ Not in document: please enter</p>
      )}
      {children}
      {helper && <p className="mt-1 text-[15px] text-muted">{helper}</p>}
      {note}
      {error && (
        <p role="alert" className="mt-1 text-base font-medium text-red">
          {error}
        </p>
      )}
    </div>
  );
}

const inputBase =
  "block min-h-12 w-full rounded-lg border bg-white px-3 text-lg text-ink placeholder:text-slate-400 focus:border-blue focus:outline-none";

export function NumberInput({
  id,
  value,
  onChange,
  unit,
  placeholder,
  invalid,
  money = false,
}: {
  id: string;
  value: string;
  onChange: (v: string) => void;
  unit: string;
  placeholder?: string;
  invalid?: boolean;
  money?: boolean;
}) {
  const n = parseNumber(value);
  return (
    <div className="mt-2">
      <div className="flex items-center gap-2">
        {money && <span className="text-lg font-semibold text-muted">₹</span>}
        <input
          id={id}
          type="text"
          inputMode="decimal"
          autoComplete="off"
          value={value}
          placeholder={placeholder}
          onChange={(e) => onChange(e.target.value)}
          aria-invalid={invalid || undefined}
          className={`${inputBase} max-w-56 ${invalid ? "border-red" : "border-slate-300"}`}
        />
        <span className="whitespace-nowrap text-base text-muted">{unit}</span>
      </div>
      {n !== null && Math.abs(n) >= 1000 && (
        <p className="mt-1 text-[15px] text-muted">= {money ? formatRupees(n) : formatNumber(n)}</p>
      )}
    </div>
  );
}

// ---------- Editable parameter rows (supplier properties / buyer thresholds) ----------

export interface ParamRow {
  key: string;
  param: string;
  op: ThresholdOp;
  value: string;
  unit: string;
  /** The verified extracted row this one started from (null = added by the user). */
  original: { param: string; op: ThresholdOp; value: number; unit: string; source: Source } | null;
}

const OP_LABEL: Record<ThresholdOp, string> = { "<=": "≤ at most", ">=": "≥ at least", "=": "= exactly" };

let rowCounter = 0;
/** Stable React keys. (crypto.randomUUID is missing on plain-http LAN addresses.) */
export function newRowKey(): string {
  rowCounter += 1;
  return `row-${rowCounter}`;
}

const same = (a: string, b: string) => a.trim().toLowerCase() === b.trim().toLowerCase();

export function rowChanged(row: ParamRow, withOp: boolean): boolean {
  const o = row.original;
  if (!o) return false;
  return !(
    same(row.param, o.param) &&
    parseNumber(row.value) === o.value &&
    same(row.unit, o.unit) &&
    (!withOp || row.op === o.op)
  );
}

export function ParamRows({
  rows,
  onChange,
  withOp,
  addLabel,
  emptyText,
  errors,
  onShowPage,
}: {
  rows: ParamRow[];
  onChange: (rows: ParamRow[]) => void;
  withOp: boolean;
  addLabel: string;
  emptyText: string;
  errors: Record<string, string>;
  onShowPage: (page: number) => void;
}) {
  function update(key: string, patch: Partial<ParamRow>) {
    onChange(rows.map((r) => (r.key === key ? { ...r, ...patch } : r)));
  }
  function remove(key: string) {
    onChange(rows.filter((r) => r.key !== key));
  }
  function add() {
    onChange([...rows, { key: newRowKey(), param: "", op: "<=", value: "", unit: "%", original: null }]);
  }

  const small = "min-h-12 rounded-lg border border-slate-300 bg-white px-3 text-base text-ink focus:border-blue focus:outline-none";
  return (
    <div className="mt-2 space-y-3">
      {rows.length === 0 && <p className="text-base text-muted">{emptyText}</p>}
      {rows.map((row) => (
        <div key={row.key} className="rounded-lg border border-slate-200 bg-slate-50 p-3">
          <div className="flex flex-wrap items-center gap-2">
            <input
              aria-label="What is measured (e.g. Moisture)"
              placeholder="e.g. Moisture"
              value={row.param}
              onChange={(e) => update(row.key, { param: e.target.value })}
              className={`${small} min-w-0 flex-1 basis-36`}
            />
            {withOp && (
              <select
                aria-label="Limit type"
                value={row.op}
                onChange={(e) => update(row.key, { op: e.target.value as ThresholdOp })}
                className={`${small} w-36`}
              >
                {(Object.keys(OP_LABEL) as ThresholdOp[]).map((op) => (
                  <option key={op} value={op}>
                    {OP_LABEL[op]}
                  </option>
                ))}
              </select>
            )}
            <input
              aria-label="Value"
              inputMode="decimal"
              placeholder="Value"
              value={row.value}
              onChange={(e) => update(row.key, { value: e.target.value })}
              className={`${small} w-24 ${errors[row.key] ? "border-red" : ""}`}
            />
            <input
              aria-label="Unit"
              placeholder="Unit"
              value={row.unit}
              onChange={(e) => update(row.key, { unit: e.target.value })}
              className={`${small} w-20`}
            />
            <button
              type="button"
              onClick={() => remove(row.key)}
              aria-label={`Remove ${row.param || "this row"}`}
              className="min-h-12 min-w-12 rounded-lg text-xl text-slate-500 hover:bg-red/10 hover:text-red"
            >
              ✕
            </button>
          </div>
          {row.original ? (
            <SourceNote source={row.original.source} changed={rowChanged(row, withOp)} onShowPage={onShowPage} />
          ) : (
            <p className="mt-1 text-[15px] text-slate-500">✏️ Added by you</p>
          )}
          {errors[row.key] && (
            <p role="alert" className="mt-1 text-base font-medium text-red">
              {errors[row.key]}
            </p>
          )}
        </div>
      ))}
      <button type="button" onClick={add} className="min-h-11 text-base font-semibold text-blue underline">
        {addLabel}
      </button>
    </div>
  );
}
