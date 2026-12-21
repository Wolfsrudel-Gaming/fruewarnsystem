'use client';

import { useEffect, useState } from 'react';
import { ROLLEN_NAME } from '@/lib/zugang';

interface HeaderProps {
  isConnected: boolean;
  lastUpdated: string | null;
  /** Angemeldete Rolle, `null` = nicht angemeldet. */
  rolle?: string | null;
  /** Angemeldet als Display (Geräte-Token) statt mit Admin-Sitzung. */
  display?: boolean;
  /** Zugangsmodus des Servers. */
  modus?: string;
  onAnmelden?: () => void;
  onAbmelden?: () => void;
  onZugaenge?: () => void;
}

const knopf: React.CSSProperties = {
  padding: '6px 12px', borderRadius: 8, border: '1px solid #2a2a2a', background: '#151515',
  color: '#bbb', fontSize: 12, fontWeight: 600, cursor: 'pointer',
};

export default function Header({
  isConnected, lastUpdated, rolle, display, modus, onAnmelden, onAbmelden, onZugaenge,
}: HeaderProps) {
  const [clock, setClock] = useState('–:–:–');

  useEffect(() => {
    const tick = () =>
      setClock(new Date().toLocaleTimeString('de-DE', { hour: '2-digit', minute: '2-digit', second: '2-digit' }));
    tick();
    const interval = setInterval(tick, 1000);
    return () => clearInterval(interval);
  }, []);

  return (
    <div className="slide-in flex items-center justify-between mb-8" style={{ flexWrap: 'wrap', gap: 12 }}>
      <div className="flex items-center gap-4">
        <div
          className="flex items-center justify-center text-white font-black"
          style={{
            width: 48, height: 48, background: '#e81e1e', borderRadius: 12,
            fontSize: 24, boxShadow: '0 0 30px rgba(232,30,30,.4)',
          }}
        >
          ✚
        </div>
        <div>
          <div style={{ fontSize: 22, fontWeight: 800, letterSpacing: '-.5px' }}>DRK Troisdorf</div>
          <div style={{ fontSize: 13, color: '#888', fontWeight: 500, letterSpacing: 2, textTransform: 'uppercase' }}>
            Frühwarnsystem
          </div>
        </div>
      </div>
      <div className="flex items-center gap-2.5" style={{ flexWrap: 'wrap' }}>
        {rolle ? (
          <>
            <span
              data-testid="angemeldet-als"
              title={display ? 'Dieses Display ist gekoppelt' : 'Admin-Sitzung'}
              style={{
                fontSize: 11.5, fontWeight: 700, letterSpacing: .5, padding: '4px 10px', borderRadius: 999,
                background: rolle === 'admin' ? '#2a1212' : '#132017',
                color: rolle === 'admin' ? '#ff6b6b' : '#4ade80',
                border: `1px solid ${rolle === 'admin' ? '#5a1d1d' : '#1f3d29'}`,
              }}
            >
              {display ? '🖥 ' : '🔓 '}{ROLLEN_NAME[rolle] || rolle}
            </span>
            {rolle === 'admin' && onZugaenge && (
              <button type="button" style={knopf} onClick={onZugaenge}>🔑 Zugänge</button>
            )}
            {onAbmelden && (
              <button type="button" style={knopf} onClick={onAbmelden}>
                {display ? 'Entkoppeln' : 'Abmelden'}
              </button>
            )}
          </>
        ) : (
          onAnmelden && (
            <button
              type="button"
              style={knopf}
              onClick={onAnmelden}
              title={modus === 'offen' ? 'Lesen geht noch ohne Anmeldung' : undefined}
            >
              Anmelden
            </button>
          )
        )}
        <span style={{ width: 8 }} />
        <div
          className="pulse-dot"
          style={{
            width: 8, height: 8, borderRadius: '50%',
            background: isConnected ? '#22c55e' : '#ef4444',
            boxShadow: `0 0 12px ${isConnected ? '#22c55e' : '#ef4444'}`,
          }}
        />
        <span style={{ fontSize: 12, color: '#888', fontWeight: 600, letterSpacing: 1 }}>
          {isConnected ? 'LIVE' : 'OFFLINE'}
        </span>
        <span className="mono" style={{ fontSize: 12, color: '#666', marginLeft: 6 }} title={lastUpdated ? `Aktualisiert: ${new Date(lastUpdated).toLocaleTimeString('de-DE')}` : undefined}>
          {clock}
        </span>
      </div>
    </div>
  );
}
