import { lazy, Suspense } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { Toaster } from "@/components/ui/sonner";
import { GhlEmailAutoLogin } from "@/components/GhlEmailAutoLogin";
import {
  RequireAdmin,
  RequireAuth,
  RequireNotDisplay,
  RequireScoreboardAccess,
} from "@/components/RequireAuth";
import { getSession, isDisplaySession } from "@/lib/api";
import AdminLayout from "@/pages/AdminLayout";
import TvLayout from "@/pages/TvLayout";
import DashboardPage from "@/pages/DashboardPage";
import ScoreboardPage from "@/pages/ScoreboardPage";
import AnnouncementsPage from "@/pages/AnnouncementsPage";
import PayrollsPage from "@/pages/PayrollsPage";
import ContractorPayPage from "@/pages/ContractorPayPage";
import MySchedulePage from "@/pages/MySchedulePage";
import CalendarPage from "@/pages/CalendarPage";
import ResourcesPage from "@/pages/ResourcesPage";
import DataPage from "@/pages/DataPage";
import SettingsPage from "@/pages/SettingsPage";
import ProfilePage from "@/pages/ProfilePage";
import FormsPage from "@/pages/FormsPage";
import QuickEntryPage from "@/pages/QuickEntryPage";
import FormSubmissionsPage from "@/pages/FormSubmissionsPage";
import SubmissionRedirectPage from "@/pages/SubmissionRedirectPage";
import PublicFormPage from "@/pages/PublicFormPage";
import LoginPage from "@/pages/LoginPage";
import SetPasswordPage from "@/pages/SetPasswordPage";

function HomeRedirect() {
  const location = useLocation();
  const to = isDisplaySession(getSession()) ? "/tv/scoreboard" : "/admin/dashboard";
  return <Navigate to={`${to}${location.search}`} replace />;
}

// Loaded only when opened: it brings the chart library, which most pages don't need.
// After a deploy the old file is gone; a tab opened before it reloads once to get the new one.
const RatingsPage = lazy(() =>
  import("@/pages/RatingsPage")
    .then((m) => {
      sessionStorage.removeItem("hub-chunk-reload");
      return m;
    })
    .catch((err) => {
      if (!sessionStorage.getItem("hub-chunk-reload")) {
        sessionStorage.setItem("hub-chunk-reload", "1");
        window.location.reload();
        return new Promise<never>(() => {});
      }
      throw err;
    }),
);

export default function App() {
  return (
    <>
      <GhlEmailAutoLogin>
        <Routes>
          <Route path="/" element={<HomeRedirect />} />
          <Route path="/login" element={<LoginPage />} />
          <Route path="/set-password" element={<SetPasswordPage />} />
          <Route path="/forms/:slug" element={<PublicFormPage />} />

          <Route element={<RequireAuth />}>
            <Route element={<RequireScoreboardAccess />}>
              <Route path="/tv/scoreboard" element={<TvLayout />}>
                <Route index element={<ScoreboardPage />} />
              </Route>
            </Route>
            <Route element={<RequireNotDisplay />}>
              <Route path="/admin" element={<AdminLayout />}>
                <Route index element={<Navigate to="dashboard" replace />} />
                <Route path="dashboard" element={<DashboardPage />} />
                <Route path="payrolls" element={<PayrollsPage />} />
                <Route path="calendar" element={<CalendarPage />} />
                <Route path="my-schedule" element={<MySchedulePage />} />
                <Route
                  path="ratings"
                  element={
                    <Suspense fallback={<p className="text-sm text-muted-foreground">Loading…</p>}>
                      <RatingsPage />
                    </Suspense>
                  }
                />
                <Route path="announcements" element={<AnnouncementsPage />} />
                <Route path="resources" element={<ResourcesPage />} />
                <Route path="profile" element={<ProfilePage />} />
                <Route element={<RequireAdmin />}>
                  <Route path="quick-entry" element={<QuickEntryPage />} />
                  <Route path="scoreboard" element={<ScoreboardPage />} />
                  <Route path="contractor-pay" element={<ContractorPayPage />} />
                  <Route path="data" element={<DataPage />} />
                  <Route path="settings" element={<SettingsPage />} />
                  <Route path="forms" element={<FormsPage />} />
                  <Route path="forms/:formId/submissions" element={<FormSubmissionsPage />} />
                  <Route path="submissions/:submissionId" element={<SubmissionRedirectPage />} />
                </Route>
              </Route>
            </Route>
          </Route>

          <Route path="*" element={<HomeRedirect />} />
        </Routes>
      </GhlEmailAutoLogin>
      <Toaster />
    </>
  );
}
