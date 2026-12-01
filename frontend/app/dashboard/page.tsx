"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect } from "react";

import { useAuth } from "@/lib/auth";

const ROLE_TEXT = {
  supplier: "You sell by-products",
  buyer: "You buy material",
  both: "You sell and buy",
} as const;

export default function DashboardPage() {
  const { user } = useAuth();
  const router = useRouter();

  useEffect(() => {
    if (user === null) router.replace("/login");
  }, [user, router]);

  if (!user) {
    return <p className="mx-auto w-full max-w-5xl px-4 py-12 text-lg text-muted">Loading your dashboard…</p>;
  }

  const sells = user.role !== "buyer";
  return (
    <div className="mx-auto w-full max-w-5xl px-4 py-10">
      <h1 className="text-3xl font-bold text-navy">Hi, {user.company.name} 👋</h1>
      <p className="mt-2 text-lg text-muted">
        {ROLE_TEXT[user.role]} · logged in as <strong>{user.username}</strong>
      </p>

      <div className="mt-8 rounded-xl border-2 border-orange/40 bg-white p-6 shadow-sm">
        <p className="text-lg font-semibold text-ink">
          👉 Next step: {sells ? "upload your first by-product PDF" : "upload your material requirement PDF"}
        </p>
        <Link
          href={sells ? "/supplier/upload" : "/buyer/upload"}
          className="mt-4 inline-flex min-h-12 items-center rounded-lg bg-orange px-6 text-lg font-semibold text-white hover:bg-orange-dark"
        >
          {sells ? "+ Upload a by-product PDF" : "+ Upload your requirement PDF"}
        </Link>
      </div>

      <Link href="/map" className="mt-6 inline-block text-base font-medium text-blue underline">
        See all companies on the map
      </Link>
    </div>
  );
}
