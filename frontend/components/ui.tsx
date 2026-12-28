import type { ReactNode } from "react";

export function PageTitle({ title, description, action }: { title: string; description: string; action?: ReactNode }) {
  return <div className="mb-6 flex flex-wrap items-end justify-between gap-4"><div><h1 className="text-[26px] font-bold tracking-[-.04em] text-[#1d2938]">{title}</h1><p className="mt-1.5 text-[12px] text-[#7c8999]">{description}</p></div>{action}</div>;
}

export function Card({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <section className={`rounded-2xl border border-[#e6ebf0] bg-white p-4 shadow-[0_2px_10px_rgba(25,40,65,.025)] sm:p-5 ${className}`}>{children}</section>;
}

export function Notice({ children, kind = "info" }: { children: ReactNode; kind?: "info" | "error" | "success" }) {
  const color = kind === "error" ? "border-rose-200 bg-rose-50 text-rose-700" : kind === "success" ? "border-emerald-200 bg-emerald-50 text-emerald-700" : "border-blue-100 bg-blue-50 text-blue-800";
  return <div role="status" className={`mb-4 rounded-xl border px-3.5 py-3 text-[11px] ${color}`}>{children}</div>;
}

export function Field({ label, children, className = "" }: { label: string; children: ReactNode; className?: string }) {
  return <label className={`block ${className}`}><span className="mb-1.5 block text-[11px] font-semibold text-[#586678]">{label}</span>{children}</label>;
}

export const inputClass = "w-full rounded-xl border border-[#dfe5eb] bg-white px-3 py-2.5 text-[12px] text-[#263448] outline-none transition placeholder:text-[#a0aab5] focus:border-[#69a892] focus:ring-2 focus:ring-[#19795f]/10";

export function EmptyState({ title, detail }: { title: string; detail: string }) {
  return <div className="rounded-xl border border-dashed border-[#dce3e9] bg-[#fbfcfd] px-5 py-9 text-center"><p className="text-[13px] font-semibold text-[#4c596a]">{title}</p><p className="mx-auto mt-1.5 max-w-md text-[11px] leading-5 text-[#8691a0]">{detail}</p></div>;
}

