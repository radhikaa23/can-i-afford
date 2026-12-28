import { Suspense } from "react";

import { WorkspaceShell } from "@/components/workspace-shell";
import { WorkspaceLoading } from "@/components/workspace-loading";
import { requireUser } from "@/lib/supabase/session";
import { SettingsView } from "./settings-view";

export default function SettingsPage() {
  return <Suspense fallback={<WorkspaceLoading />}><SettingsContent /></Suspense>;
}

async function SettingsContent() {
  const user = await requireUser();
  return <WorkspaceShell email={user.email ?? ""} active="/settings" eyebrow="Settings"><SettingsView email={user.email ?? ""} /></WorkspaceShell>;
}
