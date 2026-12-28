"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Activity, ArrowDownLeft, ArrowRight, ArrowUpRight, Bell, CircleDollarSign, Goal, Plus, RefreshCw, Sparkles, Wallet } from "lucide-react";

import { Card, EmptyState, Notice, PageTitle } from "@/components/ui";
import { apiRequest } from "@/lib/api";
import type { Alert, DashboardSummary, Expense, Profile } from "@/lib/finance-types";

const amount = (value: string | number | null | undefined, currency: string) => new Intl.NumberFormat(undefined, { style: "currency", currency, maximumFractionDigits: 0 }).format(Number(value ?? 0));

export function DashboardView() {
  const [summary, setSummary] = useState<DashboardSummary | null>(null);
  const [profile, setProfile] = useState<Profile | null>(null);
  const [transactions, setTransactions] = useState<Expense[]>([]);
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    const [summaryResult, profileResult, expensesResult, alertsResult] = await Promise.allSettled([
      apiRequest<DashboardSummary>("/api/dashboard/summary"),
      apiRequest<Profile>("/api/profile"),
      apiRequest<Expense[]>("/api/expenses?limit=8"),
      apiRequest<Alert[]>("/alerts?unread_only=true&limit=4"),
    ]);
    if (summaryResult.status === "fulfilled") { setSummary(summaryResult.value); setError(""); }
    else setError(summaryResult.reason instanceof Error ? summaryResult.reason.message : "Could not load your financial summary.");
    if (profileResult.status === "fulfilled") setProfile(profileResult.value);
    if (expensesResult.status === "fulfilled") setTransactions(expensesResult.value);
    if (alertsResult.status === "fulfilled") setAlerts(alertsResult.value);
    setLoading(false);
  }, []);

  // Client-authenticated data is fetched after mount; state changes happen after the network request resolves.
  // eslint-disable-next-line react-hooks/set-state-in-effect
  useEffect(() => { void load(); }, [load]);

  const currency = (profile?.currency || "INR").toUpperCase();
  const monthLabel = summary?.period_start ? new Intl.DateTimeFormat(undefined, { month: "long", year: "numeric" }).format(new Date(`${summary.period_start}T12:00:00`)) : new Intl.DateTimeFormat(undefined, { month: "long", year: "numeric" }).format(new Date());
  const savings = useMemo(() => summary?.goal_progress.reduce((total, goal) => total + Number(goal.current_amount), 0) ?? 0, [summary]);
  const greeting = new Date().getHours() < 12 ? "Good morning" : new Date().getHours() < 18 ? "Good afternoon" : "Good evening";

  return <>
    <PageTitle title={`${greeting}${profile?.name ? `, ${profile.name.split(" ")[0]}` : ""}`} description={`Here’s your financial overview for ${monthLabel}.`} action={<button type="button" onClick={() => void load()} className="inline-flex items-center gap-2 rounded-xl border border-[#dfe5eb] bg-white px-3.5 py-2.5 text-[11px] font-semibold text-[#586678] hover:bg-[#f9fbfc]"><RefreshCw size={14} /> Refresh</button>} />
    {error && <Notice kind="error">{error} Check that the backend is running and your profile is available.</Notice>}
    {!profile && !loading && <Notice>Complete your financial profile to personalize your dashboard. <Link className="font-semibold underline" href="/profile">Set up profile</Link></Notice>}

    <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
      <SummaryCard icon={ArrowDownLeft} label="Monthly income" value={loading ? "Loading…" : amount(summary?.total_income, currency)} caption="Income transactions this month" tone="green" />
      <SummaryCard icon={ArrowUpRight} label="Monthly expenses" value={loading ? "Loading…" : amount(summary?.total_expenses, currency)} caption="Expense transactions this month" tone="rose" />
      <SummaryCard icon={Wallet} label="Available balance" value={loading ? "Loading…" : amount(summary?.balance, currency)} caption="Income minus expenses" tone="blue" />
      <SummaryCard icon={Goal} label="Saved toward goals" value={loading ? "Loading…" : amount(savings, currency)} caption={`${summary?.goal_progress.length ?? 0} tracked savings goals`} tone="violet" />
    </div>

    <div className="mt-5 grid gap-4 xl:grid-cols-[1.35fr_.85fr]">
      <Card>
        <div className="mb-5 flex items-center justify-between"><div><h2 className="text-[14px] font-bold">Budget usage</h2><p className="mt-1 text-[10px] text-[#8b96a4]">Spending by category against your active budgets</p></div><Link href="/budgets" className="text-[10px] font-semibold text-[#19795f]">View budgets <ArrowRight size={12} className="ml-1 inline" /></Link></div>
        {loading ? <LoadingRows /> : !summary?.budget_usage.length ? <EmptyState title="No active budgets yet" detail="Create a category budget to see your spending usage here." /> : <div className="space-y-4">{summary.budget_usage.slice(0, 5).map((budget) => { const used = Math.max(0, Math.min(100, Number(budget.usage_percent))); return <div key={budget.budget_id}><div className="mb-1.5 flex items-center justify-between gap-3"><span className="text-[11px] font-semibold">{budget.category}</span><span className="text-[10px] text-[#8190a0]">{amount(budget.spent_amount, currency)} of {amount(budget.budget_amount, currency)}</span></div><div className="h-2 overflow-hidden rounded-full bg-[#eef1f3]"><div className={`h-full rounded-full ${used >= 100 ? "bg-[#d86c60]" : used >= 80 ? "bg-[#e6a44f]" : "bg-[#4b9b7e]"}`} style={{ width: `${used}%` }} /></div><p className="mt-1 text-right text-[9px] text-[#98a2af]">{Number(budget.usage_percent).toFixed(0)}% used</p></div>; })}</div>}
      </Card>

      <Card>
        <div className="mb-5 flex items-center justify-between"><div><h2 className="text-[14px] font-bold">Savings goals</h2><p className="mt-1 text-[10px] text-[#8b96a4]">Progress toward what matters to you</p></div><Link href="/goals" className="text-[10px] font-semibold text-[#19795f]">All goals <ArrowRight size={12} className="ml-1 inline" /></Link></div>
        {loading ? <LoadingRows /> : !summary?.goal_progress.length ? <EmptyState title="Start with a savings goal" detail="Add a goal and track your progress over time." /> : <div className="space-y-4">{summary.goal_progress.slice(0, 4).map((goal) => { const pct = Math.max(0, Math.min(100, Number(goal.progress_percent))); return <div key={goal.goal_id}><div className="flex items-center justify-between gap-2"><span className="truncate text-[11px] font-semibold">{goal.title}</span><span className="text-[9px] text-[#8390a0]">{pct.toFixed(0)}%</span></div><div className="mt-2 h-2 overflow-hidden rounded-full bg-[#eef1f3]"><div className="h-full rounded-full bg-[#8581c5]" style={{ width: `${pct}%` }} /></div><p className="mt-1.5 text-[9px] text-[#909aa7]">{amount(goal.current_amount, currency)} saved of {amount(goal.target_amount, currency)}</p></div>; })}</div>}
      </Card>
    </div>

    <div className="mt-5 grid gap-4 xl:grid-cols-2">
      <Card><h2 className="text-[13px] font-bold">Income vs. expenses</h2><p className="mt-1 text-[10px] text-[#8b96a4]">This month, based on your backend summary</p><div className="mt-5 space-y-4"><CashFlowBar label="Income" value={Number(summary?.total_income ?? 0)} max={Math.max(Number(summary?.total_income ?? 0), Number(summary?.total_expenses ?? 0), 1)} currency={currency} color="bg-[#4b9b7e]" /><CashFlowBar label="Expenses" value={Number(summary?.total_expenses ?? 0)} max={Math.max(Number(summary?.total_income ?? 0), Number(summary?.total_expenses ?? 0), 1)} currency={currency} color="bg-[#d98b75]" /></div></Card>
      <Card><h2 className="text-[13px] font-bold">Monthly spending trend</h2><p className="mt-1 text-[10px] text-[#8b96a4]">Compare spending across previous months</p><div className="mt-4"><EmptyState title="Historical summary is not available yet" detail="The current dashboard API returns this month’s totals. A backend monthly-history endpoint is needed before this trend can show real data." /></div></Card>
    </div>

    <div className="mt-5 grid gap-4 xl:grid-cols-[1.35fr_.85fr]">
      <Card className="!p-0">
        <div className="flex items-center justify-between border-b border-[#edf0f3] px-4 py-4 sm:px-5"><div><h2 className="text-[14px] font-bold">Recent transactions</h2><p className="mt-1 text-[10px] text-[#8b96a4]">Your latest income and expenses</p></div><Link href="/expenses" className="text-[10px] font-semibold text-[#19795f]">See all <ArrowRight size={12} className="ml-1 inline" /></Link></div>
        {!loading && transactions.length === 0 ? <div className="p-4"><EmptyState title="No transactions yet" detail="Add your first income or expense to start your overview." /></div> : <div className="divide-y divide-[#f0f2f5]">{(loading ? Array.from({ length: 3 }) : transactions.slice(0, 6)).map((item, index) => { const tx = item as Expense | undefined; return <div key={tx?.id ?? index} className="flex items-center gap-3 px-4 py-3 sm:px-5"><span className={`grid size-8 shrink-0 place-items-center rounded-xl ${tx?.transaction_type === "income" ? "bg-[#edf7f1] text-[#388665]" : "bg-[#fff2ef] text-[#c97966]"}`}>{tx?.transaction_type === "income" ? <ArrowDownLeft size={15} /> : <ArrowUpRight size={15} />}</span><div className="min-w-0 flex-1"><p className="truncate text-[11px] font-semibold">{tx?.description || tx?.category || "Loading transaction…"}</p><p className="mt-0.5 text-[9px] text-[#8d98a6]">{tx ? `${tx.category} · ${new Date(`${tx.transaction_date}T12:00:00`).toLocaleDateString()}` : ""}</p></div><span className={`text-[11px] font-bold ${tx?.transaction_type === "income" ? "text-[#348566]" : "text-[#c66f5e]"}`}>{tx ? `${tx.transaction_type === "income" ? "+" : "−"}${amount(tx.amount, currency)}` : ""}</span></div>; })}</div>}
      </Card>
      <div className="space-y-4">
        <Card className="border-[#dcebe4] bg-[#f4faf6]"><div className="flex items-center gap-2"><Sparkles size={16} className="text-[#318167]" /><h2 className="text-[13px] font-bold">AI insights</h2></div><p className="mt-2 text-[10px] leading-5 text-[#73877c]">Insights will show here when the AI workflow sends verified events. The assistant won’t invent financial observations.</p><Link href="/assistant" className="mt-3 inline-flex items-center gap-1 text-[10px] font-semibold text-[#19795f]">Open assistant <ArrowRight size={12} /></Link></Card>
        <Card><div className="mb-3 flex items-center justify-between"><div className="flex items-center gap-2"><Bell size={15} className="text-[#748293]" /><h2 className="text-[13px] font-bold">Unread alerts</h2></div><Link href="/alerts" className="text-[10px] font-semibold text-[#19795f]">All alerts</Link></div>{alerts.length ? <div className="space-y-2">{alerts.slice(0, 3).map((alert) => <div key={alert.id} className="rounded-xl bg-[#f7f9fa] p-3"><p className="text-[10px] font-semibold">{alert.title}</p><p className="mt-1 line-clamp-2 text-[9px] leading-4 text-[#7c8999]">{alert.message}</p></div>)}</div> : <p className="text-[10px] text-[#8c97a4]">You’re all caught up.</p>}</Card>
      </div>
    </div>
    <div className="mt-5 flex flex-wrap gap-2"><Link href="/expenses" className="inline-flex items-center gap-2 rounded-xl bg-[#19795f] px-4 py-2.5 text-[11px] font-semibold text-white hover:bg-[#14664f]"><Plus size={14} /> Add transaction</Link><Link href="/goals" className="inline-flex items-center gap-2 rounded-xl border border-[#dfe5eb] bg-white px-4 py-2.5 text-[11px] font-semibold text-[#586678] hover:bg-[#fafcfd]"><Goal size={14} /> Create goal</Link><Link href="/budgets" className="inline-flex items-center gap-2 rounded-xl border border-[#dfe5eb] bg-white px-4 py-2.5 text-[11px] font-semibold text-[#586678] hover:bg-[#fafcfd]"><CircleDollarSign size={14} /> Set budget</Link><span className="ml-auto hidden items-center gap-1 text-[9px] text-[#a1aab5] md:inline-flex"><Activity size={12} /> Totals provided by your backend</span></div>
  </>;
}

function SummaryCard({ icon: Icon, label, value, caption, tone }: { icon: typeof ArrowDownLeft; label: string; value: string; caption: string; tone: string }) {
  const colors: Record<string, string> = { green: "bg-[#edf7f1] text-[#348566]", rose: "bg-[#fff1ee] text-[#c97966]", blue: "bg-[#eff4fb] text-[#6687b7]", violet: "bg-[#f3f0fb] text-[#8272ba]" };
  return <Card><div className="flex items-start justify-between"><div><p className="text-[10px] font-semibold text-[#8290a0]">{label}</p><p className="mt-3 text-[20px] font-bold tracking-[-.04em]">{value}</p></div><span className={`grid size-9 place-items-center rounded-xl ${colors[tone]}`}><Icon size={17} /></span></div><p className="mt-2 text-[9px] text-[#9aa3af]">{caption}</p></Card>;
}

function CashFlowBar({ label, value, max, currency, color }: { label: string; value: number; max: number; currency: string; color: string }) {
  return <div><div className="mb-1.5 flex items-center justify-between"><span className="text-[10px] font-semibold text-[#657285]">{label}</span><span className="text-[10px] font-bold">{amount(value, currency)}</span></div><div className="h-2 overflow-hidden rounded-full bg-[#eef1f3]"><div className={`h-full rounded-full ${color}`} style={{ width: `${Math.min(100, (value / max) * 100)}%` }} /></div></div>;
}

function LoadingRows() { return <div className="space-y-4">{[1, 2, 3].map((row) => <div key={row} className="animate-pulse"><div className="mb-2 h-2 w-1/3 rounded bg-[#edf0f3]" /><div className="h-2 rounded bg-[#f1f3f5]" /></div>)}</div>; }
