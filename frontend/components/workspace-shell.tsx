import Link from "next/link";
import type { ReactNode } from "react";
import {
  Bell,
  Bot,
  CircleDollarSign,
  Goal,
  LayoutDashboard,
  Settings,
  WalletCards,
  UserRound,
} from "lucide-react";

import { LogoutButton } from "@/app/dashboard/logout-button";

const navigation = [
  { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { href: "/assistant", label: "AI assistant", icon: Bot },
  { href: "/expenses", label: "Expenses", icon: CircleDollarSign },
  { href: "/goals", label: "Savings goals", icon: Goal },
  { href: "/budgets", label: "Budgets", icon: WalletCards },
  { href: "/alerts", label: "Alerts", icon: Bell },
  { href: "/profile", label: "Profile", icon: UserRound },
  { href: "/settings", label: "Settings", icon: Settings },
];

export function WorkspaceShell({
  children,
  email,
  active,
  eyebrow,
}: {
  children: ReactNode;
  email: string;
  active: string;
  eyebrow?: string;
}) {
  return (
    <main className="min-h-screen bg-[#f5f7f9] text-[#1d2938] lg:flex">
      <aside className="flex w-full shrink-0 flex-col border-b border-[#e5eaf0] bg-white lg:min-h-screen lg:w-[242px] lg:border-b-0 lg:border-r">
        <Link href="/dashboard" className="flex items-center gap-3 px-5 py-5">
          <span className="grid size-10 place-items-center rounded-[14px] bg-[#19795f] text-white"><WalletCards size={20} /></span>
          <span><span className="block text-[15px] font-bold tracking-tight">Can I Afford?</span><span className="mt-0.5 block text-[10px] font-semibold uppercase tracking-[.13em] text-[#929baa]">Money workspace</span></span>
        </Link>
        <nav aria-label="Main navigation" className="grid grid-cols-4 gap-1 px-3 pb-3 sm:grid-cols-8 lg:grid-cols-1 lg:pb-0">
          {navigation.map(({ href, label, icon: Icon }) => {
            const selected = active === href;
            return <Link key={href} href={href} aria-current={selected ? "page" : undefined} className={`flex min-w-0 flex-col items-center gap-1 rounded-xl px-2 py-2.5 text-center text-[10px] font-medium transition sm:flex-row sm:gap-2.5 sm:px-3 sm:text-left sm:text-[11px] lg:py-2.5 ${selected ? "bg-[#eaf5f0] text-[#176b53]" : "text-[#758194] hover:bg-[#f5f7f9] hover:text-[#263448]"}`}>
              <Icon size={16} strokeWidth={selected ? 2.3 : 1.9} /><span className="truncate">{label}</span>
            </Link>;
          })}
        </nav>
        <div className="mt-auto hidden p-4 lg:block">
          <div className="mb-3 rounded-xl border border-[#e8edf1] bg-[#fafcfc] p-3 text-[10px] leading-5 text-[#748293]">Your financial data is private to your account.</div>
          <div className="flex items-center gap-2.5 rounded-xl px-1 py-2">
            <span className="grid size-8 shrink-0 place-items-center rounded-full bg-[#e8eee9] text-[11px] font-bold text-[#4c695c]">{email.slice(0, 1).toUpperCase()}</span>
            <span className="min-w-0 flex-1"><span className="block truncate text-[10px] font-semibold">{email}</span><span className="block text-[9px] text-[#929baa]">Personal account</span></span>
            <LogoutButton />
          </div>
        </div>
      </aside>
      <section className="min-w-0 flex-1">
        <header className="flex min-h-[64px] items-center justify-between border-b border-[#e6ebf0] bg-white/85 px-4 sm:px-7">
          <div><p className="text-[10px] text-[#9aa4b1]">Can I Afford? / <span className="font-semibold text-[#526174]">{eyebrow ?? active.replace("/", "").replaceAll("-", " ")}</span></p><p className="mt-1 text-[12px] font-semibold">Your personal finance workspace</p></div>
          <span className="hidden max-w-[230px] truncate text-[11px] text-[#718093] sm:block">{email}</span>
        </header>
        <div className="mx-auto max-w-[1240px] px-4 py-6 sm:px-7 sm:py-8">{children}</div>
      </section>
    </main>
  );
}

