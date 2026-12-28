"use client";

import { useCallback, useEffect, useState } from "react";
import { Bell, Check, CheckCheck, Trash2 } from "lucide-react";

import { Card, EmptyState, Notice, PageTitle } from "@/components/ui";
import { apiRequest } from "@/lib/api";
import type { Alert } from "@/lib/finance-types";

export function AlertsView() {
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [loading, setLoading] = useState(true);
  const [notice, setNotice] = useState<{ text: string; kind: "error" | "success" } | null>(null);
  const load = useCallback(async () => { try { const query = unreadOnly ? "?unread_only=true&limit=200" : "?limit=200"; setAlerts(await apiRequest<Alert[]>(`/alerts${query}`)); } catch (error) { setNotice({ text: error instanceof Error ? error.message : "Could not load alerts.", kind: "error" }); } finally { setLoading(false); } }, [unreadOnly]);
  // Client-authenticated data is fetched after mount; state changes happen after the network request resolves.
  // eslint-disable-next-line react-hooks/set-state-in-effect
  useEffect(() => { void load(); }, [load]);
  async function markRead(alert: Alert, isRead: boolean) { try { const updated = await apiRequest<Alert>(`/alerts/${alert.id}`, { method: "PATCH", body: JSON.stringify({ is_read: isRead }) }); setAlerts((items) => items.map((item) => item.id === updated.id ? updated : item)); } catch (error) { setNotice({ text: error instanceof Error ? error.message : "Could not update alert.", kind: "error" }); } }
  async function remove(alert: Alert) { try { await apiRequest<void>(`/alerts/${alert.id}`, { method: "DELETE" }); setAlerts((items) => items.filter((item) => item.id !== alert.id)); setNotice({ text: "Alert deleted.", kind: "success" }); } catch (error) { setNotice({ text: error instanceof Error ? error.message : "Could not delete alert.", kind: "error" }); } }
  const unread = alerts.filter((alert) => !alert.is_read).length;
  return <>
    <PageTitle title="Alerts" description="Notifications recorded by your finance system and spending watch workflow." action={<button type="button" onClick={() => setUnreadOnly((value) => !value)} className={`rounded-xl border px-3.5 py-2.5 text-[11px] font-semibold ${unreadOnly ? "border-[#b8d9ca] bg-[#edf7f1] text-[#276d54]" : "border-[#dfe5eb] bg-white text-[#586678]"}`}>{unreadOnly ? "Showing unread" : "Show unread only"}</button>} />
    {notice && <Notice kind={notice.kind}>{notice.text}</Notice>}
    <Card><div className="mb-4 flex items-center gap-2"><Bell size={15} className="text-[#748293]" /><p className="text-[11px] font-semibold text-[#566477]">{unread} unread · {alerts.length} shown</p></div>{loading ? <p className="py-8 text-center text-[11px] text-[#8994a2]">Loading alerts…</p> : alerts.length === 0 ? <EmptyState title="No alerts to show" detail={unreadOnly ? "You have no unread alerts." : "Alerts will appear here when created by the backend or spending watch workflow."} /> : <div className="space-y-2">{alerts.map((alert) => <article key={alert.id} className={`rounded-xl border p-4 ${alert.is_read ? "border-[#edf0f3] bg-white" : "border-[#d9eae2] bg-[#f8fcf9]"}`}><div className="flex items-start gap-3"><span className={`mt-0.5 size-2 shrink-0 rounded-full ${alert.is_read ? "bg-[#d2d9df]" : "bg-[#4d9b7a]"}`} /><div className="min-w-0 flex-1"><div className="flex flex-wrap items-center gap-2"><h2 className="text-[12px] font-bold">{alert.title}</h2><span className="rounded-full bg-[#f1f4f6] px-2 py-0.5 text-[9px] capitalize text-[#738092]">{alert.alert_type.replaceAll("_", " ")}</span>{!alert.is_read && <span className="text-[9px] font-semibold text-[#398365]">New</span>}</div><p className="mt-1.5 text-[11px] leading-5 text-[#6f7c8c]">{alert.message}</p><p className="mt-2 text-[9px] text-[#9aa4b0]">{new Date(alert.created_at).toLocaleString()}</p></div><div className="flex gap-1">{!alert.is_read && <button type="button" onClick={() => void markRead(alert, true)} aria-label="Mark alert read" className="rounded-lg p-2 text-[#54846c] hover:bg-[#ebf5ef]"><Check size={14} /></button>}{alert.is_read && <button type="button" onClick={() => void markRead(alert, false)} aria-label="Mark alert unread" className="rounded-lg p-2 text-[#778395] hover:bg-[#f3f5f7]"><CheckCheck size={14} /></button>}<button type="button" onClick={() => void remove(alert)} aria-label="Delete alert" className="rounded-lg p-2 text-[#ad7772] hover:bg-[#fff2f0]"><Trash2 size={14} /></button></div></div></article>)}</div>}</Card>
    <p className="mt-4 text-[9px] text-[#9ba4b0]">Alerts are displayed from persisted backend records; this page does not invent alerts.</p>
  </>;
}

