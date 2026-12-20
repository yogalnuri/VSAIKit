import { ApplicationProvider } from '@/composition/application-provider';
import type { Metadata } from "next";
import { themeInitScript } from "@/components/theme";
import "./globals.css";

export const metadata: Metadata = {
  title: "Argos Delivery Control",
  description: "Panel de administración de Argos Delivery Control",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="es" className="h-full antialiased" suppressHydrationWarning>
      <head><script dangerouslySetInnerHTML={{ __html: themeInitScript }} /></head>
      <body className="min-h-full bg-background text-foreground"><ApplicationProvider>{children}</ApplicationProvider></body>
    </html>
  );
}
