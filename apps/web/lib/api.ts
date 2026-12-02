export interface HealthStatus {
  status: string;
}

export interface ReadyStatus {
  status: string;
  database_configured: boolean;
}

const API_BASE_URL = process.env.API_BASE_URL ?? "http://localhost:8000";

export function apiUrl(path: string): string {
  return `${API_BASE_URL}${path}`;
}

export async function getLiveness(signal?: AbortSignal): Promise<HealthStatus> {
  const response = await fetch(apiUrl("/health/live"), { signal });
  if (!response.ok) {
    throw new Error(`liveness check failed with status ${response.status}`);
  }
  return (await response.json()) as HealthStatus;
}

export async function getReadiness(signal?: AbortSignal): Promise<ReadyStatus> {
  const response = await fetch(apiUrl("/health/ready"), { signal });
  if (!response.ok) {
    throw new Error(`readiness check failed with status ${response.status}`);
  }
  return (await response.json()) as ReadyStatus;
}