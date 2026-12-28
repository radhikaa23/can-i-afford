"use client";

import { useSyncExternalStore } from "react";
import { CircleHelp, LogOut, Shield, SlidersHorizontal } from "lucide-react";

import { LogoutButton } from "@/app/dashboard/logout-button";
import { Card, Notice, PageTitle } from "@/components/ui";

export function SettingsView({ email }: { email: string }) {
  const emailAlerts = useSyncExternalStore(subscribePreference, () => readPreference("finance-preference-email-alerts"), () => true);
  const inAppAlerts = useSyncExternalStore(subscribePreference, () => readPreference("finance-preference-in-app-alerts"), () => true);
  function updateEmail(value: boolean) { writePreference("finance-preference-email-alerts", value); }
  function updateInApp(value: boolean) { writePreference("finance-preference-in-app-alerts", value); }
  return <>
    <PageTitle title="Settings" description="Manage account preferences and notification display." />
    <Notice>Notification preferences are currently saved in this browser. Server-side notification delivery preferences are not available yet.</Notice>
    <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_300px]">
      <div className="space-y-4">
        <Card><div className="mb-4 flex items-center gap-2"><SlidersHorizontal size={15} className="text-[#718093]" /><h2 className="text-[13px] font-bold">Notification preferences</h2></div><div className="divide-y divide-[#edf0f3]"><PreferenceRow label="Email notifications" detail="Preference only; email delivery is not configured." checked={emailAlerts} onChange={updateEmail} /><PreferenceRow label="In-app notifications" detail="Show persisted alerts in the Alerts page." checked={inAppAlerts} onChange={updateInApp} /></div></Card>
        <Card><div className="mb-3 flex items-center gap-2"><Shield size={15} className="text-[#718093]" /><h2 className="text-[13px] font-bold">Account security</h2></div><p className="text-[10px] leading-5 text-[#7c8998]">Sign-in and password security are managed by Supabase Authentication. Your email is <span className="font-semibold text-[#566477]">{email}</span>.</p></Card>
        <Card><div className="mb-3 flex items-center gap-2"><CircleHelp size={15} className="text-[#718093]" /><h2 className="text-[13px] font-bold">About this workspace</h2></div><p className="text-[10px] leading-5 text-[#7c8998]">Can I Afford? keeps financial records behind authenticated APIs and database ownership checks.</p></Card>
      </div>
      <Card className="h-fit border-[#f0e4e1] bg-[#fffaf9]"><div className="flex items-center gap-2"><LogOut size={15} className="text-[#b66c62]" /><h2 className="text-[13px] font-bold">Sign out</h2></div><p className="mt-2 text-[10px] leading-5 text-[#867d7b]">End your authenticated session on this device.</p><div className="mt-4"><LogoutButton /></div></Card>
    </div>
  </>;
}

function PreferenceRow({ label, detail, checked, onChange }: { label: string; detail: string; checked: boolean; onChange: (value: boolean) => void }) {
  return <label className="flex cursor-pointer items-center justify-between gap-4 py-3.5"><span><span className="block text-[11px] font-semibold">{label}</span><span className="mt-1 block text-[9px] text-[#8c97a4]">{detail}</span></span><input type="checkbox" checked={checked} onChange={(event) => onChange(event.target.checked)} className="size-4 accent-[#19795f]" /></label>;
}

function readPreference(key: string) {
  return typeof window === "undefined" || localStorage.getItem(key) !== "false";
}

function subscribePreference(callback: () => void) {
  window.addEventListener("storage", callback);
  window.addEventListener("finance-preferences", callback);
  return () => { window.removeEventListener("storage", callback); window.removeEventListener("finance-preferences", callback); };
}

function writePreference(key: string, value: boolean) {
  localStorage.setItem(key, String(value));
  window.dispatchEvent(new Event("finance-preferences"));
}

