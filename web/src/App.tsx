import type { ReactElement } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { Alert, Card, Title } from "@mantine/core";
import { IconLock } from "@tabler/icons-react";

import { AuthProvider, useAuth } from "./auth/AuthContext";
import { AppLayout } from "./components/AppLayout";
import { AccountPage } from "./pages/Account";
import { AlertsPage } from "./pages/Alerts";
import { LoginPage } from "./pages/Login";
import { PlaceholderPage } from "./pages/PlaceholderPage";
import { TracePage } from "./pages/Trace";

function RequireAuth({ children }: { children: ReactElement }) {
  const { isAuthenticated } = useAuth();
  const location = useLocation();

  if (!isAuthenticated) {
    return <Navigate to="/login" state={{ from: location.pathname }} replace />;
  }
  return children;
}

function RequireAdmin({ children }: { children: ReactElement }) {
  const { user } = useAuth();
  if (user?.role !== "admin") {
    return (
      <Card withBorder radius="md" p="lg" maw={560}>
        <Title order={4} mb="sm">
          Admin Access Required
        </Title>
        <Alert icon={<IconLock size={16} />} color="red" variant="light" role="alert">
          Only administrators can open Settings.
        </Alert>
      </Card>
    );
  }
  return children;
}

export function App() {
  return (
    <AuthProvider>
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route
          element={
            <RequireAuth>
              <AppLayout />
            </RequireAuth>
          }
        >
          <Route index element={<Navigate to="/alerts" replace />} />
          <Route path="/alerts" element={<AlertsPage />} />
          <Route path="/accounts/:id" element={<AccountPage />} />
          <Route path="/trace/:complaintId" element={<TracePage />} />
          <Route
            path="/complaints"
            element={
              <PlaceholderPage
                title="Complaints"
                description="Victim scam complaints ready to trace forward through the payment network."
                ticket="#66"
              />
            }
          />
          <Route
            path="/replay"
            element={
              <PlaceholderPage
                title="Replay"
                description="Live playback of a simulated test day with queue updates and reveal."
                ticket="#43"
              />
            }
          />
          <Route
            path="/results"
            element={
              <PlaceholderPage
                title="Results"
                description="MuleGraph vs baselines across difficulty levels and experiment metrics."
                ticket="#72"
              />
            }
          />
          <Route
            path="/settings"
            element={
              <RequireAdmin>
                <PlaceholderPage
                  title="Settings"
                  description="Switch active dataset level and reset case data."
                  ticket="#61"
                />
              </RequireAdmin>
            }
          />
        </Route>
        <Route path="*" element={<Navigate to="/alerts" replace />} />
      </Routes>
    </AuthProvider>
  );
}
