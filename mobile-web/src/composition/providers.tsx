'use client';

import { Providers } from '@/presentation/providers';
import { mobileControlPlane } from './control-plane';

export function AppProviders({ children }: Readonly<{ children: React.ReactNode }>) {
  return <Providers controlPlane={mobileControlPlane}>{children}</Providers>;
}
