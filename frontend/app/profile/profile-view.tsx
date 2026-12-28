"use client";

import { useEffect, useState, type FormEvent } from "react";
import { CircleUserRound, Save, ShieldCheck } from "lucide-react";

import { Card, Field, inputClass, Notice, PageTitle } from "@/components/ui";
import { apiRequest } from "@/lib/api";
import type { Profile } from "@/lib/finance-types";

export function ProfileView({ email }: { email: string }) {
  const [form, setForm] = useState({ name: "", monthly_income: "0", currency: "INR" });
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState<{ text: string; kind: "info" | "error" | "success" } | null>(null);
  useEffect(() => { let live = true; apiRequest<Profile>("/api/profile").then((profile) => { if (live) setForm({ name: profile.name ?? "", monthly_income: String(profile.monthly_income ?? 0), currency: (profile.currency ?? "INR").toUpperCase() }); }).catch((error: unknown) => { if (live) setNotice({ text: error instanceof Error && "status" in error && error.status === 404 ? "Your financial profile hasn’t been created yet. Save this form to create it." : error instanceof Error ? error.message : "Could not load profile.", kind: error instanceof Error && "status" in error && error.status === 404 ? "info" : "error" }); }).finally(() => { if (live) setLoading(false); }); return () => { live = false; }; }, []);
  async function save(event: FormEvent<HTMLFormElement>) { event.preventDefault(); setSaving(true); setNotice(null); try { const profile = await apiRequest<Profile>("/api/profile", { method: "PUT", body: JSON.stringify({ name: form.name.trim() || null, monthly_income: Number(form.monthly_income), currency: form.currency.toUpperCase() }) }); setForm({ name: profile.name ?? "", monthly_income: String(profile.monthly_income ?? 0), currency: (profile.currency ?? "INR").toUpperCase() }); setNotice({ text: "Financial profile saved.", kind: "success" }); } catch (error) { setNotice({ text: error instanceof Error ? error.message : "Could not save profile.", kind: "error" }); } finally { setSaving(false); } }
  return <>
    <PageTitle title="Your profile" description="Set the financial details used by your dashboard and future assistant context." />
    {notice && <Notice kind={notice.kind}>{notice.text}</Notice>}
    <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_300px]">
      <Card><div className="mb-5 flex items-center gap-3"><span className="grid size-10 place-items-center rounded-xl bg-[#eff4f1] text-[#397b64]"><CircleUserRound size={19} /></span><div><h2 className="text-[14px] font-bold">Financial profile</h2><p className="mt-0.5 text-[10px] text-[#8994a2]">Your financial profile is separate from your login.</p></div></div><form onSubmit={save} className="max-w-[620px] space-y-4"><Field label="Name"><input className={inputClass} maxLength={255} value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} placeholder="Your name" /></Field><Field label="Email address"><input className={`${inputClass} bg-[#f7f9fa] text-[#84909d]`} value={email} readOnly /></Field><div className="grid gap-4 sm:grid-cols-2"><Field label="Monthly income"><input className={inputClass} type="number" min="0" step="0.01" required value={form.monthly_income} onChange={(event) => setForm({ ...form, monthly_income: event.target.value })} /></Field><Field label="Currency"><select className={inputClass} value={form.currency} onChange={(event) => setForm({ ...form, currency: event.target.value })}><option value="INR">INR — Indian Rupee</option><option value="USD">USD — US Dollar</option><option value="EUR">EUR — Euro</option><option value="GBP">GBP — British Pound</option><option value="CAD">CAD — Canadian Dollar</option><option value="AUD">AUD — Australian Dollar</option></select></Field></div><button disabled={saving || loading} className="inline-flex items-center gap-2 rounded-xl bg-[#19795f] px-4 py-2.5 text-[11px] font-semibold text-white disabled:opacity-60"><Save size={14} />{saving ? "Saving…" : "Save profile"}</button></form></Card>
      <Card className="h-fit border-[#dcebe4] bg-[#f7fbf8]"><ShieldCheck size={18} className="text-[#397b64]" /><h2 className="mt-3 text-[12px] font-bold">Private by design</h2><p className="mt-1.5 text-[10px] leading-5 text-[#75877d]">Your profile is stored against your authenticated account. The server determines ownership; this form never sends a user ID.</p></Card>
    </div>
  </>;
}

