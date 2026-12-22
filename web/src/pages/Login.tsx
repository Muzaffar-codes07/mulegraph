import { useState, type FormEvent } from "react";
import { Navigate, useLocation, useNavigate } from "react-router-dom";
import {
  Alert,
  Button,
  Center,
  Divider,
  Group,
  Paper,
  PasswordInput,
  Stack,
  Text,
  TextInput,
  Title,
} from "@mantine/core";
import { IconAlertCircle, IconShieldCheck } from "@tabler/icons-react";

import { ApiError } from "../api/client";
import { useAuth } from "../auth/AuthContext";

export function LoginPage() {
  const { isAuthenticated, login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const from = (location.state as { from?: string } | null)?.from ?? "/alerts";

  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  if (isAuthenticated) {
    return <Navigate to={from} replace />;
  }

  const submitCredentials = async (user: string, pass: string) => {
    setError(null);
    if (!user.trim() || !pass) {
      setError("Enter both username and password.");
      return;
    }
    setSubmitting(true);
    try {
      await login(user, pass);
      navigate(from, { replace: true });
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.detail);
      } else {
        setError("Unable to reach the API. Please try again.");
      }
    } finally {
      setSubmitting(false);
    }
  };

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault();
    void submitCredentials(username, password);
  };

  const fillDemoUser = (demoUser: string, demoPass: string) => {
    setUsername(demoUser);
    setPassword(demoPass);
    setError(null);
  };

  return (
    <Center mih="100vh" bg="gray.0" p="md">
      <Paper withBorder shadow="sm" radius="md" p="xl" w="100%" maw={420}>
        <Stack gap="md">
          <Group gap="xs">
            <IconShieldCheck size={28} color="var(--mantine-color-indigo-6)" />
            <div>
              <Title order={3}>MuleGraph</Title>
              <Text size="xs" c="dimmed">
                UPI Money-Mule Detection &amp; Fund Tracing
              </Text>
            </div>
          </Group>

          {error && (
            <Alert icon={<IconAlertCircle size={16} />} color="red" variant="light" role="alert">
              {error}
            </Alert>
          )}

          <form onSubmit={handleSubmit}>
            <Stack gap="sm">
              <TextInput
                label="Username"
                placeholder="priya or admin"
                value={username}
                onChange={(e) => setUsername(e.currentTarget.value)}
                autoComplete="username"
                required
              />
              <PasswordInput
                label="Password"
                placeholder="Enter password"
                value={password}
                onChange={(e) => setPassword(e.currentTarget.value)}
                autoComplete="current-password"
                required
              />
              <Button type="submit" loading={submitting} fullWidth mt="xs">
                Sign in
              </Button>
            </Stack>
          </form>

          {import.meta.env.VITE_USE_MOCKS === "true" && (
            <>
              <Divider label="Demo accounts" labelPosition="center" />

              <Group grow>
                <Button
                  variant="light"
                  size="xs"
                  color="blue"
                  onClick={() => fillDemoUser("priya", "priya123")}
                >
                  Priya (Investigator)
                </Button>
                <Button
                  variant="light"
                  size="xs"
                  color="grape"
                  onClick={() => fillDemoUser("admin", "admin123")}
                >
                  Admin
                </Button>
              </Group>
            </>
          )}
        </Stack>
      </Paper>
    </Center>
  );
}
