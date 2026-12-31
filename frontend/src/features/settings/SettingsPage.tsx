// SPDX-License-Identifier: AGPL-3.0-only
import { PageHeading } from "@/components/PageHeading";
import { AutomaticChecks } from "./AutomaticChecks";
import { DiscordAlerts } from "./DiscordAlerts";
import { VoiceRemoval } from "./VoiceRemoval";

export function SettingsPage() {
  return (
    <div className="settings">
      <PageHeading title="Settings">Settings</PageHeading>
      <AutomaticChecks />
      <DiscordAlerts />
      <VoiceRemoval />
    </div>
  );
}
