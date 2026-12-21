'use client';

import { useCallback, useEffect, useState } from 'react';
import { apiFetch, fehlerText } from '@/lib/api';
import { ROLLEN, ROLLEN_NAME, type Rolle } from '@/lib/zugang';

/**
 * Zugänge verwalten (nur Admin): Kopplungscodes für Handys und Displays
 * erzeugen, Geräte einzeln sperren, Protokoll der schreibenden Zugriffe.
 * Vorher ging das nur per Kommandozeile auf dem Server.
 */

interface Kopplung {
  code: string;
  rolle: Rolle;
  gueltig_bis: string;
  gueltig_minuten: number;
  server: string;
  qr_inhalt: string;
}

interface Geraet {
  id: number;
  name: string;
  rolle: Rolle;
  erstellt_am: string | null;
  erstellt_von: string | null;
  zuletzt_genutzt: string | null;
  widerrufen: boolean;
}

interface Eintrag {
  zeitpunkt: string | null;
  wer: string | null;
  rolle: string | null;
  geraet_id: number | null;
  methode: string;
  pfad: string;
  status: number;
  ip: string | null;
}

type Reiter = 'koppeln' | 'geraete' | 'protokoll';

/** Der Server liefert UTC ohne Zonenangabe. */
function datum(iso: string | null): Date | null {
  if (!iso) return null;
  return new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(iso) ? iso : `${iso}Z`);
}

function zeit(iso: string | null): string {
  const d = datum(iso);
  if (!d) return '–';
  return d.toLocaleString('de-DE', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });
}

const ROLLEN_HINWEIS: Record<Rolle, string> = {
  lesen: 'Lage und Alarme sehen',
  einsatz: 'zusätzlich quittieren, Rückmeldung geben, Einsätze melden',
  admin: 'alles, auch Schwellwerte und Zugänge',
};

const knopf: React.CSSProperties = {
  padding: '8px 14px', borderRadius: 8, border: '1px solid #333', background: '#1f1f1f',
  color: '#ddd', fontSize: 12.5, fontWeight: 600, cursor: 'pointer',
};

async function kopieren(text: string) {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    return false;
  }
}

function Koppeln() {
  const [rolle, setRolle] = useState<Rolle>('einsatz');
  const [name, setName] = useState('');
  const [k, setK] = useState<Kopplung | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);
  const [kopiert, setKopiert] = useState<string | null>(null);
  const [jetzt, setJetzt] = useState(Date.now());

  useEffect(() => {
    const t = setInterval(() => setJetzt(Date.now()), 1000);
    return () => clearInterval(t);
  }, []);

  const erzeugen = async () => {
    setFehler(null);
    setKopiert(null);
    try {
      setK(await apiFetch<Kopplung>('/api/auth/kopplung', {
        method: 'POST',
        body: JSON.stringify({ rolle, name: name.trim() || null }),
      }));
    } catch (e) {
      setFehler(fehlerText(e, 'Code konnte nicht erzeugt werden'));
    }
  };

  const rest = k ? Math.max(0, Math.floor(((datum(k.gueltig_bis)?.getTime() ?? 0) - jetzt) / 1000)) : 0;

  return (
    <div>
      <div style={{ fontSize: 12.5, color: '#999', lineHeight: 1.55, marginBottom: 14 }}>
        Ein Code koppelt genau <strong style={{ color: '#ccc' }}>ein</strong> Handy oder Display.
        In der App: <em>Mehr → Einstellungen → Zugang → Gerät koppeln</em>. Am Display:
        <em> Anmelden → Display koppeln</em>.
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 8 }}>
        {ROLLEN.map((r) => (
          <button
            key={r}
            type="button"
            onClick={() => setRolle(r)}
            style={{
              textAlign: 'left', padding: '10px 12px', borderRadius: 10, cursor: 'pointer',
              background: rolle === r ? '#2a1212' : '#141414',
              border: `1px solid ${rolle === r ? '#e81e1e' : '#262626'}`,
            }}
          >
            <div style={{ fontSize: 13, fontWeight: 700, color: rolle === r ? '#ff6b6b' : '#ddd' }}>{ROLLEN_NAME[r]}</div>
            <div style={{ fontSize: 11, color: '#777', marginTop: 2, lineHeight: 1.35 }}>{ROLLEN_HINWEIS[r]}</div>
          </button>
        ))}
      </div>

      <div style={{ display: 'flex', gap: 8, marginTop: 12 }}>
        <input
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="Name (optional), z. B. Handy Wachleiter"
          style={{
            flex: 1, background: '#0f0f0f', border: '1px solid #2a2a2a', borderRadius: 8,
            padding: '9px 12px', color: '#e7e7e7', fontSize: 13,
          }}
        />
        <button type="button" onClick={erzeugen} style={{ ...knopf, background: '#e81e1e', border: 'none', color: '#fff' }}>
          Code erzeugen
        </button>
      </div>

      {fehler && <div role="alert" style={{ color: '#ff6b6b', fontSize: 13, marginTop: 12 }}>⚠ {fehler}</div>}

      {k && (
        <div style={{ marginTop: 18, padding: 18, borderRadius: 12, background: '#101010', border: '1px solid #2a2a2a', textAlign: 'center' }}>
          <div className="lbl" style={{ marginBottom: 8 }}>Kopplungscode · Rolle {ROLLEN_NAME[k.rolle]}</div>
          <div
            className="mono"
            data-testid="kopplungscode"
            style={{ fontSize: 40, fontWeight: 800, letterSpacing: 6, color: rest > 0 ? '#fff' : '#555' }}
          >
            {k.code}
          </div>
          <div style={{ fontSize: 12.5, marginTop: 6, color: rest > 60 ? '#888' : '#f97316' }}>
            {rest > 0
              ? `gültig noch ${Math.floor(rest / 60)}:${String(rest % 60).padStart(2, '0')} min · nur einmal einlösbar`
              : 'abgelaufen — neuen Code erzeugen'}
          </div>
          <div style={{ display: 'flex', gap: 8, justifyContent: 'center', marginTop: 14, flexWrap: 'wrap' }}>
            <button type="button" style={knopf} onClick={async () => setKopiert((await kopieren(k.code)) ? 'code' : null)}>
              {kopiert === 'code' ? '✓ Code kopiert' : 'Code kopieren'}
            </button>
            <button type="button" style={knopf} onClick={async () => setKopiert((await kopieren(k.qr_inhalt)) ? 'qr' : null)}
              title="Mit Server-Adresse — in der App ins Code-Feld einfügen">
              {kopiert === 'qr' ? '✓ Kopplungstext kopiert' : 'Kopplungstext mit Server kopieren'}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

function Geraete() {
  const [liste, setListe] = useState<Geraet[] | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);
  const [meldung, setMeldung] = useState<string | null>(null);
  const [alteZeigen, setAlteZeigen] = useState(false);

  const laden = useCallback(async () => {
    try {
      const d = await apiFetch<{ geraete: Geraet[] }>('/api/auth/geraete');
      setListe(d.geraete);
      setFehler(null);
    } catch (e) {
      setFehler(fehlerText(e, 'Geräteliste nicht abrufbar'));
    }
  }, []);

  useEffect(() => { laden(); }, [laden]);

  const sperren = async (g: Geraet) => {
    if (!window.confirm(`„${g.name}" sperren?\n\nDas Gerät bekommt sofort keine Daten und keine Alarme mehr und muss neu gekoppelt werden.`)) return;
    try {
      const r = await apiFetch<{ verbindungen_getrennt: number }>(`/api/auth/geraete/${g.id}`, { method: 'DELETE' });
      setMeldung(`„${g.name}" gesperrt${r.verbindungen_getrennt ? ` — ${r.verbindungen_getrennt} Live-Verbindung getrennt` : ''}`);
      laden();
    } catch (e) {
      setFehler(fehlerText(e, 'Sperren fehlgeschlagen'));
    }
  };

  if (fehler) return <div role="alert" style={{ color: '#ff6b6b', fontSize: 13 }}>⚠ {fehler}</div>;
  if (!liste) return <div style={{ color: '#777', fontSize: 13 }}>Lade…</div>;

  const aktive = liste.filter((g) => !g.widerrufen);
  const gezeigt = alteZeigen ? liste : aktive;

  return (
    <div>
      {meldung && <div role="status" style={{ color: '#22c55e', fontSize: 13, marginBottom: 10 }}>{meldung}</div>}
      {gezeigt.length === 0 && (
        <div style={{ color: '#777', fontSize: 13 }}>Noch keine Geräte gekoppelt.</div>
      )}
      {gezeigt.map((g) => (
        <div
          key={g.id}
          style={{
            display: 'flex', alignItems: 'center', gap: 12, padding: '11px 0', borderBottom: '1px solid #1e1e1e',
            opacity: g.widerrufen ? 0.45 : 1,
          }}
        >
          <div style={{ flex: 1, minWidth: 0 }}>
            <div style={{ fontSize: 13.5, fontWeight: 600, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
              {g.name}{g.widerrufen && <span style={{ color: '#ef4444', fontWeight: 500 }}> · gesperrt</span>}
            </div>
            <div style={{ fontSize: 11.5, color: '#777' }}>
              {ROLLEN_NAME[g.rolle] || g.rolle} · gekoppelt {zeit(g.erstellt_am)}
              {g.erstellt_von ? ` von ${g.erstellt_von}` : ''} · zuletzt aktiv {zeit(g.zuletzt_genutzt)}
            </div>
          </div>
          {!g.widerrufen && (
            <button type="button" style={{ ...knopf, color: '#ff6b6b', borderColor: '#4a1d1d' }} onClick={() => sperren(g)}>
              Sperren
            </button>
          )}
        </div>
      ))}
      {liste.length > aktive.length && (
        <button type="button" onClick={() => setAlteZeigen(!alteZeigen)}
          style={{ ...knopf, marginTop: 12, background: 'none', border: 'none', color: '#888', padding: 0 }}>
          {alteZeigen ? 'Gesperrte ausblenden' : `${liste.length - aktive.length} gesperrte anzeigen`}
        </button>
      )}
    </div>
  );
}

function Protokoll() {
  const [eintraege, setEintraege] = useState<Eintrag[] | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);

  useEffect(() => {
    apiFetch<{ eintraege: Eintrag[] }>('/api/auth/protokoll?limit=100')
      .then((d) => setEintraege(d.eintraege))
      .catch((e) => setFehler(fehlerText(e, 'Protokoll nicht abrufbar')));
  }, []);

  if (fehler) return <div role="alert" style={{ color: '#ff6b6b', fontSize: 13 }}>⚠ {fehler}</div>;
  if (!eintraege) return <div style={{ color: '#777', fontSize: 13 }}>Lade…</div>;
  if (eintraege.length === 0) return <div style={{ color: '#777', fontSize: 13 }}>Noch keine Einträge.</div>;

  return (
    <div style={{ fontSize: 12 }}>
      <div style={{ color: '#777', marginBottom: 8 }}>Alle schreibenden Zugriffe, neueste zuerst.</div>
      <div style={{ maxHeight: 360, overflowY: 'auto' }}>
        {eintraege.map((e, i) => {
          const ok = e.status < 400;
          return (
            <div key={i} className="mono" style={{ display: 'flex', gap: 10, padding: '6px 0', borderBottom: '1px solid #1a1a1a', alignItems: 'baseline' }}>
              <span style={{ color: '#666', minWidth: 92 }}>{zeit(e.zeitpunkt)}</span>
              <span style={{ color: ok ? '#22c55e' : '#ef4444', minWidth: 30 }}>{e.status}</span>
              <span style={{ color: '#aaa', minWidth: 52 }}>{e.methode}</span>
              <span style={{ flex: 1, color: '#ccc', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{e.pfad}</span>
              <span style={{ color: '#888', maxWidth: 160, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                {e.wer || 'anonym'}
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
}

export default function ZugaengeModal({ onClose }: { onClose: () => void }) {
  const [reiter, setReiter] = useState<Reiter>('koppeln');

  useEffect(() => {
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', esc);
    return () => window.removeEventListener('keydown', esc);
  }, [onClose]);

  const tab = (r: Reiter, text: string) => (
    <button
      type="button"
      onClick={() => setReiter(r)}
      style={{
        padding: '8px 14px', borderRadius: 8, fontSize: 13, fontWeight: 600, cursor: 'pointer',
        background: reiter === r ? '#2a1212' : 'transparent',
        color: reiter === r ? '#ff6b6b' : '#888',
        border: `1px solid ${reiter === r ? '#5a1d1d' : 'transparent'}`,
      }}
    >
      {text}
    </button>
  );

  return (
    <div
      onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}
      style={{
        position: 'fixed', inset: 0, background: 'rgba(0,0,0,.7)', zIndex: 2000,
        display: 'flex', alignItems: 'center', justifyContent: 'center', padding: 16,
      }}
    >
      <div className="card" role="dialog" aria-label="Zugänge" style={{ width: '100%', maxWidth: 640, maxHeight: '90vh', overflowY: 'auto' }}>
        <div style={{ display: 'flex', alignItems: 'center', marginBottom: 16 }}>
          <div style={{ fontSize: 17, fontWeight: 800, flex: 1 }}>🔑 Zugänge</div>
          <button type="button" onClick={onClose} aria-label="Schließen"
            style={{ background: 'none', border: 'none', color: '#777', fontSize: 22, cursor: 'pointer' }}>×</button>
        </div>
        <div style={{ display: 'flex', gap: 6, marginBottom: 18, flexWrap: 'wrap' }}>
          {tab('koppeln', 'Gerät koppeln')}
          {tab('geraete', 'Geräte')}
          {tab('protokoll', 'Protokoll')}
        </div>
        {reiter === 'koppeln' && <Koppeln />}
        {reiter === 'geraete' && <Geraete />}
        {reiter === 'protokoll' && <Protokoll />}
      </div>
    </div>
  );
}
