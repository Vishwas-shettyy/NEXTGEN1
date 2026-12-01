/**
 * The exact line a value came from, in small grey text, with its page (RULES.md §3 "Show the source").
 * Clicking it opens that page in the PDF preview.
 */
export default function EvidenceQuote({
  evidence,
  page,
  onShowPage,
}: {
  evidence: string;
  page: number | null;
  onShowPage?: (page: number) => void;
}) {
  const text = (
    <>
      <span aria-hidden>📄 </span>“{evidence}”{page !== null && <span className="whitespace-nowrap"> · page {page}</span>}
    </>
  );
  if (page === null || !onShowPage) {
    return <p className="mt-1 text-[15px] italic text-slate-500">{text}</p>;
  }
  return (
    <button
      type="button"
      onClick={() => onShowPage(page)}
      title="Show this page in the document"
      className="mt-1 block text-left text-[15px] italic text-slate-500 underline decoration-dotted underline-offset-2 hover:text-blue"
    >
      {text}
    </button>
  );
}
