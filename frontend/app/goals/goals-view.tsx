"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";
import { CalendarDays, Goal, Pencil, Plus, Target, Trash2, X } from "lucide-react";

import { Card, EmptyState, Field, inputClass, Notice, PageTitle } from "@/components/ui";
import { apiRequest } from "@/lib/api";
import type { Goal as SavingsGoal, GoalStatus } from "@/lib/finance-types";
import { formatMoney } from "@/lib/money";
import { useCurrency } from "@/lib/use-currency";

const fresh = () => ({ title: "", target_amount: "", current_amount: "0", deadline: "", status: "active" as GoalStatus });
export function GoalsView() {
  const currency = useCurrency();
  const [goals, setGoals] = useState<SavingsGoal[]>([]);
  const [form, setForm] = useState(fresh());
  const [editing, setEditing] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState<{ text: string; kind: "error" | "success" } | null>(null);

  const load = useCallback(async () => { try { setGoals(await apiRequest<SavingsGoal[]>("/api/goals?limit=200")); } catch (error) { setNotice({ text: error instanceof Error ? error.message : "Could not load goals.", kind: "error" }); } finally { setLoading(false); } }, []);
  // Client-authenticated data is fetched after mount; state changes happen after the network request resolves.
  // eslint-disable-next-line react-hooks/set-state-in-effect
  useEffect(() => { void load(); }, [load]);
  function create() { setEditing(null); setForm(fresh()); setOpen(true); setNotice(null); }
  function edit(goal: SavingsGoal) { setEditing(goal.id); setForm({ title: goal.title, target_amount: String(goal.target_amount), current_amount: String(goal.current_amount), deadline: goal.deadline ?? "", status: goal.status }); setOpen(true); setNotice(null); }
  async function save(event: FormEvent<HTMLFormElement>) { event.preventDefault(); setSaving(true); setNotice(null); try { const payload = { ...form, target_amount: Number(form.target_amount), current_amount: Number(form.current_amount), deadline: form.deadline || null }; const saved = editing ? await apiRequest<SavingsGoal>(`/api/goals/${editing}`, { method: "PUT", body: JSON.stringify(payload) }) : await apiRequest<SavingsGoal>("/api/goals", { method: "POST", body: JSON.stringify(payload) }); setGoals((items) => editing ? items.map((goal) => goal.id === saved.id ? saved : goal) : [saved, ...items]); setOpen(false); setNotice({ text: editing ? "Goal updated." : "Goal created.", kind: "success" }); } catch (error) { setNotice({ text: error instanceof Error ? error.message : "Could not save goal.", kind: "error" }); } finally { setSaving(false); } }
  async function remove(goal: SavingsGoal) { if (!window.confirm(`Delete “${goal.title}”?`)) return; try { await apiRequest<void>(`/api/goals/${goal.id}`, { method: "DELETE" }); setGoals((items) => items.filter((item) => item.id !== goal.id)); setNotice({ text: "Goal deleted.", kind: "success" }); } catch (error) { setNotice({ text: error instanceof Error ? error.message : "Could not delete goal.", kind: "error" }); } }

  const active = goals.filter((goal) => goal.status === "active");
  const totalTarget = active.reduce((sum, goal) => sum + Number(goal.target_amount), 0);
  const totalSaved = active.reduce((sum, goal) => sum + Number(goal.current_amount), 0);

  return <>
    <PageTitle title="Savings goals" description="Make a plan, track progress, and celebrate each milestone." action={<button type="button" onClick={create} className="inline-flex items-center gap-2 rounded-xl bg-[#19795f] px-4 py-2.5 text-[11px] font-semibold text-white hover:bg-[#14664f]"><Plus size={15} /> Create a goal</button>} />
    {notice && <Notice kind={notice.kind}>{notice.text}</Notice>}
    <div className="mb-5 grid gap-3 sm:grid-cols-3"><Stat label="Active goals" value={String(active.length)} icon={Goal} /><Stat label="Total target" value={formatMoney(totalTarget, currency)} icon={Target} /><Stat label="Saved so far" value={formatMoney(totalSaved, currency)} icon={CalendarDays} /></div>
    {loading ? <Card><p className="py-8 text-center text-[11px] text-[#8994a2]">Loading your goals…</p></Card> : goals.length === 0 ? <Card><EmptyState title="No savings goals yet" detail="Create your first goal and keep your progress visible." /></Card> : <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">{goals.map((goal) => { const percent = Number(goal.target_amount) > 0 ? Number(goal.current_amount) / Number(goal.target_amount) * 100 : 0; const progress = Math.max(0, Math.min(100, percent)); return <Card key={goal.id}><div className="flex items-start justify-between"><span className="grid size-10 place-items-center rounded-xl bg-[#f1effa] text-[#796bb2]"><Goal size={18} /></span><div className="flex items-center gap-1"><span className={`rounded-full px-2.5 py-1 text-[9px] font-semibold capitalize ${goal.status === "active" ? "bg-[#edf7f1] text-[#388466]" : goal.status === "completed" ? "bg-[#eef2fb] text-[#647cad]" : "bg-[#f4f2ed] text-[#91806a]"}`}>{goal.status}</span><button type="button" onClick={() => edit(goal)} aria-label={`Edit ${goal.title}`} className="rounded-lg p-2 text-[#778395] hover:bg-[#f3f5f7]"><Pencil size={14} /></button><button type="button" onClick={() => void remove(goal)} aria-label={`Delete ${goal.title}`} className="rounded-lg p-2 text-[#b27975] hover:bg-[#fff2f0]"><Trash2 size={14} /></button></div></div><h2 className="mt-4 text-[14px] font-bold">{goal.title}</h2><p className="mt-1 text-[10px] text-[#8a95a3]">{goal.deadline ? `Target date ${new Date(`${goal.deadline}T12:00:00`).toLocaleDateString()}` : "No deadline set"}</p><div className="mt-5 flex items-end justify-between"><span className="text-[17px] font-bold tracking-tight">{formatMoney(goal.current_amount, currency)}</span><span className="text-[10px] text-[#8591a0]">of {formatMoney(goal.target_amount, currency)}</span></div><div className="mt-2 h-2 overflow-hidden rounded-full bg-[#edf0f3]"><div className="h-full rounded-full bg-[#8174bc]" style={{ width: `${progress}%` }} /></div><div className="mt-2 flex justify-between text-[9px] text-[#95a0ad]"><span>{Math.round(percent)}% complete</span><span>{formatMoney(Math.max(Number(goal.target_amount) - Number(goal.current_amount), 0), currency)} to go</span></div>{percent >= 100 && <p className="mt-3 rounded-lg bg-[#edf7f1] px-2.5 py-2 text-[10px] font-semibold text-[#388466]">Goal target reached.</p>}</Card>; })}</div>}
    <Card className="mt-5 border-[#dcebe4] bg-[#f4faf6]"><p className="text-[11px] font-semibold text-[#326b57]">AI goal planning</p><p className="mt-1 text-[10px] leading-5 text-[#73877c]">Goals proposed by the AI assistant will appear here after the backend confirms and saves them. You can create and update goals manually now.</p></Card>
    {open && (
      <div className="fixed inset-0 z-50 flex items-center justify-center bg-[#162231]/35 p-4" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) setOpen(false); }}>
        <section role="dialog" aria-modal="true" aria-labelledby="goal-form-title" className="w-full max-w-[500px] rounded-2xl border border-[#e2e8ed] bg-white p-5 shadow-2xl sm:p-6">
          <div className="mb-5 flex items-center justify-between">
            <div><h2 id="goal-form-title" className="text-[16px] font-bold">{editing ? "Edit savings goal" : "Create a savings goal"}</h2><p className="mt-1 text-[10px] text-[#8792a0]">Track the target, current savings, and deadline.</p></div>
            <button type="button" onClick={() => setOpen(false)} className="rounded-lg p-2 text-[#8792a0] hover:bg-[#f3f5f7]" aria-label="Close form"><X size={16} /></button>
          </div>
          <form onSubmit={save} className="grid gap-4 sm:grid-cols-2">
            <Field label="Goal name" className="sm:col-span-2"><input required maxLength={150} className={inputClass} value={form.title} onChange={(event) => setForm({ ...form, title: event.target.value })} placeholder="Emergency fund" /></Field>
            <Field label="Target amount"><input required type="number" min="0.01" step="0.01" className={inputClass} value={form.target_amount} onChange={(event) => setForm({ ...form, target_amount: event.target.value })} /></Field>
            <Field label="Current savings"><input type="number" min="0" step="0.01" className={inputClass} value={form.current_amount} onChange={(event) => setForm({ ...form, current_amount: event.target.value })} /></Field>
            <Field label="Deadline"><input type="date" className={inputClass} value={form.deadline} onChange={(event) => setForm({ ...form, deadline: event.target.value })} /></Field>
            <Field label="Status"><select className={inputClass} value={form.status} onChange={(event) => setForm({ ...form, status: event.target.value as GoalStatus })}><option value="active">Active</option><option value="paused">Paused</option><option value="completed">Completed</option></select></Field>
            <div className="flex justify-end gap-2 pt-1 sm:col-span-2"><button type="button" onClick={() => setOpen(false)} className="rounded-xl border border-[#dfe5eb] px-4 py-2.5 text-[11px] font-semibold text-[#657184]">Cancel</button><button disabled={saving} className="rounded-xl bg-[#19795f] px-4 py-2.5 text-[11px] font-semibold text-white disabled:opacity-60">{saving ? "Saving…" : editing ? "Save changes" : "Create goal"}</button></div>
          </form>
        </section>
      </div>
    )}
  </>;
}

function Stat({ label, value, icon: Icon }: { label: string; value: string; icon: typeof Goal }) { return <Card><div className="flex items-center justify-between"><div><p className="text-[10px] font-semibold text-[#8290a0]">{label}</p><p className="mt-2 text-[18px] font-bold">{value}</p></div><span className="grid size-9 place-items-center rounded-xl bg-[#f3f5f7] text-[#78869a]"><Icon size={16} /></span></div></Card>; }

