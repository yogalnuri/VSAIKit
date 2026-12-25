import type { Metadata, Viewport } from 'next';
import './globals.css';
import { AppProviders } from '@/composition/providers';

export const metadata: Metadata = {
  title: 'AI Delivery Mobile',
  description: 'Cliente móvil de AI Delivery Control Plane.',
  manifest: '/manifest.json',
  appleWebApp: { capable: true, title: 'AI Control', statusBarStyle: 'default' },
  other: { 'apple-mobile-web-app-capable': 'yes' },
  icons: { apple: '/icons/icon-192.png' },
};

export const viewport: Viewport = {
  width: 'device-width',
  initialScale: 1,
  viewportFit: 'cover',
  themeColor: '#111827',
};

export default function RootLayout({ children }: LayoutProps<'/'>) {
  return (
    <html lang="es">
      <body><AppProviders>{children}</AppProviders></body>
    </html>
  );
}
