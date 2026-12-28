import { Suspense } from "react";

import { WorkspaceShell } from "@/components/workspace-shell";
import { WorkspaceLoading } from "@/components/workspace-loading";
import { requireUser } from "@/lib/supabase/session";
import { AlertsView } from "./alerts-view";

export default function AlertsPage() {
  return <Suspense fallback={<WorkspaceLoading />}><AlertsContent /></Suspense>;
}

async function AlertsContent() {
  const user = await requireUser();
  return <WorkspaceShell email={user.email ?? ""} active="/alerts" eyebrow="Alerts"><AlertsView /></WorkspaceShell>;
}
