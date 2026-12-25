import { redirect } from 'next/navigation';

import { BackendUnavailable } from '@/components/backend-unavailable';
import { Sidebar } from '@/components/sidebar';
import { currentUser, type User } from '@/lib/session';

export const dynamic = 'force-dynamic';

export default async function DashboardLayout({ children }: { children: React.ReactNode }) {
  let user: User | null;
  try {
    user = await currentUser();
  } catch (error) {
    console.error('Unable to verify backend session', error instanceof Error ? error.name : 'Error');
    return <BackendUnavailable />;
  }
  if (!user) redirect('/login');
  return (
    <div className="flex min-h-screen flex-col bg-slate-50 lg:flex-row">
      <Sidebar name={user.full_name} email={user.email} canChangePassword={user.role !== undefined}
        canViewSkills={user.role !== undefined}
        isAdministrator={user.role === 'administrator'}
        canManageGroups={user.role === 'administrator' || user.role === 'manager'} />
      <main className="dashboard-background min-w-0 flex-1">{children}</main>
    </div>
  );
}
