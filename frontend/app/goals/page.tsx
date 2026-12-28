import { Suspense } from "react";

import { WorkspaceShell } from "@/components/workspace-shell";
import { WorkspaceLoading } from "@/components/workspace-loading";
import { requireUser } from "@/lib/supabase/session";
import { GoalsView } from "./goals-view";

export default function GoalsPage() {
  return <Suspense fallback={<WorkspaceLoading />}><GoalsContent /></Suspense>;
}

async function GoalsContent() {
  const user = await requireUser();
  return <WorkspaceShell email={user.email ?? ""} active="/goals" eyebrow="Savings goals"><GoalsView /></WorkspaceShell>;
}
