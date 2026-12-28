"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { ArrowDownLeft, Bot, Check, Clock3, Goal, LoaderCircle, MessageCircle, Plus, Send, ShieldCheck, Sparkles, UserRound, WalletCards } from "lucide-react";

import { Card, Notice } from "@/components/ui";
import { apiRequest } from "@/lib/api";
import type { Budget, DashboardSummary, Goal as SavingsGoal, Profile } from "@/lib/finance-types";

type ChatMessage = { id: string; role: "user" | "assistant" | string; content: string; created_at?: string };
type AgentResponse = {
  conversation_id: string;
  final_response: string | null;
  workflow_status: "running" | "waiting_for_clarification" | "waiting_for_approval" | "completed" | "failed" | string;
  proposal: Record<string, unknown> | null;
  pending_question: string | null;
  requires_approval: boolean;
  requires_clarification: boolean;
  error: { message?: string } | null;
  persistence_status?: "pending" | "persisted" | "rejected" | string | null;
  persisted_action?: { entity?: string; action?: string } | null;
  pending_approval_id?: string | null;
};
type Conversation = { id: string; title: string | null; status: string; created_at: string; updated_at: string };

const suggestedQuestions = ["Can I afford a laptop worth ₹70,000?", "Help me save ₹1 lakh in 10 months.", "Analyze my spending this month.", "Am I overspending on food?"];

export function AssistantWorkspace({ email }: { email: string }) {
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [pending, setPending] = useState<AgentResponse | null>(null);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [notice, setNotice] = useState("");
  const [noticeKind, setNoticeKind] = useState<"info" | "error" | "success">("info");
  const [profile, setProfile] = useState<Profile | null>(null);
  const [summary, setSummary] = useState<DashboardSummary | null>(null);
  const [goals, setGoals] = useState<SavingsGoal[]>([]);
  const [budgets, setBudgets] = useState<Budget[]>([]);
  const endRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let active = true;
    Promise.allSettled([
      apiRequest<Conversation[]>("/conversations?limit=100"),
      apiRequest<Profile>("/api/profile"),
      apiRequest<DashboardSummary>("/api/dashboard/summary"),
      apiRequest<SavingsGoal[]>("/api/goals?limit=100"),
      apiRequest<Budget[]>("/api/budgets?limit=100"),
    ]).then((results) => {
      if (!active) return;
      if (results[0].status === "fulfilled") setConversations(results[0].value);
      if (results[1].status === "fulfilled") setProfile(results[1].value);
      if (results[2].status === "fulfilled") setSummary(results[2].value);
      if (results[3].status === "fulfilled") setGoals(results[3].value);
      if (results[4].status === "fulfilled") setBudgets(results[4].value);
      setLoading(false);
    });
    return () => { active = false; };
  }, []);
  useEffect(() => { endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" }); }, [messages, pending]);

  async function startConversation() {
    setNotice(""); setBusy(true);
    try {
      const conversation = await apiRequest<Conversation>("/conversations", { method: "POST", body: JSON.stringify({ title: "New conversation" }) });
      setConversations((existing) => [conversation, ...existing]);
      setConversationId(conversation.id); setMessages([]); setPending(null); setDraft("");
    } catch (error) { setNoticeKind("error"); setNotice(error instanceof Error ? error.message : "Could not start a conversation."); }
    finally { setBusy(false); }
  }

  async function openConversation(conversation: Conversation) {
    setBusy(true); setNotice(""); setConversationId(conversation.id); setPending(null);
    try {
      const history = await apiRequest<ChatMessage[]>(`/conversations/${conversation.id}/messages?limit=200`);
      setMessages(history);
      try { setPending(await apiRequest<AgentResponse>(`/api/chat/${conversation.id}/pending`)); }
      catch { setPending(null); }
    }
    catch (error) { setNoticeKind("error"); setNotice(error instanceof Error ? error.message : "Could not load this conversation."); }
    finally { setBusy(false); }
  }

  async function refreshFinancialContext() {
    const results = await Promise.allSettled([
      apiRequest<DashboardSummary>("/api/dashboard/summary"),
      apiRequest<SavingsGoal[]>("/api/goals?limit=100"),
      apiRequest<Budget[]>("/api/budgets?limit=100"),
    ]);
    if (results[0].status === "fulfilled") setSummary(results[0].value);
    if (results[1].status === "fulfilled") setGoals(results[1].value);
    if (results[2].status === "fulfilled") setBudgets(results[2].value);
  }

  async function sendMessage(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); await submitText(draft);
  }

  async function submitText(rawText: string) {
    const text = rawText.trim();
    if (!text || busy) return;
    let activeConversation = conversationId;
    setNotice(""); setBusy(true);
    try {
      if (!activeConversation) {
        const created = await apiRequest<Conversation>("/conversations", { method: "POST", body: JSON.stringify({ title: text.slice(0, 48) }) });
        activeConversation = created.id;
        setConversationId(created.id);
        setConversations((existing) => [created, ...existing]);
      }
      const response = await apiRequest<AgentResponse>("/api/chat", { method: "POST", body: JSON.stringify({ conversation_id: activeConversation, message: text }) });
      setMessages((existing) => [...existing, { id: crypto.randomUUID(), role: "user", content: text }, ...(response.final_response ? [{ id: crypto.randomUUID(), role: "assistant", content: response.final_response }] : [])]);
      setPending(response.requires_approval || response.requires_clarification ? response : null);
      setDraft("");
      setConversations((existing) => existing.map((item) => item.id === activeConversation ? { ...item, title: item.title === "New conversation" ? text.slice(0, 48) : item.title, updated_at: new Date().toISOString() } : item).sort((a, b) => b.updated_at.localeCompare(a.updated_at)));
      if (response.persistence_status === "persisted") {
        const entity = response.persisted_action?.entity || "financial record";
        if (entity !== "purchase_plan") await refreshFinancialContext();
        setNoticeKind("success");
        setNotice(entity === "purchase_plan" ? "Purchase plan saved with this conversation." : `Saved your ${entity}; dashboard data refreshed.`);
      } else if (response.persistence_status === "rejected") {
        setNoticeKind("info");
        setNotice("Approval rejected. No financial record was changed.");
      }
    } catch (error) {
      setNoticeKind("error");
      setNotice(error instanceof Error ? error.message : "Could not send your message.");
    } finally { setBusy(false); }
  }

  const currency = (profile?.currency || "INR").toUpperCase();
  const format = (amount: string | number) => new Intl.NumberFormat(undefined, { style: "currency", currency, maximumFractionDigits: 0 }).format(Number(amount));
  const activeGoals = goals.filter((goal) => goal.status === "active").length;

  return <div className="grid min-h-[calc(100vh-120px)] gap-4 xl:grid-cols-[225px_minmax(0,1fr)_260px]">
    <Card className="hidden h-fit !p-3 xl:block"><div className="mb-3 flex items-center justify-between px-1"><p className="text-[10px] font-bold uppercase tracking-[.12em] text-[#909aa7]">Conversations</p><Clock3 size={13} className="text-[#a5aeb8]" /></div><button onClick={() => void startConversation()} disabled={busy} type="button" className="mb-3 flex w-full items-center justify-center gap-2 rounded-xl bg-[#19795f] px-3 py-2.5 text-[10px] font-semibold text-white hover:bg-[#14664f] disabled:opacity-50"><Plus size={14} /> New conversation</button><div className="max-h-[55vh] space-y-1 overflow-y-auto">{conversations.length ? conversations.map((conversation) => <button key={conversation.id} type="button" onClick={() => void openConversation(conversation)} className={`flex w-full items-start gap-2 rounded-xl px-2.5 py-2.5 text-left ${conversation.id === conversationId ? "bg-[#edf6f1] text-[#246d55]" : "text-[#718092] hover:bg-[#f5f7f8]"}`}><MessageCircle size={14} className="mt-0.5 shrink-0" /><span className="min-w-0"><span className="block truncate text-[10px] font-semibold">{conversation.title || "Untitled conversation"}</span><span className="mt-1 block text-[8px] text-[#9ba4b0]">{new Date(conversation.updated_at).toLocaleDateString()}</span></span></button>) : !loading && <p className="px-2 py-3 text-[9px] leading-4 text-[#9aa4b0]">Your saved conversations will appear here.</p>}</div><p className="mt-4 border-t border-[#edf0f3] px-2 pt-3 text-[9px] leading-4 text-[#96a0ad]">Conversation history belongs to your account.</p></Card>

    <Card className="flex min-h-[650px] flex-col !p-0 xl:min-h-0"><div className="flex items-center justify-between border-b border-[#edf0f3] px-4 py-3.5"><div className="flex min-w-0 items-center gap-2.5"><span className="grid size-8 place-items-center rounded-lg bg-[#edf6f1] text-[#28755c]"><Bot size={17} /></span><div className="min-w-0"><p className="truncate text-[11px] font-bold">{conversationId ? conversations.find((item) => item.id === conversationId)?.title || "Finance assistant" : "Finance assistant"}</p><p className="mt-0.5 flex items-center gap-1 text-[9px] text-[#9aa3af]"><span className="size-1.5 rounded-full bg-[#e2a047]" /> AI service connection pending</p></div></div><div className="flex items-center gap-1 xl:hidden"><select aria-label="Choose conversation" value={conversationId ?? ""} onChange={(event) => { const conversation = conversations.find((item) => item.id === event.target.value); if (conversation) void openConversation(conversation); }} className="max-w-[135px] rounded-lg border border-[#e4e9ee] bg-white px-2 py-2 text-[9px] text-[#687587]"><option value="">History</option>{conversations.map((conversation) => <option key={conversation.id} value={conversation.id}>{conversation.title || "Untitled"}</option>)}</select><button type="button" onClick={() => void startConversation()} className="rounded-lg p-2 text-[#8792a0] hover:bg-[#f4f6f7]" aria-label="New conversation"><Plus size={16} /></button></div></div>
      <div className="flex-1 space-y-4 overflow-y-auto p-4 sm:p-5">{messages.length === 0 && !pending ? <div className="flex min-h-[440px] flex-col items-center justify-center text-center"><span className="grid size-12 place-items-center rounded-2xl bg-[#f0f7f3] text-[#328168]"><Sparkles size={20} /></span><h1 className="mt-4 text-[16px] font-bold tracking-tight">A clearer view of your money starts here</h1><p className="mt-2 max-w-md text-[10px] leading-5 text-[#8792a0]">Ask about a purchase, make a savings plan, or explore your spending. Replies come from the connected agent workflow.</p><div className="mt-5 grid w-full max-w-[560px] gap-2 sm:grid-cols-2">{suggestedQuestions.map((question, index) => <button key={question} type="button" onClick={() => setDraft(question)} className="flex items-center gap-2 rounded-xl border border-[#e5eaf0] bg-white px-3 py-3 text-left text-[10px] font-medium text-[#657285] transition hover:border-[#b9d8cd] hover:bg-[#fbfdfc]"><span className={`grid size-6 shrink-0 place-items-center rounded-lg ${index === 0 ? "bg-[#eff4fb] text-[#6687b7]" : index === 1 ? "bg-[#f2f0fb] text-[#8172b9]" : "bg-[#edf7f1] text-[#39856a]"}`}>{index === 0 ? <WalletCards size={12} /> : index === 1 ? <Goal size={12} /> : <ArrowDownLeft size={12} />}</span>{question}</button>)}</div></div> : <>{messages.map((message) => <Message key={message.id} message={message} />)}{pending?.requires_approval && <ApprovalProposal response={pending} currency={currency} onDecision={(decision) => void submitText(decision)} busy={busy} />}{pending?.requires_clarification && <div className="max-w-[85%] rounded-2xl rounded-tl-sm border border-[#e8ebf0] bg-[#f7f8fa] p-3.5"><p className="mb-1 flex items-center gap-2 text-[10px] font-bold text-[#526174]"><MessageCircle size={13} /> One more detail</p><p className="text-[11px] leading-5 text-[#667385]">{pending.pending_question}</p><p className="mt-2 text-[9px] text-[#98a2af]">Reply below to continue this same conversation.</p></div>}</>}{busy && <div className="flex items-center gap-2 text-[10px] text-[#8792a0]"><LoaderCircle size={14} className="animate-spin" /> Thinking…</div>}<div ref={endRef} /></div>
      {notice && <div className="px-4"><Notice kind={noticeKind}>{notice}</Notice></div>}
      <form onSubmit={sendMessage} className="border-t border-[#edf0f3] bg-[#fcfcfd] p-3 sm:p-4"><label htmlFor="assistant-input" className="sr-only">Message your finance assistant</label><div className="rounded-xl border border-[#e0e6eb] bg-white p-2 shadow-sm focus-within:border-[#88baa7]"><textarea id="assistant-input" rows={2} value={draft} onChange={(event) => setDraft(event.target.value)} onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); event.currentTarget.form?.requestSubmit(); } }} placeholder="Ask a question about your finances…" className="max-h-32 min-h-12 w-full resize-y bg-transparent px-2 py-1.5 text-[11px] outline-none placeholder:text-[#a1aab5]" /><div className="flex items-center justify-between px-1"><span className="text-[9px] text-[#9aa4b0]">{conversationId ? "Replies stay in this conversation." : "A conversation is created when you send."}</span><button type="submit" disabled={!draft.trim() || busy} className="grid size-8 place-items-center rounded-lg bg-[#19795f] text-white hover:bg-[#14664f] disabled:cursor-not-allowed disabled:bg-[#d4e2dc]" aria-label="Send message"><Send size={14} /></button></div></div><p className="mt-2 flex items-center justify-center gap-1.5 text-center text-[9px] text-[#9aa4b0]"><ShieldCheck size={11} /> No financial change is saved without an approval workflow.</p></form>
    </Card>

    <aside className="space-y-3"><Card><div className="mb-4 flex items-center gap-2"><WalletCards size={15} className="text-[#728193]" /><h2 className="text-[11px] font-bold">Financial context</h2></div><ContextRow label="Account" value={email} /><ContextRow label="Monthly balance" value={summary ? format(summary.balance) : "—"} /><ContextRow label="Active goals" value={String(activeGoals)} /><ContextRow label="Budget categories" value={String(budgets.length)} /><p className="mt-3 text-[9px] leading-4 text-[#9aa4b0]">These values are read from your backend account data.</p></Card><Card><div className="mb-3 flex items-center gap-2"><ShieldCheck size={15} className="text-[#3b856c]" /><h2 className="text-[11px] font-bold">Approval stays with you</h2></div><p className="text-[9px] leading-5 text-[#7f8c9b]">When the connected agent proposes a supported financial action, its actual proposal will appear here with approval controls.</p></Card><Card><p className="mb-2 text-[10px] font-bold">Current account</p><ContextRow label="Currency" value={currency} /><ContextRow label="Email" value={email} /><button type="button" onClick={() => void startConversation()} disabled={busy} className="mt-3 w-full rounded-lg border border-[#e4e9ee] px-3 py-2 text-[9px] font-semibold text-[#627184] hover:bg-[#f8fafb]">Start fresh conversation</button></Card></aside>
  </div>;
}

function Message({ message }: { message: ChatMessage }) {
  const isUser = message.role === "user";
  return <div className={`flex gap-2.5 ${isUser ? "justify-end" : "justify-start"}`}>{!isUser && <span className="mt-0.5 grid size-7 shrink-0 place-items-center rounded-lg bg-[#edf6f1] text-[#28755c]"><Bot size={14} /></span>}<div className={`max-w-[85%] rounded-2xl px-3.5 py-3 text-[11px] leading-5 ${isUser ? "rounded-tr-sm bg-[#19795f] text-white" : "rounded-tl-sm border border-[#e8ebf0] bg-[#f7f8fa] text-[#526174]"}`}>{message.content}</div>{isUser && <span className="mt-0.5 grid size-7 shrink-0 place-items-center rounded-lg bg-[#f0f2f5] text-[#778395]"><UserRound size={14} /></span>}</div>;
}

function ApprovalProposal({ response, currency, onDecision, busy }: { response: AgentResponse; currency: string; onDecision: (decision: string) => void; busy: boolean }) {
  const proposal = response.proposal ?? {};
  const detailEntries = Object.entries(proposal).filter(([key, value]) => key !== "proposal_data" && value !== null && typeof value !== "object").slice(0, 5);
  const data = proposal.proposal_data && typeof proposal.proposal_data === "object" ? proposal.proposal_data as Record<string, unknown> : {};
  const details = Object.entries(data).filter(([key, value]) => key !== "user_id" && value !== null && typeof value !== "object").slice(0, 5);
  const entries = details.length ? details : detailEntries;
  const formatEntry = (key: string, value: unknown) => { const label = key.replaceAll("_", " "); const isMoney = /amount|price|income|expense/i.test(key) && value !== ""; const result = isMoney && typeof value !== "boolean" ? new Intl.NumberFormat(undefined, { style: "currency", currency, maximumFractionDigits: 2 }).format(Number(value)) : String(value); return { label, result }; };
  return <section className="max-w-[440px] rounded-2xl border border-[#eadfbd] bg-[#fffdf7] p-4"><div className="mb-2 flex items-center gap-2 text-[#9a7434]"><span className="grid size-7 place-items-center rounded-lg bg-[#fbf2dd]"><Check size={14} /></span><h2 className="text-[11px] font-bold">Approval required</h2></div>{response.final_response && <p className="mb-3 text-[10px] leading-5 text-[#687587]">{response.final_response}</p>}<dl className="space-y-2">{entries.map(([key, value]) => { const item = formatEntry(key, value); return <div key={key} className="flex justify-between gap-3 border-b border-[#f2ebdb] pb-1.5 text-[10px] last:border-0"><dt className="capitalize text-[#8b806a]">{item.label}</dt><dd className="text-right font-semibold text-[#4e5966]">{item.result}</dd></div>; })}</dl><div className="mt-4 flex gap-2"><button type="button" disabled={busy} onClick={() => onDecision("approve")} className="flex-1 rounded-lg bg-[#19795f] px-3 py-2 text-[10px] font-semibold text-white disabled:opacity-50">Approve</button><button type="button" disabled={busy} onClick={() => onDecision("reject")} className="flex-1 rounded-lg border border-[#e6d5d1] bg-white px-3 py-2 text-[10px] font-semibold text-[#a6645b] disabled:opacity-50">Reject</button></div><p className="mt-2 text-[8px] text-[#9b927f]">Your decision will be sent for this same conversation.</p></section>;
}

function ContextRow({ label, value }: { label: string; value: string }) { return <div className="flex items-center justify-between gap-3 border-b border-[#f0f2f4] py-2 last:border-0"><span className="text-[9px] text-[#909baa]">{label}</span><span className="max-w-[150px] truncate text-right text-[10px] font-semibold text-[#586678]">{value}</span></div>; }

