import Link from "next/link";

/** Placeholder for pages that are scheduled in a later phase (PROMPTS.md). */
export default function ComingSoon({ title, phase }: { title: string; phase: string }) {
  return (
    <div className="mx-auto w-full max-w-3xl px-4 py-12">
      <h1 className="text-3xl font-bold text-navy">{title}</h1>
      <p className="mt-3 text-lg text-muted">This page is coming soon ({phase}).</p>
      <Link href="/dashboard" className="mt-6 inline-block text-base font-medium text-blue underline">
        ← Back to dashboard
      </Link>
    </div>
  );
}
