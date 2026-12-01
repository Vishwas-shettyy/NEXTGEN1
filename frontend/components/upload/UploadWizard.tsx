"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";

import { useToast } from "@/components/Toast";
import { api, API_URL, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { formatNumber, formatRupees, parseNumber } from "@/lib/format";
import type {
  DocumentKind,
  EvidencedValue,
  ListingIn,
  ListingOut,
  MaterialOut,
  PropertyOut,
  RequirementIn,
  RequirementOut,
  ThresholdOp,
  ThresholdOut,
  UploadOut,
} from "@/types/api";

import DropZone from "./DropZone";
import EvidenceQuote from "./EvidenceQuote";
import { FieldShell, newRowKey, NumberInput, ParamRows, SourceNote, Tooltip, type ParamRow, type Source } from "./fields";
import Stepper from "./Stepper";

/**
 * The one upload wizard (CODE.md §5.4, §9): ① Upload → ② Check details → ③ Publish.
 * kind="supplier_sds" publishes a listing; kind="buyer_requirement" publishes a requirement.
 */

const CONFIG = {
  supplier_sds: {
    role: "supplier",
    title: "Upload a by-product PDF",
    intro: "We read the PDF and fill in the form for you. You only check it and publish.",
    dropHint: "Your SDS, test report or certificate of analysis",
    rowsLabel: "Material properties (optional)",
    rowsTooltip: "Measured values from your report, e.g. Moisture 0.8 %. Buyers' requirements are checked against these.",
    rowsAdd: "+ Add a property",
    rowsEmpty: "No properties found in the document. Add any you know, or leave this empty.",
    successLine: "We'll show interested buyers on your dashboard as soon as one needs your material.",
  },
  buyer_requirement: {
    role: "buyer",
    title: "Upload your requirement PDF",
    intro: "We read your spec sheet and fill in the form for you. You only check it and publish.",
    dropHint: "Your material spec sheet or purchase requirement",
    rowsLabel: "Your quality limits (optional)",
    rowsTooltip: "Limits the material must meet, e.g. Moisture ≤ 1 %. We compare them with each supplier's document.",
    rowsAdd: "+ Add a limit",
    rowsEmpty: "No limits found in the document. Add any you need, or leave this empty.",
    successLine: "We'll show matching suppliers on your dashboard as soon as we find them.",
  },
} as const;

type Errors = Record<string, string>;

interface FormState {
  materialId: string;
  quantity: string;
  price: string; // supplier: price ₹/t · buyer: max delivered price ₹/t
  duration: string; // buyer only
  rows: ParamRow[];
}

function sourceOf(v: EvidencedValue | null | undefined): Source | null {
  return v && v.value !== null && v.evidence ? { evidence: v.evidence, page: v.page } : null;
}

function numText(v: EvidencedValue | null | undefined): string {
  return v && typeof v.value === "number" ? String(v.value) : "";
}

function rowsFrom(items: (PropertyOut | ThresholdOut)[] | null | undefined): ParamRow[] {
  return (items ?? []).map((it) => {
    const op: ThresholdOp = "op" in it ? it.op : "<=";
    const unit = it.unit ?? "";
    return {
      key: newRowKey(),
      param: it.param,
      op,
      value: String(it.value),
      unit,
      original: { param: it.param, op, value: it.value, unit, source: { evidence: it.evidence, page: it.page } },
    };
  });
}

function initialForm(upload: UploadOut, supplier: boolean): FormState {
  const f = upload.extraction.fields;
  return {
    materialId: f.material_id === "unknown" ? "" : f.material_id,
    quantity: numText(f.quantity_tpm),
    price: numText(supplier ? f.price_per_t : f.max_delivered_price_per_t),
    duration: numText(f.duration_months),
    rows: rowsFrom(supplier ? f.properties : f.thresholds),
  };
}

function validate(form: FormState, supplier: boolean): Errors {
  const e: Errors = {};
  if (!form.materialId) e.material = "Please choose the material.";
  const qty = parseNumber(form.quantity);
  if (qty === null) e.quantity = "Please enter how many tonnes per month.";
  else if (qty <= 0) e.quantity = "Quantity must be more than 0.";
  if (parseNumber(form.price) === null) {
    e.price = supplier
      ? "Please enter your price per tonne. Use a minus sign if you pay a gate fee."
      : "Please enter the most you will pay per tonne, delivered to your site.";
  }
  if (!supplier) {
    const d = parseNumber(form.duration);
    if (d === null || !Number.isInteger(d) || d < 1 || d > 120) e.duration = "Please enter a whole number of months (1–120).";
  }
  for (const row of form.rows) {
    const blank = !row.param.trim() && !row.value.trim();
    if (blank) continue; // empty rows are simply ignored
    if (!row.param.trim()) e[row.key] = "Please say what is measured, or remove this row.";
    else if (parseNumber(row.value) === null) e[row.key] = "Please enter a number, or remove this row.";
  }
  return e;
}

/** Fetch the stored PDF as a blob, so the preview works wherever the API works (no third-party iframe cookie). */
function usePdfUrl(documentId: number | null): { url: string | null; failed: boolean } {
  const [state, setState] = useState<{ id: number; url: string | null; failed: boolean } | null>(null);
  useEffect(() => {
    if (documentId === null) return;
    let objectUrl: string | null = null;
    let cancelled = false;
    fetch(`${API_URL}/documents/${documentId}/file`, { credentials: "include" })
      .then((r) => (r.ok ? r.blob() : Promise.reject(new Error(String(r.status)))))
      .then((blob) => {
        if (cancelled) return;
        objectUrl = URL.createObjectURL(blob);
        setState({ id: documentId, url: objectUrl, failed: false });
      })
      .catch(() => !cancelled && setState({ id: documentId, url: null, failed: true }));
    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [documentId]);
  if (!state || state.id !== documentId) return { url: null, failed: false };
  return { url: state.url, failed: state.failed };
}

export default function UploadWizard({ kind }: { kind: DocumentKind }) {
  const cfg = CONFIG[kind];
  const supplier = kind === "supplier_sds";
  const { user } = useAuth();
  const router = useRouter();
  const toast = useToast();

  const [materials, setMaterials] = useState<MaterialOut[]>([]);
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [upload, setUpload] = useState<UploadOut | null>(null);
  const [form, setForm] = useState<FormState | null>(null);
  const [errors, setErrors] = useState<Errors>({});
  const [publishing, setPublishing] = useState(false);
  const [publishError, setPublishError] = useState<string | null>(null);
  const [published, setPublished] = useState<ListingOut | RequirementOut | null>(null);
  const [previewPage, setPreviewPage] = useState(1);
  const pdf = usePdfUrl(upload?.document_id ?? null);

  useEffect(() => {
    if (user === null) router.replace("/login");
  }, [user, router]);

  useEffect(() => {
    api<MaterialOut[]>("/materials")
      .then(setMaterials)
      .catch(() => setMaterials([]));
  }, []);

  if (user === undefined) {
    return <p className="mx-auto w-full max-w-5xl px-4 py-12 text-lg text-muted">Loading…</p>;
  }
  if (user === null) return null;
  if (user.role !== cfg.role && user.role !== "both") {
    return (
      <div className="mx-auto w-full max-w-3xl px-4 py-12">
        <h1 className="text-3xl font-bold text-navy">{cfg.title}</h1>
        <p className="mt-3 text-lg text-muted">
          This page is for {cfg.role} accounts. Your account is set up to {user.role === "supplier" ? "sell" : "buy"}.
        </p>
        <Link href="/dashboard" className="mt-6 inline-block text-base font-medium text-blue underline">
          ← Back to dashboard
        </Link>
      </div>
    );
  }

  const step: 1 | 2 | 3 = published ? 3 : upload ? 2 : 1;

  async function onFile(file: File) {
    setUploading(true);
    setUploadError(null);
    const body = new FormData();
    body.append("file", file);
    body.append("kind", kind);
    try {
      const res = await api<UploadOut>("/uploads", { method: "POST", body });
      setUpload(res);
      setForm(initialForm(res, supplier));
      setErrors({});
      setPreviewPage(1);
      toast(res.text_extracted ? "Document read ✓ Please check the values" : "Please type the values", "info");
      window.scrollTo({ top: 0 });
    } catch (err) {
      setUploadError(err instanceof ApiError ? err.message : "Something went wrong. Please try again.");
    } finally {
      setUploading(false);
    }
  }

  function reset() {
    setUpload(null);
    setForm(null);
    setErrors({});
    setPublishError(null);
    setPublished(null);
    setUploadError(null);
  }

  function startOver() {
    if (window.confirm("Are you sure? The values on this page will be cleared.")) reset();
  }

  function patch(p: Partial<FormState>) {
    setForm((f) => (f ? { ...f, ...p } : f));
  }

  async function onPublish(e: FormEvent) {
    e.preventDefault();
    if (!form || !upload) return;
    const found = validate(form, supplier);
    setErrors(found);
    setPublishError(null);
    const firstKey = Object.keys(found)[0];
    if (firstKey) {
      toast("Please fill in the highlighted fields", "error");
      const el = document.getElementById(`field-${firstKey}`) ?? document.getElementById(`rows`);
      el?.scrollIntoView({ behavior: "smooth", block: "center" });
      return;
    }
    const rows = form.rows
      .filter((r) => r.param.trim() && parseNumber(r.value) !== null)
      .map((r) => ({ param: r.param.trim(), value: parseNumber(r.value) as number, unit: r.unit.trim() || null, op: r.op }));
    setPublishing(true);
    try {
      let res: ListingOut | RequirementOut;
      if (supplier) {
        const body: ListingIn = {
          document_id: upload.document_id,
          material_id: form.materialId,
          quantity_tpm: parseNumber(form.quantity) as number,
          price_per_t: parseNumber(form.price) as number,
          properties: rows.map(({ param, value, unit }) => ({ param, value, unit })),
        };
        res = await api<ListingOut>("/listings", { method: "POST", body: JSON.stringify(body) });
      } else {
        const body: RequirementIn = {
          document_id: upload.document_id,
          material_id: form.materialId,
          quantity_tpm: parseNumber(form.quantity) as number,
          max_delivered_price_per_t: parseNumber(form.price) as number,
          duration_months: parseNumber(form.duration) as number,
          thresholds: rows,
        };
        res = await api<RequirementOut>("/requirements", { method: "POST", body: JSON.stringify(body) });
      }
      setPublished(res);
      toast("Published ✓");
      window.scrollTo({ top: 0 });
    } catch (err) {
      setPublishError(err instanceof ApiError ? err.message : "Something went wrong. Please try again.");
    } finally {
      setPublishing(false);
    }
  }

  return (
    <div className={`mx-auto w-full px-4 py-8 ${step === 2 ? "max-w-7xl" : "max-w-3xl"}`}>
      <Link href="/dashboard" className="text-base font-medium text-blue underline">
        ← Back to dashboard
      </Link>
      <h1 className="mt-3 text-3xl font-bold text-navy">{cfg.title}</h1>
      <div className="mt-4">
        <Stepper current={step} done={step === 3} />
      </div>

      {step === 1 && (
        <div className="mt-8">
          <p className="mb-4 text-lg text-muted">{cfg.intro}</p>
          <DropZone hint={cfg.dropHint} busy={uploading} error={uploadError} onFile={onFile} />
        </div>
      )}

      {step === 2 && upload && form && (
        <ReviewStep
          kind={kind}
          upload={upload}
          form={form}
          patch={patch}
          materials={materials}
          errors={errors}
          pdfUrl={pdf.url}
          pdfFailed={pdf.failed}
          previewPage={previewPage}
          onShowPage={setPreviewPage}
          publishing={publishing}
          publishError={publishError}
          onPublish={onPublish}
          onStartOver={startOver}
        />
      )}

      {step === 3 && published && (
        <SuccessStep published={published} supplier={supplier} line={cfg.successLine} onAgain={reset} />
      )}
    </div>
  );
}

// ---------- Step ② ----------

function ReviewStep(props: {
  kind: DocumentKind;
  upload: UploadOut;
  form: FormState;
  patch: (p: Partial<FormState>) => void;
  materials: MaterialOut[];
  errors: Errors;
  pdfUrl: string | null;
  pdfFailed: boolean;
  previewPage: number;
  onShowPage: (page: number) => void;
  publishing: boolean;
  publishError: string | null;
  onPublish: (e: FormEvent) => void;
  onStartOver: () => void;
}) {
  const { kind, upload, form, patch, materials, errors, onShowPage } = props;
  const cfg = CONFIG[kind];
  const supplier = kind === "supplier_sds";
  const f = upload.extraction.fields;

  const materialSource = sourceOf(f.material_name);
  const qtySource = sourceOf(f.quantity_tpm);
  const priceSource = sourceOf(supplier ? f.price_per_t : f.max_delivered_price_per_t);
  const durationSource = sourceOf(f.duration_months);
  const extractedMaterial = f.material_id === "unknown" ? "" : f.material_id;

  const changedNum = (text: string, v: EvidencedValue | null | undefined) =>
    v !== null && v !== undefined && typeof v.value === "number" && parseNumber(text) !== v.value;
  const typedNote = (source: Source | null, text: string) =>
    !source && text.trim() ? <p className="mt-1 text-[15px] text-slate-500">✏️ Entered by you</p> : null;

  return (
    <div className="mt-6">
      {upload.message && (
        <p className="mb-4 rounded-xl border-2 border-amber-400 bg-amber-50 px-4 py-3 text-lg text-amber-900">
          {upload.text_extracted ? "👉 " : "📷 "}
          {upload.message}
        </p>
      )}

      <div className="grid gap-6 lg:grid-cols-2">
        {/* Left: the PDF */}
        <section aria-label="Your document" className="lg:sticky lg:top-4 lg:self-start">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <p className="text-base text-muted">
              <span aria-hidden>📄 </span>
              <strong className="text-ink">{upload.filename}</strong>
              {upload.text_extracted && " · Values extracted from this document"}
            </p>
            {props.pdfUrl && (
              <a href={props.pdfUrl} target="_blank" rel="noreferrer" className="text-base font-medium text-blue underline">
                Open in new tab
              </a>
            )}
          </div>
          <div className="mt-2 h-[55vh] overflow-hidden rounded-xl border border-slate-300 bg-slate-100 lg:h-[calc(100vh-10rem)]">
            {props.pdfUrl ? (
              <iframe
                key={props.previewPage}
                src={`${props.pdfUrl}#page=${props.previewPage}`}
                title={`Preview of ${upload.filename}`}
                className="h-full w-full"
              />
            ) : (
              <p className="p-6 text-base text-muted">
                {props.pdfFailed ? "We couldn't show the preview. You can still check and publish the values." : "Loading preview…"}
              </p>
            )}
          </div>
        </section>

        {/* Right: the fields */}
        <form onSubmit={props.onPublish} noValidate className="space-y-4">
          <p className="text-lg text-ink">
            {upload.text_extracted
              ? "Check each value. The grey line under it is where we found it in your PDF. Click it to see the page."
              : "Please type the values from your document."}
          </p>

          <FieldShell
            id="material"
            label="Material"
            missing={!extractedMaterial && !form.materialId}
            error={errors.material}
            note={
              materialSource ? (
                <EvidenceQuote evidence={materialSource.evidence} page={materialSource.page} onShowPage={onShowPage} />
              ) : null
            }
          >
            <select
              id="material"
              value={form.materialId}
              onChange={(e) => patch({ materialId: e.target.value })}
              aria-invalid={errors.material ? true : undefined}
              className={`mt-2 block min-h-12 w-full rounded-lg border bg-white px-3 text-lg text-ink focus:border-blue focus:outline-none ${errors.material ? "border-red" : "border-slate-300"}`}
            >
              <option value="">Choose the material…</option>
              {materials.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.name}
                </option>
              ))}
            </select>
          </FieldShell>

          <FieldShell
            id="quantity"
            label={supplier ? "Quantity available" : "Quantity you need"}
            missing={!qtySource && !form.quantity.trim()}
            error={errors.quantity}
            note={
              <>
                <SourceNote source={qtySource} changed={changedNum(form.quantity, f.quantity_tpm)} onShowPage={onShowPage} />
                {typedNote(qtySource, form.quantity)}
              </>
            }
          >
            <NumberInput id="quantity" value={form.quantity} onChange={(v) => patch({ quantity: v })} unit="t/month" placeholder="e.g. 300" invalid={!!errors.quantity} />
          </FieldShell>

          <FieldShell
            id="price"
            label={supplier ? "Your price" : "Most you will pay, delivered"}
            tooltip={
              supplier
                ? "Your price per tonne at your gate, before transport. A negative number means you pay the buyer to take it (gate fee)."
                : "Estimated delivered cost = supplier's price + distance × freight rate. Suppliers above this are marked as over your budget."
            }
            missing={!priceSource && !form.price.trim()}
            error={errors.price}
            helper={supplier ? "Negative = you pay a gate fee (e.g. −150 means you pay ₹150 per tonne)." : "Including transport to your site."}
            note={
              <>
                <SourceNote
                  source={priceSource}
                  changed={changedNum(form.price, supplier ? f.price_per_t : f.max_delivered_price_per_t)}
                  onShowPage={onShowPage}
                />
                {typedNote(priceSource, form.price)}
              </>
            }
          >
            <NumberInput id="price" value={form.price} onChange={(v) => patch({ price: v })} unit="per tonne" placeholder="e.g. 1200" invalid={!!errors.price} money />
          </FieldShell>

          {!supplier && (
            <FieldShell
              id="duration"
              label="For how many months?"
              missing={!durationSource && !form.duration.trim()}
              error={errors.duration}
              helper="Most contracts are 12 months."
              note={
                <>
                  <SourceNote source={durationSource} changed={changedNum(form.duration, f.duration_months)} onShowPage={onShowPage} />
                  {typedNote(durationSource, form.duration)}
                </>
              }
            >
              <NumberInput id="duration" value={form.duration} onChange={(v) => patch({ duration: v })} unit="months" placeholder="e.g. 12" invalid={!!errors.duration} />
            </FieldShell>
          )}

          <div id="rows" className="rounded-xl bg-white p-4">
            <p className="flex items-center text-lg font-semibold text-ink">
              {cfg.rowsLabel}
              <Tooltip text={cfg.rowsTooltip} />
            </p>
            <ParamRows
              rows={form.rows}
              onChange={(rows) => patch({ rows })}
              withOp={!supplier}
              addLabel={cfg.rowsAdd}
              emptyText={cfg.rowsEmpty}
              errors={errors}
              onShowPage={onShowPage}
            />
          </div>

          {supplier && (f.hazards?.length ?? 0) > 0 && (
            <div className="rounded-xl bg-white p-4">
              <p className="text-lg font-semibold text-ink">Hazard statements from your document</p>
              <p className="text-[15px] text-muted">Shown to buyers as written in your document.</p>
              <ul className="mt-2 space-y-2">
                {f.hazards?.map((h, i) => (
                  <li key={i} className="text-base text-ink">
                    {h.code && <strong>{h.code} </strong>}
                    {h.text}
                    <EvidenceQuote evidence={h.evidence} page={h.page} onShowPage={onShowPage} />
                  </li>
                ))}
              </ul>
            </div>
          )}

          <div className="space-y-3 pt-2">
            {props.publishError && (
              <p role="alert" className="rounded-lg bg-red/10 px-4 py-3 text-base font-medium text-red">
                {props.publishError}
              </p>
            )}
            <button
              type="submit"
              disabled={props.publishing}
              className="flex min-h-14 w-full items-center justify-center rounded-lg bg-orange px-6 text-xl font-semibold text-white hover:bg-orange-dark disabled:cursor-not-allowed disabled:opacity-60"
            >
              {props.publishing ? "Publishing…" : "Confirm & publish"}
            </button>
            <p className="text-center text-[15px] text-muted">You can edit this later.</p>
            <button type="button" onClick={props.onStartOver} className="mx-auto block min-h-11 text-base font-medium text-blue underline">
              Upload a different PDF
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

// ---------- Step ③ ----------

function SuccessStep({
  published,
  supplier,
  line,
  onAgain,
}: {
  published: ListingOut | RequirementOut;
  supplier: boolean;
  line: string;
  onAgain: () => void;
}) {
  const price = "price_per_t" in published ? published.price_per_t : published.max_delivered_price_per_t;
  return (
    <div className="mt-8 rounded-2xl border-2 border-green/40 bg-white p-8 text-center shadow-sm">
      <p className="text-5xl" aria-hidden>
        ✅
      </p>
      <h2 className="mt-3 text-3xl font-bold text-green">Published ✓</h2>
      <p className="mt-2 flex items-center justify-center gap-2 text-xl text-ink">
        <span className="inline-block h-4 w-4 animate-spin rounded-full border-2 border-blue border-t-transparent" aria-hidden />
        Finding matches…
      </p>
      <p className="mt-2 text-base text-muted">{line}</p>

      <dl className="mx-auto mt-6 max-w-md space-y-1 rounded-xl bg-page p-4 text-left text-base">
        <div className="flex justify-between gap-4">
          <dt className="text-muted">Material</dt>
          <dd className="font-semibold text-ink">{published.material_name}</dd>
        </div>
        {published.quantity_tpm !== null && (
          <div className="flex justify-between gap-4">
            <dt className="text-muted">Quantity</dt>
            <dd className="font-semibold text-ink">{formatNumber(published.quantity_tpm)} t/month</dd>
          </div>
        )}
        {price !== null && (
          <div className="flex justify-between gap-4">
            <dt className="text-muted">{supplier ? "Your price" : "Max delivered price"}</dt>
            <dd className="font-semibold text-ink">{formatRupees(price)} per tonne</dd>
          </div>
        )}
        {"duration_months" in published && published.duration_months !== null && (
          <div className="flex justify-between gap-4">
            <dt className="text-muted">Duration</dt>
            <dd className="font-semibold text-ink">{published.duration_months} months</dd>
          </div>
        )}
      </dl>

      <Link
        href="/dashboard"
        className="mt-8 inline-flex min-h-14 items-center justify-center rounded-lg bg-orange px-10 text-xl font-semibold text-white hover:bg-orange-dark"
      >
        Go to my dashboard
      </Link>
      <p className="mt-4">
        <button type="button" onClick={onAgain} className="min-h-11 text-base font-medium text-blue underline">
          Upload another PDF
        </button>
      </p>
    </div>
  );
}
