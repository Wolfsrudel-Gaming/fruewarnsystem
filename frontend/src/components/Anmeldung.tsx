'use client';

import { useEffect, useState } from 'react';
import { anmelden, displayKoppeln, normiereCode, AnmeldeFehler, ROLLEN_NAME } from '@/lib/zugang';

interface AnmeldungProps {
  /** Ganze Seite (Anmeldung Pflicht) statt Dialog über dem Dashboard. */
  vollbild?: boolean;
  onFertig?: () => void;
  onSchliessen?: () => void;
}

type Art = 'admin' | 'display';

const feld: React.CSSProperties = {
  width: '100%', background: '#0f0f0f', border: '1px solid #2a2a2a', borderRadius: 10,
  padding: '11px 13px', color: '#e7e7e7', fontSize: 14, outline: 'none',
};

const label: React.CSSProperties = {
  display: 'block', fontSize: 11.5, color: '#888', fontWeight: 600, letterSpacing: .4, margin: '14px 0 6px',
};

export default function Anmeldung({ vollbild, onFertig, onSchliessen }: AnmeldungProps) {
  const [art, setArt] = useState<Art>('admin');
  const [benutzer, setBenutzer] = useState('admin');
  const [passwort, setPasswort] = useState('');
  const [code, setCode] = useState('');
  const [name, setName] = useState('Display Wache');
  const [laeuft, setLaeuft] = useState(false);
  const [fehler, setFehler] = useState<string | null>(null);
  const [erfolg, setErfolg] = useState<string | null>(null);

  useEffect(() => {
    if (vollbild || !onSchliessen) return;
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') onSchliessen(); };
    window.addEventListener('keydown', esc);
    return () => window.removeEventListener('keydown', esc);
  }, [vollbild, onSchliessen]);

  const absenden = async (e: React.FormEvent) => {
    e.preventDefault();
    setFehler(null);
    if (art === 'display' && !normiereCode(code)) {
      setFehler('Der Code hat acht Zeichen, z. B. ABCD-EFGH');
      return;
    }
    setLaeuft(true);
    try {
      if (art === 'admin') {
        await anmelden(benutzer.trim(), passwort);
        setPasswort('');
      } else {
        const rolle = await displayKoppeln(code, name.trim() || 'Display');
        setErfolg(`Gekoppelt — Rolle ${ROLLEN_NAME[rolle] || rolle}`);
      }
      onFertig?.();
    } catch (err) {
      setFehler(err instanceof AnmeldeFehler ? err.message : 'Anmeldung fehlgeschlagen');
    } finally {
      setLaeuft(false);
    }
  };

  const tab = (a: Art, text: string) => (
    <button
      type="button"
      onClick={() => { setArt(a); setFehler(null); }}
      style={{
        flex: 1, padding: '9px 0', borderRadius: 8, fontSize: 13, fontWeight: 600,
        background: art === a ? '#2a1212' : 'transparent',
        color: art === a ? '#ff6b6b' : '#888',
        border: `1px solid ${art === a ? '#5a1d1d' : 'transparent'}`,
        cursor: 'pointer',
      }}
    >
      {text}
    </button>
  );

  const karte = (
    <form
      onSubmit={absenden}
      className="card slide-in"
      style={{ width: '100%', maxWidth: 420, position: 'relative' }}
      aria-label="Anmeldung"
    >
      {onSchliessen && (
        <button
          type="button"
          onClick={onSchliessen}
          aria-label="Schließen"
          style={{ position: 'absolute', top: 14, right: 16, background: 'none', border: 'none', color: '#777', fontSize: 20, cursor: 'pointer' }}
        >
          ×
        </button>
      )}
      <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 18 }}>
        <div
          style={{
            width: 40, height: 40, background: '#e81e1e', borderRadius: 10, color: '#fff',
            display: 'flex', alignItems: 'center', justifyContent: 'center', fontWeight: 900, fontSize: 20,
          }}
        >
          ✚
        </div>
        <div>
          <div style={{ fontSize: 17, fontWeight: 800 }}>Anmelden</div>
          <div style={{ fontSize: 11.5, color: '#888' }}>DRK Troisdorf · Frühwarnsystem</div>
        </div>
      </div>

      <div style={{ display: 'flex', gap: 6, background: '#111', padding: 4, borderRadius: 10 }}>
        {tab('admin', 'Admin')}
        {tab('display', 'Display koppeln')}
      </div>

      {art === 'admin' ? (
        <>
          <label style={label} htmlFor="fws-benutzer">Benutzername</label>
          <input
            id="fws-benutzer" style={feld} value={benutzer} autoComplete="username"
            onChange={(e) => setBenutzer(e.target.value)}
          />
          <label style={label} htmlFor="fws-passwort">Passwort</label>
          <input
            id="fws-passwort" style={feld} type="password" value={passwort} autoFocus
            autoComplete="current-password" onChange={(e) => setPasswort(e.target.value)}
          />
          <div style={{ fontSize: 11.5, color: '#666', marginTop: 10, lineHeight: 1.5 }}>
            Die Sitzung gilt höchstens 8 Stunden und endet mit dem Schließen des Browsers.
          </div>
        </>
      ) : (
        <>
          <label style={label} htmlFor="fws-code">Kopplungscode</label>
          <input
            id="fws-code" className="mono" value={code} autoFocus autoComplete="off" spellCheck={false}
            placeholder="ABCD-EFGH"
            style={{ ...feld, fontSize: 20, letterSpacing: 3, textTransform: 'uppercase' }}
            onChange={(e) => setCode(e.target.value)}
          />
          <label style={label} htmlFor="fws-name">Name dieses Displays</label>
          <input id="fws-name" style={feld} value={name} onChange={(e) => setName(e.target.value)} />
          <div style={{ fontSize: 11.5, color: '#666', marginTop: 10, lineHeight: 1.5 }}>
            Für Bildschirme, die dauerhaft angemeldet bleiben sollen. Den Code erzeugt ein Admin
            unter <strong style={{ color: '#999' }}>Zugänge</strong>. Er gilt 10 Minuten und genau einmal.
          </div>
        </>
      )}

      {fehler && (
        <div role="alert" style={{ marginTop: 14, fontSize: 13, color: '#ff6b6b', display: 'flex', gap: 8 }}>
          <span>⚠</span><span>{fehler}</span>
        </div>
      )}
      {erfolg && (
        <div role="status" style={{ marginTop: 14, fontSize: 13, color: '#22c55e' }}>{erfolg}</div>
      )}

      <button
        type="submit"
        disabled={laeuft}
        style={{
          width: '100%', marginTop: 18, padding: '12px 0', borderRadius: 10, border: 'none',
          background: laeuft ? '#7a1414' : '#e81e1e', color: '#fff', fontWeight: 700, fontSize: 14,
          cursor: laeuft ? 'wait' : 'pointer',
        }}
      >
        {laeuft ? 'Bitte warten…' : art === 'admin' ? 'Anmelden' : 'Display koppeln'}
      </button>
    </form>
  );

  if (vollbild) {
    return (
      <div style={{ minHeight: '100vh', display: 'flex', alignItems: 'center', justifyContent: 'center', padding: 16 }}>
        {karte}
      </div>
    );
  }
  return (
    <div
      onClick={(e) => { if (e.target === e.currentTarget) onSchliessen?.(); }}
      style={{
        position: 'fixed', inset: 0, background: 'rgba(0,0,0,.7)', zIndex: 2000,
        display: 'flex', alignItems: 'center', justifyContent: 'center', padding: 16,
      }}
    >
      {karte}
    </div>
  );
}
