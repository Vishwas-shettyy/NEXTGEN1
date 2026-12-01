"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";

import { inputClass, labelClass, primaryButtonClass } from "@/components/form";
import PasswordInput from "@/components/PasswordInput";
import { useToast } from "@/components/Toast";
import { api, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { BeltOut, Role, SignupIn, UserOut } from "@/types/api";

// MapLibre needs the browser (window/WebGL), so never render it on the server.
const LocationPicker = dynamic(() => import("@/components/LocationPicker"), {
  ssr: false,
  loading: () => <div className="h-72 w-full animate-pulse rounded-lg bg-slate-200" />,
});

const PICK_ON_MAP = "__map__";
const INDIA_CENTER = { lat: 20.6, lon: 78.9 };

const ROLE_CARDS: { role: Role; title: string; hint: string; icon: string }[] = [
  { role: "supplier", title: "I want to sell a by-product", hint: "Fly ash, scrap, residues…", icon: "📦" },
  { role: "buyer", title: "I want to buy material", hint: "Find by-products near you", icon: "🏭" },
];

export default function SignupPage() {
  const router = useRouter();
  const { setUser } = useAuth();
  const toast = useToast();

  const [claimMode, setClaimMode] = useState(false);
  const [facilityCode, setFacilityCode] = useState("");
  const [role, setRole] = useState<Role | null>(null);
  const [companyName, setCompanyName] = useState("");
  const [belts, setBelts] = useState<BeltOut[]>([]);
  const [locationChoice, setLocationChoice] = useState("");
  const [point, setPoint] = useState<{ lat: number; lon: number } | null>(null);
  const [contactPerson, setContactPerson] = useState("");
  const [phone, setPhone] = useState("");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [acceptedTerms, setAcceptedTerms] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api<BeltOut[]>("/auth/belts")
      .then(setBelts)
      .catch(() => setBelts([])); // the dropdown still offers "Pick on map"
  }, []);

  function onLocationChoice(choice: string) {
    setLocationChoice(choice);
    const belt = belts.find((b) => b.name === choice);
    setPoint(belt ? { lat: belt.lat, lon: belt.lon } : null);
  }

  function clientCheck(): string | null {
    if (claimMode) return facilityCode.trim() ? null : "Please enter your facility code.";
    if (!role) return "Please choose: sell a by-product or buy material.";
    if (!companyName.trim()) return "Please enter your company name.";
    if (!point) return "Please choose your location, or click your site on the map.";
    return null;
  }

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    const problem = clientCheck();
    if (problem) {
      setError(problem);
      return;
    }
    if (!acceptedTerms) {
      setError("Please accept the Terms and the 1% platform fee to continue.");
      return;
    }
    const base = {
      username: username.trim().toLowerCase(),
      password,
      accepted_terms: acceptedTerms,
      contact_person: contactPerson.trim() || null,
      phone: phone.trim() || null,
    };
    const body: SignupIn = claimMode
      ? { ...base, facility_code: facilityCode.trim() }
      : {
          ...base,
          role,
          company_name: companyName.trim(),
          lat: point?.lat,
          lon: point?.lon,
          industrial_belt: locationChoice && locationChoice !== PICK_ON_MAP ? locationChoice : null,
        };
    setBusy(true);
    try {
      const user = await api<UserOut>("/auth/signup", { method: "POST", body: JSON.stringify(body) });
      setUser(user);
      toast("Account created ✓");
      router.push("/dashboard");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Something went wrong. Please try again.");
      setBusy(false);
    }
  }

  const mapCenter = belts[0] ? { lat: belts[0].lat, lon: belts[0].lon } : INDIA_CENTER;

  return (
    <div className="mx-auto w-full max-w-2xl px-4 py-10">
      <h1 className="text-3xl font-bold text-navy">Create your account</h1>
      <p className="mt-2 text-base text-muted">
        Already have one?{" "}
        <Link href="/login" className="font-medium text-blue underline">
          Log in
        </Link>
      </p>

      <form onSubmit={onSubmit} className="mt-8 space-y-8" noValidate>
        {claimMode ? (
          <section className="rounded-xl bg-white p-6 shadow-sm">
            <label htmlFor="facility" className={labelClass}>
              Your facility code
            </label>
            <input
              id="facility"
              value={facilityCode}
              onChange={(e) => setFacilityCode(e.target.value)}
              placeholder="e.g. FAC-08"
              className={inputClass}
            />
            <p className="mt-2 text-base text-muted">Your company name and location are already on SymbioMatch.</p>
            <button type="button" onClick={() => setClaimMode(false)} className="mt-3 text-base text-blue underline">
              My company is not listed yet
            </button>
          </section>
        ) : (
          <>
            <section>
              <h2 className="text-lg font-semibold text-ink">1. What do you want to do?</h2>
              <div className="mt-3 grid gap-4 sm:grid-cols-2" role="radiogroup" aria-label="What do you want to do?">
                {ROLE_CARDS.map((card) => {
                  const selected = role === card.role;
                  return (
                    <button
                      key={card.role}
                      type="button"
                      role="radio"
                      aria-checked={selected}
                      onClick={() => setRole(card.role)}
                      className={`rounded-xl border-2 bg-white p-5 text-left shadow-sm transition ${
                        selected ? "border-orange ring-2 ring-orange/30" : "border-slate-200 hover:border-slate-400"
                      }`}
                    >
                      <span className="text-3xl" aria-hidden>
                        {card.icon}
                      </span>
                      <span className="mt-2 block text-lg font-semibold text-ink">{card.title}</span>
                      <span className="mt-1 block text-base text-muted">{card.hint}</span>
                    </button>
                  );
                })}
              </div>
              <button type="button" onClick={() => setClaimMode(true)} className="mt-3 text-base text-blue underline">
                Is your company already on SymbioMatch? Use your facility code
              </button>
            </section>

            <section className="space-y-5 rounded-xl bg-white p-6 shadow-sm">
              <h2 className="text-lg font-semibold text-ink">2. Your company</h2>
              <div>
                <label htmlFor="company" className={labelClass}>
                  Company name
                </label>
                <input
                  id="company"
                  value={companyName}
                  onChange={(e) => setCompanyName(e.target.value)}
                  autoComplete="organization"
                  className={inputClass}
                />
              </div>
              <div>
                <label htmlFor="location" className={labelClass}>
                  Location
                </label>
                <select
                  id="location"
                  value={locationChoice}
                  onChange={(e) => onLocationChoice(e.target.value)}
                  className={inputClass}
                >
                  <option value="" disabled>
                    Choose your industrial area…
                  </option>
                  {belts.map((b) => (
                    <option key={b.name} value={b.name}>
                      {b.name}
                    </option>
                  ))}
                  <option value={PICK_ON_MAP}>📍 Pick on map</option>
                </select>
                {locationChoice === PICK_ON_MAP && (
                  <div className="mt-3">
                    <p className="mb-2 text-base text-muted">Click your site on the map.</p>
                    <LocationPicker value={point} onChange={setPoint} initialCenter={mapCenter} initialZoom={belts[0] ? 9 : 4} />
                  </div>
                )}
                {point && (
                  <p className="mt-2 text-base text-green">
                    ✓ Location set ({point.lat.toFixed(4)}, {point.lon.toFixed(4)})
                  </p>
                )}
              </div>
            </section>
          </>
        )}

        <section className="space-y-5 rounded-xl bg-white p-6 shadow-sm">
          <h2 className="text-lg font-semibold text-ink">{claimMode ? "Contact" : "3. Contact"}</h2>
          <div className="grid gap-5 sm:grid-cols-2">
            <div>
              <label htmlFor="contact" className={labelClass}>
                Contact person
              </label>
              <input
                id="contact"
                value={contactPerson}
                onChange={(e) => setContactPerson(e.target.value)}
                autoComplete="name"
                className={inputClass}
              />
            </div>
            <div>
              <label htmlFor="phone" className={labelClass}>
                Phone
              </label>
              <input
                id="phone"
                type="tel"
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
                autoComplete="tel"
                placeholder="+91 98450 00000"
                className={inputClass}
              />
            </div>
          </div>
        </section>

        <section className="space-y-5 rounded-xl bg-white p-6 shadow-sm">
          <h2 className="text-lg font-semibold text-ink">{claimMode ? "Log-in details" : "4. Log-in details"}</h2>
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
              className={inputClass}
            />
            <p className="mt-1 text-base text-muted">3–40 characters: small letters, numbers, dot, dash or underscore.</p>
          </div>
          <div>
            <label htmlFor="password" className={labelClass}>
              Password
            </label>
            <PasswordInput id="password" value={password} onChange={setPassword} autoComplete="new-password" minLength={8} />
            <p className="mt-1 text-base text-muted">At least 8 characters.</p>
          </div>
        </section>

        <label className="flex cursor-pointer items-start gap-3 text-base text-ink">
          <input
            type="checkbox"
            checked={acceptedTerms}
            onChange={(e) => setAcceptedTerms(e.target.checked)}
            className="mt-1 h-5 w-5 accent-orange"
          />
          <span>
            I accept the{" "}
            <Link href="/terms" target="_blank" className="font-medium text-blue underline">
              Terms
            </Link>{" "}
            and the 1% platform fee on confirmed deals
          </span>
        </label>

        {error && (
          <p role="alert" className="rounded-lg bg-red/10 px-4 py-3 text-base font-medium text-red">
            {error}
          </p>
        )}

        <button type="submit" disabled={busy} className={primaryButtonClass}>
          {busy ? "Creating your account…" : "Create account"}
        </button>
      </form>
    </div>
  );
}
