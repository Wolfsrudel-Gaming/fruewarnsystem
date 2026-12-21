import { getToken, abgewiesen } from './zugang';

const API_BASE = process.env.NEXT_PUBLIC_API_URL || '/fruelage';

/** Fehler mit HTTP-Status, damit die Oberfläche 403 von "Server weg" trennen kann. */
export class ApiFehler extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

export function fehlerText(e: unknown, sonst: string): string {
  if (e instanceof ApiFehler) {
    if (e.status === 401) return 'Nicht angemeldet — bitte anmelden';
    if (e.status === 403) return 'Keine Berechtigung — dafür ist eine höhere Rolle nötig';
    if (e.status === 429) return 'Zu viele Versuche — bitte später erneut';
  }
  return sonst;
}

export async function apiFetch<T>(path: string, options?: RequestInit): Promise<T> {
  const token = getToken();
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    ...(options?.headers as Record<string, string> || {}),
  };
  if (token) {
    headers['Authorization'] = `Bearer ${token}`;
  }

  const res = await fetch(`${API_BASE}${path}`, { ...options, headers });
  if (res.status === 401) {
    // Sitzung abgelaufen, Display gesperrt oder Anmeldung Pflicht: Die
    // Seite zeigt daraufhin die Anmeldung.
    abgewiesen();
  }
  if (!res.ok) {
    throw new ApiFehler(res.status, `API error: ${res.status} ${res.statusText}`);
  }
  return res.json();
}

export function getWsUrl(): string {
  if (typeof window === 'undefined') return '';
  const wsBase = process.env.NEXT_PUBLIC_WS_URL;
  if (wsBase) return wsBase;
  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  return `${protocol}//${window.location.host}/fruelage/ws`;
}
