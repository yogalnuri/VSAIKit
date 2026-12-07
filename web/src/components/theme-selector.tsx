'use client';

import { Monitor, Moon, Sun } from 'lucide-react';
import { useEffect, useState } from 'react';

import { applyTheme, isThemeMode, THEME_LABELS, THEME_MODES, THEME_STORAGE_KEY, type ThemeMode } from '@/components/theme';

const icons = { light: Sun, dark: Moon, system: Monitor };

function readStoredMode(): ThemeMode {
  try {
    const stored = localStorage.getItem(THEME_STORAGE_KEY);
    return isThemeMode(stored) ? stored : 'system';
  } catch {
    return 'system';
  }
}

export function ThemeSelector() {
  const [mode, setMode] = useState<ThemeMode>(readStoredMode);

  useEffect(() => {
    if (mode !== 'system') return;
    const query = window.matchMedia('(prefers-color-scheme: dark)');
    const onChange = () => applyTheme('system');
    query.addEventListener('change', onChange);
    return () => query.removeEventListener('change', onChange);
  }, [mode]);

  function choose(next: ThemeMode) {
    try {
      localStorage.setItem(THEME_STORAGE_KEY, next);
    } catch {
      // Storage can be blocked; the theme still applies for this page.
    }
    applyTheme(next);
    setMode(next);
  }

  return (
    <div role="radiogroup" aria-label="Tema de la interfaz" className="flex gap-1 rounded-lg bg-slate-100 p-1 dark:bg-slate-800">
      {THEME_MODES.map((item) => {
        const Icon = icons[item];
        const selected = mode === item;
        return (
          <button
            key={item} type="button" role="radio" aria-checked={selected} title={THEME_LABELS[item]}
            onClick={() => choose(item)}
            className={`flex flex-1 items-center justify-center gap-1 rounded-md px-2 py-1 text-xs font-medium transition-colors ${
              selected ? 'bg-white text-indigo-700 shadow-sm dark:bg-slate-950 dark:text-indigo-300' : 'text-slate-500 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-100'
            }`}
          >
            <Icon className="size-3.5" aria-hidden="true" />
            {THEME_LABELS[item]}
          </button>
        );
      })}
    </div>
  );
}
