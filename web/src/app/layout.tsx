import { ApplicationProvider } from '@/composition/application-provider';
import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "AI Delivery Control Plane",
  description: "Panel de administración de AI Delivery Control Plane",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="es" className="h-full antialiased">
      <body className="min-h-full"><ApplicationProvider>{children}</ApplicationProvider></body>
    </html>
  );
}
