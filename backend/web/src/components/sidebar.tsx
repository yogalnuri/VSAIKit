'use client';

import { useServices } from '@/components/services-context';

import Link from 'next/link';
import Image from 'next/image';
import { usePathname } from 'next/navigation';
import { BookOpen, KeyRound, LogOut, Users, UsersRound } from 'lucide-react';
import { useState } from 'react';

import { Button } from '@/components/ui/button';
import { sections } from '@/components/navigation';
import { ThemeSelector } from '@/components/theme-selector';
import argosLogo from '@/assets/argos-logo.png';

export function Sidebar({ name, email, canChangePassword, canViewSkills, isAdministrator, canManageGroups }: {
  name: string | null; email: string; canChangePassword: boolean; canViewSkills: boolean;
  isAdministrator: boolean; canManageGroups: boolean;
}) {
  const { authentication } = useServices();
  const pathname = usePathname();
  const [error, setError] = useState('');
  const [loggingOut, setLoggingOut] = useState(false);

  async function logout() {
    setLoggingOut(true);
    setError('');
    try {
      await authentication.logout();
      window.location.replace('/login');
    } catch {
      setError('No se pudo cerrar la sesión. Inténtalo de nuevo.');
      setLoggingOut(false);
    }
  }

  const visibleSections = sections.filter((item) => !['/projects', '/knowledge'].includes(item.path) || isAdministrator || canManageGroups);
  const renderSection = ({ path, label, icon: Icon }: (typeof sections)[number]) => (
    <Link
      key={path} href={path} aria-current={pathname === path ? 'page' : undefined}
      className={`flex shrink-0 items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition-colors ${
        pathname === path ? 'bg-indigo-50 text-indigo-700' : 'text-slate-600 hover:bg-slate-100 hover:text-slate-950'
      }`}
    >
      <Icon className="size-4" aria-hidden="true" /> {label}
    </Link>
  );

  return (
    <aside className="flex w-full shrink-0 flex-col border-b border-slate-200 bg-white lg:sticky lg:top-0 lg:h-screen lg:w-64 lg:border-r lg:border-b-0 dark:border-slate-800 dark:bg-slate-900">
      <div className="flex items-center gap-3 px-5 py-5">
        <Image src={argosLogo} alt="" width={40} height={40} className="size-10 shrink-0 rounded-xl" />
        <div>
          <p className="text-sm font-semibold text-slate-950 dark:text-slate-100">Argos Delivery Control</p>
          <p className="text-xs text-slate-500">Panel de administración</p>
        </div>
      </div>
      <p className="hidden px-5 pt-4 pb-2 text-[11px] font-semibold tracking-widest text-slate-400 uppercase lg:block">
        Navegación
      </p>
      <nav aria-label="Navegación principal" className="flex gap-1 overflow-x-auto px-3 pb-3 lg:min-h-0 lg:flex-1 lg:flex-col lg:overflow-y-auto lg:overflow-x-visible">
        {visibleSections.slice(0, 2).map(renderSection)}
        {canViewSkills && <Link href="/skills" aria-current={pathname === '/skills' ? 'page' : undefined}
          className={`flex shrink-0 items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium ${
            pathname === '/skills' ? 'bg-indigo-50 text-indigo-700' : 'text-slate-600 hover:bg-slate-100'
          }`}>
          <BookOpen className="size-4" aria-hidden="true" /> Skills
        </Link>}
        {visibleSections.slice(2).filter(({ path }) => path !== '/providers').map(renderSection)}
        {visibleSections.filter(({ path }) => path === '/providers').map(renderSection)}
        {isAdministrator && <Link href="/users" aria-current={pathname === '/users' ? 'page' : undefined}
          className={`flex shrink-0 items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium ${
            pathname === '/users' ? 'bg-indigo-50 text-indigo-700' : 'text-slate-600 hover:bg-slate-100'
          }`}>
          <Users className="size-4" aria-hidden="true" /> Usuarios
        </Link>}
        {canManageGroups && <Link href="/groups" aria-current={pathname === '/groups' ? 'page' : undefined}
          className={`flex shrink-0 items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium ${
            pathname === '/groups' ? 'bg-indigo-50 text-indigo-700' : 'text-slate-600 hover:bg-slate-100'
          }`}>
          <UsersRound className="size-4" aria-hidden="true" /> Grupos
        </Link>}
        {isAdministrator && <Link href="/identity-providers" aria-current={pathname === '/identity-providers' ? 'page' : undefined}
          className={`flex shrink-0 items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium ${
            pathname === '/identity-providers' ? 'bg-indigo-50 text-indigo-700' : 'text-slate-600 hover:bg-slate-100'
          }`}>
          <KeyRound className="size-4" aria-hidden="true" /> Proveedores de identidad
        </Link>}
      </nav>
      <div className="mt-auto shrink-0 border-t border-slate-100 px-5 py-4">
        <p className="truncate text-sm font-medium text-slate-900">{name || email}</p>
        {name && <p className="truncate text-xs text-slate-500">{email}</p>}
        {canChangePassword && <Link href="/account" className="mt-2 flex items-center gap-2 text-sm text-slate-600">
          <KeyRound className="size-4" aria-hidden="true" /> Mi cuenta
        </Link>}
        <Button type="button" variant="ghost" className="mt-2 -ml-2 text-slate-600" onClick={logout} disabled={loggingOut}>
          <LogOut /> {loggingOut ? 'Cerrando...' : 'Cerrar sesión'}
        </Button>
        {error && <p role="alert" className="mt-1 text-xs text-red-700">{error}</p>}
        <div className="mt-3"><ThemeSelector /></div>
      </div>
    </aside>
  );
}
