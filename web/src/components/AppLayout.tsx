import { useEffect, useState } from "react";
import { NavLink as RouterNavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import {
  ActionIcon,
  AppShell,
  Badge,
  Burger,
  Button,
  Group,
  NavLink,
  Stack,
  Text,
  Title,
} from "@mantine/core";
import { useDisclosure } from "@mantine/hooks";
import {
  IconAlertTriangle,
  IconChartBar,
  IconFileSearch,
  IconLogout,
  IconPlayerPlay,
  IconSettings,
  IconShieldCheck,
} from "@tabler/icons-react";

import { fetchHealth, isMockMode } from "../api/client";
import type { HealthResponse } from "../api/types";
import { useAuth } from "../auth/AuthContext";

interface NavItem {
  to: string;
  label: string;
  icon: typeof IconAlertTriangle;
  adminOnly?: boolean;
}

const NAV_ITEMS: NavItem[] = [
  { to: "/alerts", label: "Alert Queue", icon: IconAlertTriangle },
  { to: "/complaints", label: "Complaints & Trace", icon: IconFileSearch },
  { to: "/replay", label: "Day Replay", icon: IconPlayerPlay },
  { to: "/results", label: "Results", icon: IconChartBar },
  { to: "/settings", label: "Settings", icon: IconSettings, adminOnly: true },
];

export function AppLayout() {
  const [opened, { toggle, close }] = useDisclosure();
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthError, setHealthError] = useState(false);
  const { user, logout } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();

  useEffect(() => {
    let active = true;
    fetchHealth()
      .then((res) => {
        if (active) {
          setHealth(res);
          setHealthError(false);
        }
      })
      .catch(() => {
        if (active) {
          setHealthError(true);
        }
      });
    return () => {
      active = false;
    };
  }, []);

  const handleLogout = () => {
    logout();
    navigate("/login");
  };

  const visibleNav = NAV_ITEMS.filter((item) => !item.adminOnly || user?.role === "admin");

  return (
    <AppShell
      header={{ height: 56 }}
      navbar={{ width: 220, breakpoint: "sm", collapsed: { mobile: !opened } }}
      padding="md"
    >
      <AppShell.Header px="md">
        <Group h="100%" justify="space-between" wrap="nowrap">
          <Group gap="sm" wrap="nowrap">
            <Burger opened={opened} onClick={toggle} hiddenFrom="sm" size="sm" aria-label="Menu" />
            <IconShieldCheck size={22} color="var(--mantine-color-indigo-6)" />
            <Title order={4} style={{ letterSpacing: "-0.02em" }}>
              MuleGraph
            </Title>
            <Badge variant="light" color="indigo" size="sm">
              {health?.level ? `Level ${health.level}` : "Level 3"}
              {isMockMode() ? " · Mock" : ""}
            </Badge>
            <Badge
              variant="dot"
              color={healthError ? "red" : health ? "teal" : "gray"}
              size="sm"
            >
              {healthError ? "API Offline" : health ? "API Ready" : "Checking API"}
            </Badge>
          </Group>

          <Group gap="sm" wrap="nowrap">
            {user && (
              <Group gap="xs" wrap="nowrap">
                <Text size="sm" fw={500}>
                  {user.name}
                </Text>
                <Badge
                  size="sm"
                  variant="outline"
                  color={user.role === "admin" ? "grape" : "blue"}
                >
                  {user.role === "admin" ? "Admin" : "Investigator"}
                </Badge>
              </Group>
            )}
            <Button
              variant="subtle"
              color="gray"
              size="xs"
              leftSection={<IconLogout size={15} />}
              onClick={handleLogout}
              visibleFrom="xs"
            >
              Logout
            </Button>
            <ActionIcon
              variant="subtle"
              color="gray"
              onClick={handleLogout}
              hiddenFrom="xs"
              aria-label="Logout"
            >
              <IconLogout size={16} />
            </ActionIcon>
          </Group>
        </Group>
      </AppShell.Header>

      <AppShell.Navbar p="sm">
        <Stack gap={4}>
          <Text size="xs" fw={600} c="dimmed" tt="uppercase" px="xs" mb={4}>
            Workbench
          </Text>
          {visibleNav.map((item) => {
            const Icon = item.icon;
            const active =
              location.pathname === item.to ||
              (item.to === "/alerts" && location.pathname.startsWith("/accounts/")) ||
              (item.to === "/complaints" && location.pathname.startsWith("/trace/"));
            return (
              <NavLink
                key={item.to}
                component={RouterNavLink}
                to={item.to}
                label={item.label}
                leftSection={<Icon size={17} />}
                active={active}
                onClick={close}
              />
            );
          })}
        </Stack>
      </AppShell.Navbar>

      <AppShell.Main bg="gray.0">
        <Outlet />
      </AppShell.Main>
    </AppShell>
  );
}
