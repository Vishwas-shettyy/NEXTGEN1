"use client";

import { useEffect, useRef, useState, type DragEvent } from "react";

const MAX_BYTES = 15 * 1024 * 1024;

/** Step ①: a big drag-and-drop zone plus a "Choose file" button (RULES.md §1.6). */
export default function DropZone({
  hint,
  busy,
  error,
  onFile,
}: {
  hint: string;
  busy: boolean;
  error: string | null;
  onFile: (file: File) => void;
}) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [localError, setLocalError] = useState<string | null>(null);

  function pick(file: File | undefined) {
    if (!file || busy) return;
    if (file.type !== "application/pdf" && !file.name.toLowerCase().endsWith(".pdf")) {
      setLocalError("That file is not a PDF. Please choose a PDF file.");
      return;
    }
    if (file.size > MAX_BYTES) {
      setLocalError("This PDF is larger than 15 MB. Please choose a smaller file.");
      return;
    }
    setLocalError(null);
    onFile(file);
  }

  function onDrop(e: DragEvent) {
    e.preventDefault();
    setDragging(false);
    pick(e.dataTransfer.files[0]);
  }

  if (busy) return <Reading />;

  const shownError = localError ?? error;
  return (
    <div>
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        onClick={() => inputRef.current?.click()}
        className={`flex min-h-72 cursor-pointer flex-col items-center justify-center rounded-2xl border-4 border-dashed p-8 text-center transition-colors ${
          dragging ? "border-orange bg-orange/5" : "border-slate-300 bg-white hover:border-blue"
        }`}
      >
        <span className="text-6xl" aria-hidden>
          📄
        </span>
        <p className="mt-4 text-2xl font-semibold text-ink">Drop your PDF here</p>
        <p className="mt-1 text-base text-muted">{hint}</p>
        <p className="my-3 text-base text-muted">or</p>
        <button
          type="button"
          onClick={(e) => {
            e.stopPropagation();
            inputRef.current?.click();
          }}
          className="min-h-12 rounded-lg bg-orange px-8 text-lg font-semibold text-white hover:bg-orange-dark"
        >
          Choose file
        </button>
        <p className="mt-4 text-[15px] text-slate-500">PDF only, up to 15 MB</p>
        <input
          ref={inputRef}
          type="file"
          accept="application/pdf,.pdf"
          className="hidden"
          onChange={(e) => {
            pick(e.target.files?.[0]);
            e.target.value = ""; // allow choosing the same file again after an error
          }}
        />
      </div>
      {shownError && (
        <p role="alert" className="mt-4 rounded-lg bg-red/10 px-4 py-3 text-base font-medium text-red">
          {shownError}
        </p>
      )}
    </div>
  );
}

/** Mounted only while reading, so the seconds counter starts at 0 each time. */
function Reading() {
  const [seconds, setSeconds] = useState(0);
  useEffect(() => {
    const t = setInterval(() => setSeconds((s) => s + 1), 1000);
    return () => clearInterval(t);
  }, []);
  return (
    <div className="flex min-h-72 flex-col items-center justify-center rounded-2xl border-2 border-blue/40 bg-white p-8 text-center" role="status">
      <div className="h-3 w-full max-w-md overflow-hidden rounded-full bg-slate-200">
        <div className="h-full w-1/3 animate-[slide_1.4s_ease-in-out_infinite] rounded-full bg-blue" />
      </div>
      <p className="mt-6 text-xl font-semibold text-ink">Reading your document…</p>
      <p className="mt-2 text-base text-muted">
        This usually takes 5–15 seconds. Please keep this page open. ({seconds}s)
      </p>
    </div>
  );
}
