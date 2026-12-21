'use client';

import { useCallback, useEffect, useState } from 'react';
import { fetchZugang, getToken, ZUGANG_EVENT, type Zugang } from '@/lib/zugang';

/**
 * Wer ist angemeldet, und was verlangt der Server?
 *
 * Fragt beim Start und bei jedem Wechsel (Anmelden, Abmelden, Abweisung)
 * neu nach. `null` = noch unbekannt bzw. Server nicht erreichbar.
 */
export function useZugang() {
  const [zugang, setZugang] = useState<Zugang | null>(null);
  const [geladen, setGeladen] = useState(false);
  const [token, setTokenState] = useState<string | null>(null);

  const neu = useCallback(async () => {
    setTokenState(getToken());
    const z = await fetchZugang();
    setTokenState(getToken());
    if (z) setZugang(z);
    setGeladen(true);
  }, []);

  useEffect(() => {
    neu();
    window.addEventListener(ZUGANG_EVENT, neu);
    // Anmeldung in einem anderen Tab (localStorage) mitbekommen.
    window.addEventListener('storage', neu);
    return () => {
      window.removeEventListener(ZUGANG_EVENT, neu);
      window.removeEventListener('storage', neu);
    };
  }, [neu]);

  const modus = zugang?.modus;
  const angemeldet = !!zugang?.angemeldet;
  /** Ohne Anmeldung gibt es nichts zu sehen. */
  const anmeldungNoetig = geladen && !angemeldet && modus === 'pflicht';

  return { zugang, geladen, token, angemeldet, modus, anmeldungNoetig, neu };
}
