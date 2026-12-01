import Link from "next/link";

export default function Home() {
  return (
    <div className="mx-auto flex w-full max-w-3xl flex-1 flex-col justify-center px-4 py-16">
      <h1 className="text-4xl font-bold text-navy">Turn your by-products into income.</h1>
      <p className="mt-4 text-lg text-muted">
        Upload a PDF of your by-product or your material need. We read it, find matching companies nearby, and
        help you agree a deal.
      </p>
      <div className="mt-8 flex flex-wrap items-center gap-4">
        <Link
          href="/signup"
          className="flex min-h-12 items-center rounded-lg bg-orange px-6 text-lg font-semibold text-white hover:bg-orange-dark"
        >
          Create an account
        </Link>
        <Link href="/login" className="text-base font-medium text-blue underline">
          I already have an account
        </Link>
      </div>
    </div>
  );
}
