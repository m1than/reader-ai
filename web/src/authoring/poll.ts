// The poll of the review screens (WEB-AUTHORING FR-AUTHORING-9): one re-read every COMPILE_POLL_MS while `active`, for at
// most COMPILE_POLL_MAX_MS from the window's start (the start of `active`, or Refresh). Never in a hidden tab; the tab
// becoming visible again re-reads at once (NFR-AUTHORING-1). `token` is the screen's read: each new read schedules the
// next poll.
import { useCallback, useEffect, useRef, useState } from 'react';
import { COMPILE_POLL_MAX_MS, COMPILE_POLL_MS } from '../app/compile/model';

const isVisible = (): boolean => typeof document === 'undefined' || document.visibilityState !== 'hidden';

export interface Poll {
  /** True once the window has run out: the screen shows its Refresh button. */
  expired: boolean;
  /** Restarts the window and re-reads once (Refresh). */
  restart: () => void;
}

export function usePoll(active: boolean, token: unknown, reload: () => unknown): Poll {
  const [visible, setVisible] = useState(isVisible);
  const [expired, setExpired] = useState(false);
  const started = useRef(Date.now());
  const hidden = useRef(false);
  const reloadRef = useRef(reload);
  reloadRef.current = reload;

  useEffect(() => {
    const onChange = () => setVisible(isVisible());
    document.addEventListener('visibilitychange', onChange);
    return () => document.removeEventListener('visibilitychange', onChange);
  }, []);

  useEffect(() => {
    if (active) started.current = Date.now();
    else setExpired(false);
  }, [active]);

  useEffect(() => {
    if (!visible) {
      hidden.current = true;
      return undefined;
    }
    if (hidden.current) {
      hidden.current = false;
      if (active && !expired) reloadRef.current();
      return undefined;
    }
    if (!active || expired) return undefined;
    if (Date.now() - started.current >= COMPILE_POLL_MAX_MS) {
      setExpired(true);
      return undefined;
    }
    const timer = setTimeout(() => reloadRef.current(), COMPILE_POLL_MS);
    return () => clearTimeout(timer);
  }, [active, visible, expired, token]);

  const restart = useCallback(() => {
    started.current = Date.now();
    setExpired(false);
    reloadRef.current();
  }, []);

  return { expired, restart };
}
