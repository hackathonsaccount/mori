import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { Check, Info, TriangleAlert } from 'lucide-react';

export type UiMode = 'beginner' | 'researcher';
type ToastTone = 'ok' | 'info' | 'warn';

interface Toast {
  id: number;
  message: string;
  tone: ToastTone;
}

interface UiContextValue {
  mode: UiMode;
  setMode: (m: UiMode) => void;
  onboarded: boolean;
  onboardingOpen: boolean;
  openOnboarding: () => void;
  closeOnboarding: () => void;
  completeOnboarding: (mode?: UiMode) => void;
  savedGoals: string[];
  toggleSavedGoal: (goalId: string) => void;
  isGoalSaved: (goalId: string) => boolean;
  notify: (message: string, tone?: ToastTone) => void;
}

const UiContext = createContext<UiContextValue | null>(null);

const LS_MODE = 'mori.mode';
const LS_ONBOARDED = 'mori.onboarded';
const LS_SAVED = 'mori.savedGoals';

function readMode(): UiMode {
  try {
    return window.localStorage.getItem(LS_MODE) === 'researcher' ? 'researcher' : 'beginner';
  } catch {
    return 'beginner';
  }
}

function readOnboarded(): boolean {
  try {
    return window.localStorage.getItem(LS_ONBOARDED) === 'true';
  } catch {
    return false;
  }
}

function readSaved(): string[] {
  try {
    const raw = window.localStorage.getItem(LS_SAVED);
    const parsed = raw ? JSON.parse(raw) : [];
    return Array.isArray(parsed) ? parsed.filter((x) => typeof x === 'string') : [];
  } catch {
    return [];
  }
}

export function UiProvider({ children }: { children: ReactNode }) {
  const [mode, setModeState] = useState<UiMode>(() => readMode());
  const [onboarded, setOnboarded] = useState<boolean>(() => readOnboarded());
  const [onboardingOpen, setOnboardingOpen] = useState(false);
  const [savedGoals, setSavedGoals] = useState<string[]>(() => readSaved());
  const [toast, setToast] = useState<Toast | null>(null);
  const toastSeq = useRef(0);
  const toastTimer = useRef<number | null>(null);

  // First visit: invite the user into the optional interactive tour (skippable, persisted).
  useEffect(() => {
    if (readOnboarded()) return;
    const t = window.setTimeout(() => {
      if (!readOnboarded()) setOnboardingOpen(true);
    }, 700);
    return () => window.clearTimeout(t);
  }, []);

  useEffect(
    () => () => {
      if (toastTimer.current) window.clearTimeout(toastTimer.current);
    },
    [],
  );

  const setMode = useCallback((m: UiMode) => {
    setModeState(m);
    try {
      window.localStorage.setItem(LS_MODE, m);
    } catch {
      /* storage is optional */
    }
  }, []);

  const completeOnboarding = useCallback(
    (nextMode?: UiMode) => {
      if (nextMode) setMode(nextMode);
      setOnboarded(true);
      setOnboardingOpen(false);
      try {
        window.localStorage.setItem(LS_ONBOARDED, 'true');
      } catch {
        /* storage is optional */
      }
    },
    [setMode],
  );

  const notify = useCallback((message: string, tone: ToastTone = 'ok') => {
    toastSeq.current += 1;
    setToast({ id: toastSeq.current, message, tone });
    if (toastTimer.current) window.clearTimeout(toastTimer.current);
    toastTimer.current = window.setTimeout(() => setToast(null), 2800);
  }, []);

  const toggleSavedGoal = useCallback(
    (goalId: string) => {
      setSavedGoals((prev) => {
        const next = prev.includes(goalId) ? prev.filter((x) => x !== goalId) : [...prev, goalId];
        try {
          window.localStorage.setItem(LS_SAVED, JSON.stringify(next));
        } catch {
          /* storage is optional */
        }
        return next;
      });
    },
    [],
  );

  const value = useMemo<UiContextValue>(
    () => ({
      mode,
      setMode,
      onboarded,
      onboardingOpen,
      openOnboarding: () => setOnboardingOpen(true),
      closeOnboarding: () => setOnboardingOpen(false),
      completeOnboarding,
      savedGoals,
      toggleSavedGoal,
      isGoalSaved: (id: string) => savedGoals.includes(id),
      notify,
    }),
    [mode, setMode, onboarded, onboardingOpen, completeOnboarding, savedGoals, toggleSavedGoal, notify],
  );

  return (
    <UiContext.Provider value={value}>
      {children}
      <div className="toast-region" role="status" aria-live="polite" aria-atomic="true">
        {toast && (
          <div key={toast.id} className={`toast toast--${toast.tone}`}>
            {toast.tone === 'ok' ? <Check size={15} strokeWidth={2.4} /> : toast.tone === 'warn' ? <TriangleAlert size={15} /> : <Info size={15} />}
            <span>{toast.message}</span>
          </div>
        )}
      </div>
    </UiContext.Provider>
  );
}

export function useUi(): UiContextValue {
  const ctx = useContext(UiContext);
  if (!ctx) throw new Error('useUi must be used inside UiProvider');
  return ctx;
}
