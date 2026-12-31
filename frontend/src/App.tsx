// SPDX-License-Identifier: AGPL-3.0-only
import { HashRouter, Navigate, Route, Routes } from "react-router";
import { CasePage } from "@/features/cases/CasePage";
import { CasesPage } from "@/features/cases/CasesPage";
import { NewCaseFriendsPage } from "@/features/cases/NewCaseFriendsPage";
import { NewCasePage } from "@/features/cases/NewCasePage";
import { SuspectVoicePage } from "@/features/cases/SuspectVoicePage";
import { WatchedPage } from "@/features/cases/WatchedPage";
import { AddDemosPage } from "@/features/compare/AddDemosPage";
import { ChoosePlayersPage } from "@/features/compare/ChoosePlayersPage";
import { ResultPage } from "@/features/compare/ResultPage";
import { UploadsProvider } from "@/features/compare/UploadsProvider";
import { SettingsPage } from "@/features/settings/SettingsPage";
import { AppLayout } from "@/layout/AppLayout";

export default function App() {
  return (
    <UploadsProvider>
      <HashRouter>
        <Routes>
          <Route element={<AppLayout />}>
            <Route index element={<AddDemosPage />} />
            <Route path="/players" element={<ChoosePlayersPage />} />
            <Route path="/result" element={<ResultPage />} />
            <Route path="/cases" element={<CasesPage />} />
            <Route path="/cases/new" element={<NewCasePage />} />
            <Route path="/cases/new/friends" element={<NewCaseFriendsPage />} />
            <Route path="/cases/:id" element={<CasePage />} />
            <Route path="/cases/:id/watched" element={<WatchedPage />} />
            <Route
              path="/cases/:id/voice/:guid"
              element={<SuspectVoicePage />}
            />
            <Route path="/settings" element={<SettingsPage />} />
            {/* Old bookmarks. "/overview" and "/voice" lead home. */}
            <Route path="/friends" element={<Navigate to="/cases" replace />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Route>
        </Routes>
      </HashRouter>
    </UploadsProvider>
  );
}
