import type { ReactElement } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { Alert, Card, Title } from "@mantine/core";
import { IconLock } from "@tabler/icons-react";

import { AuthProvider, useAuth } from "./auth/AuthContext";
import { AppLayout } from "./components/AppLayout";
import { AlertsPage } from "./pages/Alerts";
import { LoginPage } from "./pages/Login";
import { PlaceholderPage } from "./pages/PlaceholderPage";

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
        <Alert icon={<IconLock size={16} />} color="red" variant="light">
          Only administrators can switch dataset levels or reset case data.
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
          <Route
            path="/accounts/:id"
            element={
              <PlaceholderPage
                title="Account Investigation"
                description="Profile, 2-hop payment graph, SHAP plain-English reasons, and case actions."
                ticket="B08 / B17"
                owner="Bhanu"
              />
            }
          />
          <Route
            path="/complaints"
            element={
              <PlaceholderPage
                title="Complaints"
                description="Victim scam complaints ready to trace forward through the payment network."
                ticket="B21 / B23"
                owner="Saharsha & Bhanu"
              />
            }
          />
          <Route
            path="/trace/:complaintId"
            element={
              <PlaceholderPage
                title="Follow the Money — Trace"
                description="Sankey flow diagram, recoverable freeze list, and PDF/CSV export."
                ticket="B23 / B28"
                owner="Bhanu"
              />
            }
          />
          <Route
            path="/replay"
            element={
              <PlaceholderPage
                title="Day Replay"
                description="Live-style WebSocket playback of a simulated test day with queue filling and final reveal."
                ticket="B24"
                owner="Saharsha"
              />
            }
          />
          <Route
            path="/results"
            element={
              <PlaceholderPage
                title="Experiments & Results"
                description="MuleGraph vs baselines across difficulty levels 1-5, tracing accuracy, blind spot, and AMLworld."
                ticket="B27 / B32"
                owner="Bhanu"
              />
            }
          />
          <Route
            path="/settings"
            element={
              <RequireAdmin>
                <PlaceholderPage
                  title="Demo Settings"
                  description="Switch active difficulty level (1-5) and reset case actions and audit logs."
                  ticket="B29"
                  owner="Saharsha"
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
