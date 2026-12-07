import { ApplicationProvider } from '@/composition/application-provider';
import type { Metadata } from "next";
import { themeInitScript } from "@/components/theme";
import "./globals.css";

export const metadata: Metadata = {
  title: "AI Delivery Control Plane",
  description: "Panel de administración de AI Delivery Control Plane",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="es" className="h-full antialiased" suppressHydrationWarning>
      <head><script dangerouslySetInnerHTML={{ __html: themeInitScript }} /></head>
      <body className="min-h-full bg-background text-foreground"><ApplicationProvider>{children}</ApplicationProvider></body>
    </html>
  );
}
