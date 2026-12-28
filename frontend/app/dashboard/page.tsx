import { Suspense } from "react";

import { WorkspaceShell } from "@/components/workspace-shell";
import { WorkspaceLoading } from "@/components/workspace-loading";
import { requireUser } from "@/lib/supabase/session";
import { DashboardView } from "./dashboard-view";

export default function DashboardPage() {
  return <Suspense fallback={<WorkspaceLoading />}><DashboardContent /></Suspense>;
}

async function DashboardContent() {
  const user = await requireUser();
  return <WorkspaceShell email={user.email ?? ""} active="/dashboard" eyebrow="Dashboard"><DashboardView /></WorkspaceShell>;
}
