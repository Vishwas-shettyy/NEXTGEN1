"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";

import { useToast } from "@/components/Toast";
import { useAuth } from "@/lib/auth";

export default function TopBar() {
  const { user, logout } = useAuth();
  const router = useRouter();
  const toast = useToast();

  async function onLogout() {
    await logout();
    toast("Logged out ✓", "info");
    router.push("/login");
  }

  return (
    <header className="bg-navy text-white">
      <div className="mx-auto flex min-h-16 max-w-6xl flex-wrap items-center justify-between gap-3 px-4 py-2">
        <Link href={user ? "/dashboard" : "/"} className="text-xl font-bold tracking-tight">
          Symbio<span className="text-orange">Match</span>
        </Link>
        <nav className="flex flex-wrap items-center gap-2 text-base">
          {user && (
            <>
              <Link href="/dashboard" className="rounded-md px-3 py-2 hover:bg-white/10">
                Dashboard
              </Link>
              <Link href="/map" className="rounded-md px-3 py-2 hover:bg-white/10">
                Map
              </Link>
              <span className="hidden px-2 text-white/80 sm:inline" title={`Logged in as ${user.username}`}>
                {user.company.name}
              </span>
              <button
                type="button"
                onClick={onLogout}
                className="min-h-11 rounded-md border border-white/40 px-4 font-medium hover:bg-white/10"
              >
                Log out
              </button>
            </>
          )}
          {user === null && (
            <>
              <Link href="/login" className="rounded-md px-3 py-2 hover:bg-white/10">
                Log in
              </Link>
              <Link
                href="/signup"
                className="flex min-h-11 items-center rounded-md bg-orange px-4 font-semibold hover:bg-orange-dark"
              >
                Create account
              </Link>
            </>
          )}
        </nav>
      </div>
    </header>
  );
}
