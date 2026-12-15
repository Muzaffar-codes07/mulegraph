import { useEffect, useState } from "react";

const API_URL = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

type ApiStatus = "checking" | "up" | "down";

const MESSAGES: Record<ApiStatus, string> = {
  checking: "Checking the API…",
  up: "The API is running.",
  down: "The API is not reachable.",
};

// A placeholder that proves web and API can talk. The login and alerts pages replace it.
export function App() {
  const [status, setStatus] = useState<ApiStatus>("checking");

  useEffect(() => {
    fetch(`${API_URL}/health`)
      .then((response) => setStatus(response.ok ? "up" : "down"))
      .catch(() => setStatus("down"));
  }, []);

  return (
    <main>
      <h1>MuleGraph</h1>
      <p role="status">{MESSAGES[status]}</p>
    </main>
  );
}
