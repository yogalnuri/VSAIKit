export type ThemeMode = 'light' | 'dark' | 'system';

export const THEME_STORAGE_KEY = 'argos-theme';
export const THEME_MODES: ThemeMode[] = ['light', 'dark', 'system'];
export const THEME_LABELS: Record<ThemeMode, string> = { light: 'Claro', dark: 'Oscuro', system: 'Sistema' };

export function isThemeMode(value: unknown): value is ThemeMode {
  return typeof value === 'string' && (THEME_MODES as string[]).includes(value);
}

export function resolveDark(mode: ThemeMode, systemPrefersDark: boolean): boolean {
  return mode === 'dark' || (mode === 'system' && systemPrefersDark);
}

export function applyTheme(mode: ThemeMode): void {
  const prefersDark = window.matchMedia('(prefers-color-scheme: dark)').matches;
  document.documentElement.classList.toggle('dark', resolveDark(mode, prefersDark));
}

// Runs before hydration so the first paint already uses the saved theme.
export const themeInitScript = `(function(){try{var m=localStorage.getItem('${THEME_STORAGE_KEY}');` +
  `var d=m==='dark'||((m===null||m==='system')&&window.matchMedia('(prefers-color-scheme: dark)').matches);` +
  `if(d)document.documentElement.classList.add('dark');}catch(e){}})();`;
