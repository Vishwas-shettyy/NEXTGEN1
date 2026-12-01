"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { inputClass, labelClass, primaryButtonClass } from "@/components/form";
import PasswordInput from "@/components/PasswordInput";
import { useToast } from "@/components/Toast";
import { api, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { LoginIn, UserOut } from "@/types/api";

export default function LoginPage() {
  const router = useRouter();
  const { setUser } = useAuth();
  const toast = useToast();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const body: LoginIn = { username, password };
      const user = await api<UserOut>("/auth/login", { method: "POST", body: JSON.stringify(body) });
      setUser(user);
      toast(`Welcome, ${user.company.name} ✓`);
      router.push("/dashboard");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Something went wrong. Please try again.");
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto w-full max-w-md px-4 py-12">
      <h1 className="text-3xl font-bold text-navy">Log in</h1>
      <form onSubmit={onSubmit} className="mt-8 space-y-5 rounded-xl bg-white p-6 shadow-sm">
        <div>
          <label htmlFor="username" className={labelClass}>
            Username
          </label>
          <input
            id="username"
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            autoComplete="username"
            autoCapitalize="none"
            required
            className={inputClass}
          />
        </div>
        <div>
          <label htmlFor="password" className={labelClass}>
            Password
          </label>
          <PasswordInput id="password" value={password} onChange={setPassword} autoComplete="current-password" />
        </div>
        {error && (
          <p role="alert" className="rounded-lg bg-red/10 px-4 py-3 text-base font-medium text-red">
            {error}
          </p>
        )}
        <button type="submit" disabled={busy} className={primaryButtonClass}>
          {busy ? "Logging in…" : "Log in"}
        </button>
      </form>
      <p className="mt-6 text-base text-muted">
        New here?{" "}
        <Link href="/signup" className="font-medium text-blue underline">
          Create an account
        </Link>
      </p>
    </div>
  );
}
