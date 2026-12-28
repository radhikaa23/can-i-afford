"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";
import { CalendarRange, Pencil, Plus, ReceiptText, Trash2, WalletCards, X } from "lucide-react";

import { Card, EmptyState, Field, inputClass, Notice, PageTitle } from "@/components/ui";
import { apiRequest } from "@/lib/api";
import type { Budget, BudgetPeriod, BudgetUsage, DashboardSummary } from "@/lib/finance-types";
import { formatMoney } from "@/lib/money";
import { useCurrency } from "@/lib/use-currency";

const localDate = (date: Date) => `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
const monthStart = () => { const date = new Date(); return localDate(new Date(date.getFullYear(), date.getMonth(), 1)); };
const monthEnd = () => { const date = new Date(); return localDate(new Date(date.getFullYear(), date.getMonth() + 1, 0)); };
const fresh = () => ({ category: "Food", budget_amount: "", period: "monthly" as BudgetPeriod, start_date: monthStart(), end_date: monthEnd() });
export function BudgetsView() {
  const currency = useCurrency();
  const [budgets, setBudgets] = useState<Budget[]>([]);
  const [usage, setUsage] = useState<BudgetUsage[]>([]);
  const [form, setForm] = useState(fresh());
  const [editing, setEditing] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState<{ text: string; kind: "error" | "success" } | null>(null);

  const load = useCallback(async () => {
    const [budgetResult, summaryResult] = await Promise.allSettled([apiRequest<Budget[]>("/api/budgets?limit=200"), apiRequest<DashboardSummary>("/api/dashboard/summary")]);
    if (budgetResult.status === "fulfilled") setBudgets(budgetResult.value);
    else setNotice({ text: budgetResult.reason instanceof Error ? budgetResult.reason.message : "Could not load budgets.", kind: "error" });
    if (summaryResult.status === "fulfilled") setUsage(summaryResult.value.budget_usage);
    setLoading(false);
  }, []);
  // Client-authenticated data is fetched after mount; state changes happen after the network request resolves.
  // eslint-disable-next-line react-hooks/set-state-in-effect
  useEffect(() => { void load(); }, [load]);
  function create() { setEditing(null); setForm(fresh()); setOpen(true); setNotice(null); }
  function edit(budget: Budget) { setEditing(budget.id); setForm({ category: budget.category, budget_amount: String(budget.budget_amount), period: budget.period, start_date: budget.start_date, end_date: budget.end_date }); setOpen(true); setNotice(null); }
  async function save(event: FormEvent<HTMLFormElement>) { event.preventDefault(); setSaving(true); setNotice(null); try { const payload = { ...form, budget_amount: Number(form.budget_amount) }; const saved = editing ? await apiRequest<Budget>(`/api/budgets/${editing}`, { method: "PUT", body: JSON.stringify(payload) }) : await apiRequest<Budget>("/api/budgets", { method: "POST", body: JSON.stringify(payload) }); setBudgets((items) => editing ? items.map((item) => item.id === saved.id ? saved : item) : [saved, ...items]); setOpen(false); setNotice({ text: editing ? "Budget updated." : "Budget created.", kind: "success" }); await load(); } catch (error) { setNotice({ text: error instanceof Error ? error.message : "Could not save budget.", kind: "error" }); } finally { setSaving(false); } }
  async function remove(budget: Budget) { if (!window.confirm(`Delete the ${budget.category} budget?`)) return; try { await apiRequest<void>(`/api/budgets/${budget.id}`, { method: "DELETE" }); setBudgets((items) => items.filter((item) => item.id !== budget.id)); setNotice({ text: "Budget deleted.", kind: "success" }); await load(); } catch (error) { setNotice({ text: error instanceof Error ? error.message : "Could not delete budget.", kind: "error" }); } }

  const totalLimit = budgets.reduce((sum, item) => sum + Number(item.budget_amount), 0);
  const totalSpent = usage.reduce((sum, item) => sum + Number(item.spent_amount), 0);

  return <>
    <PageTitle title="Budgets" description="Set category limits and see how much of each budget you’ve used." action={<button type="button" onClick={create} className="inline-flex items-center gap-2 rounded-xl bg-[#19795f] px-4 py-2.5 text-[11px] font-semibold text-white hover:bg-[#14664f]"><Plus size={15} /> Add budget</button>} />
    {notice && <Notice kind={notice.kind}>{notice.text}</Notice>}
    <div className="mb-5 grid gap-3 sm:grid-cols-3"><Stat label="Budget categories" value={String(budgets.length)} icon={WalletCards} /><Stat label="Total limits" value={formatMoney(totalLimit, currency)} icon={CalendarRange} /><Stat label="Tracked spend this month" value={formatMoney(totalSpent, currency)} icon={ReceiptText} /></div>
    {loading ? <Card><p className="py-8 text-center text-[11px] text-[#8994a2]">Loading budgets…</p></Card> : budgets.length === 0 ? <Card><EmptyState title="No budgets set up" detail="Create category limits to keep your plans visible." /></Card> : <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">{budgets.map((budget) => { const meter = usage.find((item) => item.budget_id === budget.id); const spent = Number(meter?.spent_amount ?? 0); const pct = Number(meter?.usage_percent ?? 0); const width = Math.min(100, Math.max(0, pct)); return <Card key={budget.id}><div className="flex items-start justify-between"><span className="grid size-10 place-items-center rounded-xl bg-[#edf4f2] text-[#357965]"><WalletCards size={18} /></span><div className="flex gap-1"><button type="button" onClick={() => edit(budget)} aria-label={`Edit ${budget.category} budget`} className="rounded-lg p-2 text-[#778395] hover:bg-[#f3f5f7]"><Pencil size={14} /></button><button type="button" onClick={() => void remove(budget)} aria-label={`Delete ${budget.category} budget`} className="rounded-lg p-2 text-[#b27975] hover:bg-[#fff2f0]"><Trash2 size={14} /></button></div></div><div className="mt-4 flex items-center justify-between"><h2 className="text-[14px] font-bold">{budget.category}</h2><span className="rounded-full bg-[#f3f5f7] px-2.5 py-1 text-[9px] font-semibold capitalize text-[#728091]">{budget.period}</span></div><p className="mt-1 text-[10px] text-[#8b96a4]">{new Date(`${budget.start_date}T12:00:00`).toLocaleDateString()} – {new Date(`${budget.end_date}T12:00:00`).toLocaleDateString()}</p><div className="mt-5 flex items-end justify-between"><span className="text-[17px] font-bold">{formatMoney(spent, currency)}</span><span className="text-[10px] text-[#8591a0]">of {formatMoney(budget.budget_amount, currency)}</span></div><div className="mt-2 h-2 overflow-hidden rounded-full bg-[#edf0f3]"><div className={`h-full rounded-full ${pct >= 100 ? "bg-[#d86c60]" : pct >= 80 ? "bg-[#e6a44f]" : "bg-[#4b9b7e]"}`} style={{ width: `${width}%` }} /></div><div className="mt-2 flex justify-between text-[9px] text-[#95a0ad]"><span>{pct.toFixed(0)}% used</span><span>{formatMoney(Math.max(Number(budget.budget_amount) - spent, 0), currency)} remaining</span></div>{pct >= 80 && <p className={`mt-3 rounded-lg px-2.5 py-2 text-[10px] ${pct >= 100 ? "bg-[#fff1ee] text-[#ad5c51]" : "bg-[#fff8e9] text-[#a37731]"}`}>{pct >= 100 ? "This category is over its budget." : "This category is approaching its budget limit."}</p>}</Card>; })}</div>}
    <Card className="mt-5"><h2 className="text-[12px] font-bold">How budget usage is calculated</h2><p className="mt-1 text-[10px] leading-5 text-[#7e8a99]">Spent amounts and utilization come from the backend dashboard summary and your recorded expense transactions.</p></Card>
    {open && <div className="fixed inset-0 z-50 flex items-center justify-center bg-[#162231]/35 p-4" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) setOpen(false); }}><section role="dialog" aria-modal="true" aria-labelledby="budget-form-title" className="w-full max-w-[500px] rounded-2xl border border-[#e2e8ed] bg-white p-5 shadow-2xl sm:p-6"><div className="mb-5 flex items-center justify-between"><div><h2 id="budget-form-title" className="text-[16px] font-bold">{editing ? "Edit budget" : "Create a budget"}</h2><p className="mt-1 text-[10px] text-[#8792a0]">Choose a category and the dates this limit covers.</p></div><button type="button" onClick={() => setOpen(false)} className="rounded-lg p-2 text-[#8792a0] hover:bg-[#f3f5f7]" aria-label="Close form"><X size={16} /></button></div><form onSubmit={save} className="grid gap-4 sm:grid-cols-2"><Field label="Category"><input required maxLength={100} className={inputClass} value={form.category} onChange={(event) => setForm({ ...form, category: event.target.value })} /></Field><Field label="Budget amount"><input required type="number" min="0.01" step="0.01" className={inputClass} value={form.budget_amount} onChange={(event) => setForm({ ...form, budget_amount: event.target.value })} /></Field><Field label="Period"><select className={inputClass} value={form.period} onChange={(event) => setForm({ ...form, period: event.target.value as BudgetPeriod })}><option value="monthly">Monthly</option><option value="weekly">Weekly</option></select></Field><Field label="Start date"><input required type="date" className={inputClass} value={form.start_date} onChange={(event) => setForm({ ...form, start_date: event.target.value })} /></Field><Field label="End date"><input required type="date" className={inputClass} value={form.end_date} onChange={(event) => setForm({ ...form, end_date: event.target.value })} /></Field><div className="flex justify-end gap-2 pt-1 sm:col-span-2"><button type="button" onClick={() => setOpen(false)} className="rounded-xl border border-[#dfe5eb] px-4 py-2.5 text-[11px] font-semibold text-[#657184]">Cancel</button><button disabled={saving} className="rounded-xl bg-[#19795f] px-4 py-2.5 text-[11px] font-semibold text-white disabled:opacity-60">{saving ? "Saving…" : editing ? "Save changes" : "Create budget"}</button></div></form></section></div>}
  </>;
}

function Stat({ label, value, icon: Icon }: { label: string; value: string; icon: typeof WalletCards }) { return <Card><div className="flex items-center justify-between"><div><p className="text-[10px] font-semibold text-[#8290a0]">{label}</p><p className="mt-2 text-[18px] font-bold">{value}</p></div><span className="grid size-9 place-items-center rounded-xl bg-[#f3f5f7] text-[#78869a]"><Icon size={16} /></span></div></Card>; }

