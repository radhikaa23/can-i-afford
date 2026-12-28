"use client";

import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { ArrowDownLeft, ArrowUpRight, Pencil, Plus, Search, Trash2, X } from "lucide-react";

import { apiRequest } from "@/lib/api";
import type { Expense, TransactionType } from "@/lib/finance-types";
import { formatMoney } from "@/lib/money";
import { useCurrency } from "@/lib/use-currency";
import { Card, EmptyState, Field, inputClass, Notice, PageTitle } from "@/components/ui";

const categories = ["Food", "Travel", "Rent", "Shopping", "Health", "Entertainment", "Utilities", "Salary", "Other"];
const today = () => { const date = new Date(); return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`; };
const initial = () => ({ transaction_type: "expense" as TransactionType, amount: "", category: "Food", description: "", transaction_date: today() });

export function ExpensesView() {
  const currency = useCurrency();
  const [items, setItems] = useState<Expense[]>([]);
  const [form, setForm] = useState(initial());
  const [editing, setEditing] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState("all");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState<{ text: string; kind: "error" | "success" } | null>(null);

  const load = useCallback(async () => {
    try { setItems(await apiRequest<Expense[]>("/api/expenses?limit=200")); }
    catch (error) { setNotice({ text: error instanceof Error ? error.message : "Could not load transactions.", kind: "error" }); }
    finally { setLoading(false); }
  }, []);
  // Client-authenticated data is fetched after mount; state changes happen after the network request resolves.
  // eslint-disable-next-line react-hooks/set-state-in-effect
  useEffect(() => { void load(); }, [load]);

  const filtered = useMemo(() => items.filter((item) => {
    const matchesText = `${item.description ?? ""} ${item.category} ${item.transaction_type}`.toLowerCase().includes(search.toLowerCase());
    return matchesText && (category === "all" || item.category.toLowerCase() === category.toLowerCase()) && (!from || item.transaction_date >= from) && (!to || item.transaction_date <= to);
  }), [items, search, category, from, to]);

  function beginCreate() { setEditing(null); setForm(initial()); setOpen(true); setNotice(null); }
  function beginEdit(item: Expense) { setEditing(item.id); setForm({ transaction_type: item.transaction_type, amount: String(item.amount), category: item.category, description: item.description ?? "", transaction_date: item.transaction_date }); setOpen(true); setNotice(null); }
  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setSaving(true); setNotice(null);
    try {
      const payload = { ...form, amount: Number(form.amount), description: form.description.trim() || null };
      const saved = editing ? await apiRequest<Expense>(`/api/expenses/${editing}`, { method: "PUT", body: JSON.stringify(payload) }) : await apiRequest<Expense>("/api/expenses", { method: "POST", body: JSON.stringify(payload) });
      setItems((existing) => editing ? existing.map((item) => item.id === saved.id ? saved : item) : [saved, ...existing]);
      setOpen(false); setNotice({ text: editing ? "Transaction updated." : "Transaction added.", kind: "success" });
    } catch (error) { setNotice({ text: error instanceof Error ? error.message : "Could not save transaction.", kind: "error" }); }
    finally { setSaving(false); }
  }
  async function remove(item: Expense) {
    if (!window.confirm("Delete this transaction?")) return;
    try { await apiRequest<void>(`/api/expenses/${item.id}`, { method: "DELETE" }); setItems((existing) => existing.filter((record) => record.id !== item.id)); setNotice({ text: "Transaction deleted.", kind: "success" }); }
    catch (error) { setNotice({ text: error instanceof Error ? error.message : "Could not delete transaction.", kind: "error" }); }
  }

  return <>
    <PageTitle title="Expenses & income" description="Keep your transactions in one clear place." action={<button type="button" onClick={beginCreate} className="inline-flex items-center gap-2 rounded-xl bg-[#19795f] px-4 py-2.5 text-[11px] font-semibold text-white hover:bg-[#14664f]"><Plus size={15} /> Add transaction</button>} />
    {notice && <Notice kind={notice.kind}>{notice.text}</Notice>}
    <Card>
      <div className="grid gap-2 md:grid-cols-[minmax(190px,1fr)_170px_155px_155px]">
        <label className="relative"><span className="sr-only">Search transactions</span><Search size={15} className="absolute left-3 top-3 text-[#9aa4b1]" /><input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search transactions" className={`${inputClass} pl-9`} /></label>
        <label><span className="sr-only">Filter by category</span><select value={category} onChange={(event) => setCategory(event.target.value)} className={inputClass}><option value="all">All categories</option>{[...new Set(items.map((item) => item.category))].sort().map((value) => <option key={value}>{value}</option>)}</select></label>
        <label><span className="sr-only">From date</span><input aria-label="From date" type="date" value={from} onChange={(event) => setFrom(event.target.value)} className={inputClass} /></label>
        <label><span className="sr-only">To date</span><input aria-label="To date" type="date" value={to} onChange={(event) => setTo(event.target.value)} className={inputClass} /></label>
      </div>
      <div className="mt-4 overflow-x-auto">
        {loading ? <p className="py-10 text-center text-[11px] text-[#8792a0]">Loading transactions…</p> : filtered.length === 0 ? <EmptyState title={items.length ? "No matching transactions" : "No transactions yet"} detail={items.length ? "Try changing your search or filters." : "Add income or an expense to start tracking your finances."} /> : <table className="w-full min-w-[650px] text-left"><thead><tr className="border-b border-[#edf0f3] text-[9px] font-semibold uppercase tracking-[.1em] text-[#96a0ad]"><th className="px-2 py-3">Transaction</th><th className="px-2 py-3">Category</th><th className="px-2 py-3">Date</th><th className="px-2 py-3 text-right">Amount</th><th className="px-2 py-3 text-right">Actions</th></tr></thead><tbody className="divide-y divide-[#f0f2f5]">{filtered.map((item) => <tr key={item.id} className="group"><td className="px-2 py-3"><div className="flex items-center gap-2.5"><span className={`grid size-8 place-items-center rounded-xl ${item.transaction_type === "income" ? "bg-[#edf7f1] text-[#348566]" : "bg-[#fff1ee] text-[#c97966]"}`}>{item.transaction_type === "income" ? <ArrowDownLeft size={15} /> : <ArrowUpRight size={15} />}</span><span><span className="block max-w-[240px] truncate text-[11px] font-semibold">{item.description || item.category}</span><span className="text-[9px] capitalize text-[#98a1ad]">{item.transaction_type}</span></span></div></td><td className="px-2 py-3 text-[11px] text-[#6f7c8c]">{item.category}</td><td className="px-2 py-3 text-[10px] text-[#7f8a98]">{new Date(`${item.transaction_date}T12:00:00`).toLocaleDateString()}</td><td className={`px-2 py-3 text-right text-[11px] font-bold ${item.transaction_type === "income" ? "text-[#348566]" : "text-[#c66f5e]"}`}>{item.transaction_type === "income" ? "+" : "−"}{formatMoney(item.amount, currency)}</td><td className="px-2 py-3"><div className="flex justify-end gap-1"><button type="button" onClick={() => beginEdit(item)} className="rounded-lg p-2 text-[#778395] hover:bg-[#f3f6f7]" aria-label={`Edit ${item.description || item.category}`}><Pencil size={14} /></button><button type="button" onClick={() => void remove(item)} className="rounded-lg p-2 text-[#b27975] hover:bg-[#fff2f0]" aria-label={`Delete ${item.description || item.category}`}><Trash2 size={14} /></button></div></td></tr>)}</tbody></table>}
      </div>
      <p className="mt-3 text-[9px] text-[#a0a9b4]">Showing up to 200 recent transactions. Your data is loaded from your authenticated account.</p>
    </Card>

    {open && <div className="fixed inset-0 z-50 flex items-center justify-center bg-[#162231]/35 p-4" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) setOpen(false); }}><section role="dialog" aria-modal="true" aria-labelledby="transaction-form-title" className="w-full max-w-[500px] rounded-2xl border border-[#e2e8ed] bg-white p-5 shadow-2xl sm:p-6"><div className="mb-5 flex items-center justify-between"><div><h2 id="transaction-form-title" className="text-[16px] font-bold">{editing ? "Edit transaction" : "Add a transaction"}</h2><p className="mt-1 text-[10px] text-[#8792a0]">Record income or spending in your account.</p></div><button onClick={() => setOpen(false)} className="rounded-lg p-2 text-[#8792a0] hover:bg-[#f3f5f7]" aria-label="Close form" type="button"><X size={16} /></button></div><form onSubmit={save} className="grid gap-4 sm:grid-cols-2"><Field label="Type"><select className={inputClass} value={form.transaction_type} onChange={(event) => setForm({ ...form, transaction_type: event.target.value as TransactionType })}><option value="expense">Expense</option><option value="income">Income</option></select></Field><Field label="Amount"><input className={inputClass} type="number" min="0.01" step="0.01" required value={form.amount} onChange={(event) => setForm({ ...form, amount: event.target.value })} placeholder="0.00" /></Field><Field label="Category"><input list="expense-categories" className={inputClass} required value={form.category} onChange={(event) => setForm({ ...form, category: event.target.value })} /><datalist id="expense-categories">{categories.map((value) => <option key={value} value={value} />)}</datalist></Field><Field label="Date"><input className={inputClass} type="date" required value={form.transaction_date} onChange={(event) => setForm({ ...form, transaction_date: event.target.value })} /></Field><Field label="Description (optional)" className="sm:col-span-2"><input className={inputClass} maxLength={1000} value={form.description} onChange={(event) => setForm({ ...form, description: event.target.value })} placeholder="What was this for?" /></Field><div className="flex justify-end gap-2 pt-1 sm:col-span-2"><button type="button" onClick={() => setOpen(false)} className="rounded-xl border border-[#dfe5eb] px-4 py-2.5 text-[11px] font-semibold text-[#657184]">Cancel</button><button disabled={saving} className="rounded-xl bg-[#19795f] px-4 py-2.5 text-[11px] font-semibold text-white disabled:opacity-60">{saving ? "Saving…" : editing ? "Save changes" : "Add transaction"}</button></div></form></section></div>}
  </>;
}

