'use client';

import { useEffect, useRef, useCallback, useState } from 'react';
import { getWsUrl } from '@/lib/api';
import { abgewiesen } from '@/lib/zugang';

interface WSMessage {
  type: string;
  [key: string]: any;
}

/** Schließcode des Servers für "nicht angemeldet". */
const NICHT_ANGEMELDET = 4401;

/**
 * Live-Verbindung. Das Token geht als ERSTE NACHRICHT an den Server, nicht
 * in die URL — URLs stehen in Proxy- und Server-Logs.
 *
 * `token` als Abhängigkeit: Nach An- oder Abmeldung wird neu verbunden.
 * `aktiv=false` (Anmeldung Pflicht, aber niemand angemeldet): gar nicht erst
 * verbinden.
 */
export function useWebSocket(
  onMessage?: (msg: WSMessage) => void,
  token?: string | null,
  aktiv: boolean = true,
) {
  const wsRef = useRef<WebSocket | null>(null);
  const [isConnected, setIsConnected] = useState(false);
  const reconnectTimeout = useRef<NodeJS.Timeout>();
  const versuche = useRef(0);
  const beendet = useRef(false);

  const connect = useCallback(() => {
    const url = getWsUrl();
    if (!url || beendet.current) return;

    const ws = new WebSocket(url);
    wsRef.current = ws;

    ws.onopen = () => {
      if (token) ws.send(JSON.stringify({ typ: 'anmeldung', token }));
      setIsConnected(true);
    };

    ws.onmessage = (event) => {
      versuche.current = 0;
      try {
        const data = JSON.parse(event.data);
        if (data?.typ === 'angemeldet') return;
        onMessage?.(data);
      } catch {}
    };

    ws.onclose = (ev) => {
      if (wsRef.current !== ws) return; // schon ersetzt
      setIsConnected(false);
      if (beendet.current) return;
      if (ev.code === NICHT_ANGEMELDET) {
        // Token ungültig oder gesperrt: nicht im Sekundentakt wiederholen,
        // sondern zur Anmeldung. Die neue Anmeldung baut neu auf.
        abgewiesen();
        return;
      }
      const warten = Math.min(3000 * 2 ** versuche.current, 60000);
      versuche.current++;
      reconnectTimeout.current = setTimeout(connect, warten);
    };

    ws.onerror = () => {
      ws.close();
    };
  }, [onMessage, token]);

  useEffect(() => {
    if (!aktiv) return;
    beendet.current = false;
    versuche.current = 0;
    connect();
    const pingInterval = setInterval(() => {
      if (wsRef.current?.readyState === WebSocket.OPEN) {
        wsRef.current.send('ping');
      }
    }, 30000);

    return () => {
      beendet.current = true;
      clearInterval(pingInterval);
      clearTimeout(reconnectTimeout.current);
      const ws = wsRef.current;
      wsRef.current = null;
      ws?.close();
      setIsConnected(false);
    };
  }, [connect, aktiv]);

  return { isConnected };
}
