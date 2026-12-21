/**
 * Zugang zum Server (Audit 21.12.2026, Teil C — siehe docs/ZUGANG.md).
 *
 * Zwei Arten, das Dashboard anzumelden:
 *  - Admin mit Passwort: Sitzung (JWT, höchstens 8 h). Liegt im
 *    sessionStorage — mit dem Schließen des Browsers ist sie weg.
 *  - Display koppeln: Einmal-Code gegen ein Geräte-Token. Für den Bildschirm
 *    an der Wand, der dauerhaft angemeldet bleiben soll. Liegt im
 *    localStorage und lässt sich vom Admin einzeln widerrufen.
 */

const API_BASE = process.env.NEXT_PUBLIC_API_URL || '/fruelage';
const SCHLUESSEL = 'fws_token';

export type Rolle = 'lesen' | 'einsatz' | 'admin';
export const ROLLEN: Rolle[] = ['lesen', 'einsatz', 'admin'];

export const ROLLEN_NAME: Record<string, string> = {
  lesen: 'Lesen',
  einsatz: 'Einsatz',
  admin: 'Admin',
};

export function rolleReicht(hat: string | null | undefined, braucht: Rolle): boolean {
  const a = ROLLEN.indexOf((hat || '') as Rolle);
  return a >= 0 && a >= ROLLEN.indexOf(braucht);
}

export interface Zugang {
  angemeldet: boolean;
  modus?: 'offen' | 'uebergang' | 'pflicht' | string;
  rolle?: Rolle;
  wer?: string;
  art?: string;
  geraet_id?: number | null;
}

/** Event, mit dem sich alle Teile über einen geänderten Zugang verständigen. */
export const ZUGANG_EVENT = 'fws-zugang';

function melden() {
  if (typeof window !== 'undefined') window.dispatchEvent(new Event(ZUGANG_EVENT));
}

function sicher<T>(f: () => T, sonst: T): T {
  try {
    return f();
  } catch {
    // Speicher gesperrt (privates Fenster, Richtlinie): wie ohne Token.
    return sonst;
  }
}

export function getToken(): string | null {
  if (typeof window === 'undefined') return null;
  return sicher(() => sessionStorage.getItem(SCHLUESSEL), null)
      ?? sicher(() => localStorage.getItem(SCHLUESSEL), null);
}

/** `dauerhaft`: Geräte-Token des Displays. Sonst nur für diese Sitzung. */
export function setToken(token: string, dauerhaft: boolean) {
  sicher(() => {
    sessionStorage.removeItem(SCHLUESSEL);
    localStorage.removeItem(SCHLUESSEL);
    (dauerhaft ? localStorage : sessionStorage).setItem(SCHLUESSEL, token);
  }, undefined);
  melden();
}

export function clearToken() {
  sicher(() => {
    sessionStorage.removeItem(SCHLUESSEL);
    localStorage.removeItem(SCHLUESSEL);
  }, undefined);
  melden();
}

/** Ist das gespeicherte Token ein Geräte-Token (Display) statt einer Sitzung? */
export function istGeraeteToken(): boolean {
  return (getToken() || '').startsWith('fws_');
}

/** Der Server hat uns abgewiesen (401 / WS 4401): Token verwerfen. */
export function abgewiesen() {
  if (getToken()) clearToken();
  else melden();
}

export async function fetchZugang(): Promise<Zugang | null> {
  const token = getToken();
  try {
    const res = await fetch(`${API_BASE}/api/auth/ich`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
      cache: 'no-store',
    });
    if (res.status === 401) {
      // Mit Token: abgelaufene Sitzung oder gesperrtes Display. Token weg
      // und ohne nachfragen — so erfahren wir den echten Modus.
      if (token) {
        clearToken();
        return fetchZugang();
      }
      // Ohne Token lässt nur der Modus "pflicht" diese Abfrage nicht durch.
      return { angemeldet: false, modus: 'pflicht' };
    }
    if (!res.ok) return null;
    return (await res.json()) as Zugang;
  } catch {
    return null;
  }
}

export class AnmeldeFehler extends Error {}

function wartezeit(res: Response): string {
  const s = parseInt(res.headers.get('Retry-After') || '', 10);
  if (!s || isNaN(s)) return 'später';
  const min = Math.ceil(s / 60);
  return min <= 1 ? 'in einer Minute' : `in ${min} Minuten`;
}

/** Admin-Anmeldung mit Benutzername und Passwort. */
export async function anmelden(benutzer: string, passwort: string): Promise<void> {
  let res: Response;
  try {
    res = await fetch(`${API_BASE}/api/auth/token`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
      body: new URLSearchParams({ username: benutzer, password: passwort }).toString(),
    });
  } catch {
    throw new AnmeldeFehler('Server nicht erreichbar');
  }
  if (res.status === 401) throw new AnmeldeFehler('Benutzername oder Passwort falsch');
  if (res.status === 429) {
    throw new AnmeldeFehler(`Zu viele Fehlversuche — Anmeldung gesperrt, wieder möglich ${wartezeit(res)}`);
  }
  if (!res.ok) throw new AnmeldeFehler(`Anmeldung fehlgeschlagen (${res.status})`);
  const d = await res.json();
  if (!d.access_token) throw new AnmeldeFehler('Server hat keine Sitzung geliefert');
  setToken(d.access_token, false);
}

/** Display mit einem Einmal-Code koppeln. */
export async function displayKoppeln(code: string, name: string): Promise<Rolle> {
  let res: Response;
  try {
    res = await fetch(`${API_BASE}/api/auth/geraet`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ code: normiereCode(code) ?? code, name }),
    });
  } catch {
    throw new AnmeldeFehler('Server nicht erreichbar');
  }
  if (res.status === 401) throw new AnmeldeFehler('Code ungültig, abgelaufen oder schon benutzt');
  if (res.status === 429) {
    throw new AnmeldeFehler(`Zu viele Fehlversuche — wieder möglich ${wartezeit(res)}`);
  }
  if (res.status === 422) throw new AnmeldeFehler('Code oder Name unvollständig');
  if (!res.ok) throw new AnmeldeFehler(`Kopplung fehlgeschlagen (${res.status})`);
  const d = await res.json();
  if (!d.token) throw new AnmeldeFehler('Server hat kein Token geliefert');
  setToken(d.token, true);
  return d.rolle as Rolle;
}

const CODE_ZEICHEN = 'ABCDEFGHJKMNPQRSTUVWXYZ23456789';

/** Code oder ganzer QR-Inhalt ("fws-koppeln:<server>#CODE") → "ABCD-EFGH". */
export function normiereCode(eingabe: string): string | null {
  let s = eingabe.trim();
  const raute = s.lastIndexOf('#');
  if (s.toLowerCase().startsWith('fws-koppeln:') && raute >= 0) s = s.slice(raute + 1);
  const roh = s.toUpperCase().split('').filter((c) => CODE_ZEICHEN.includes(c)).join('');
  return roh.length === 8 ? `${roh.slice(0, 4)}-${roh.slice(4)}` : null;
}
