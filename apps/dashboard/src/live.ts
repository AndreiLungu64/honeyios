import { useEffect, useRef, useState } from 'react';
import type { LiveMessage } from './api';

// Keeps a WebSocket to the collector open and reconnects when it drops.
export function useLive(onMessage: (msg: LiveMessage) => void): boolean {
  const [connected, setConnected] = useState(false);
  const handler = useRef(onMessage);
  handler.current = onMessage;

  useEffect(() => {
    let ws: WebSocket | null = null;
    let retry: ReturnType<typeof setTimeout> | null = null;
    let stopped = false;

    const connect = () => {
      const scheme = location.protocol === 'https:' ? 'wss' : 'ws';
      ws = new WebSocket(`${scheme}://${location.host}/ws`);
      ws.onopen = () => setConnected(true);
      ws.onmessage = (e) => handler.current(JSON.parse(e.data as string) as LiveMessage);
      ws.onclose = () => {
        setConnected(false);
        if (!stopped) retry = setTimeout(connect, 2000);
      };
    };
    connect();

    return () => {
      stopped = true;
      if (retry) clearTimeout(retry);
      ws?.close();
    };
  }, []);

  return connected;
}
