import Link from "next/link";
import { redirect } from "next/navigation";
import { io } from "next/cache";
import { Suspense } from "react";

import { createClient } from "@/lib/supabase/server";
import { SignupForm } from "./signup-form";

export default function SignupPage() {
  return (
    <Suspense fallback={<AuthPageLoading />}>
      <SignupContent />
    </Suspense>
  );
}

async function SignupContent() {
  await io();

  const supabase = await createClient();
  const { data: { user } } = await supabase.auth.getUser();

  if (user) {
    redirect("/dashboard");
  }

  return (
    <main className="flex min-h-screen items-center justify-center bg-zinc-50 px-6 py-12 text-zinc-950">
      <section className="w-full max-w-md rounded-2xl border border-zinc-200 bg-white p-8 shadow-sm">
        <Link href="/" className="text-sm font-semibold text-emerald-700">
          Can I Afford?
        </Link>
        <h1 className="mt-6 text-3xl font-semibold tracking-tight">Create your account</h1>
        <p className="mt-2 text-sm text-zinc-600">Use your email to get started.</p>
        <SignupForm />
        <p className="mt-6 text-sm text-zinc-600">
          Already registered?{" "}
          <Link className="font-medium text-emerald-700 hover:underline" href="/login">
            Log in
          </Link>
        </p>
      </section>
    </main>
  );
}

function AuthPageLoading() {
  return (
    <main className="flex min-h-screen items-center justify-center bg-zinc-50 px-6 py-12 text-zinc-950">
      <p className="text-sm text-zinc-600">Loading sign up…</p>
    </main>
  );
}
