import type { Metadata } from "next";
import { Inter, Manrope, Tinos } from "next/font/google";
import "./globals.css";
import "./offer-intro.css";
import "./interactive-landing.css";
import "./typography-polish.css";
import "./workspace-polish.css";
import "./workspace-ux-upgrade.css";
import "./product-quality.css";
import "./focus-redesign.css";
import "./design-system.css";
import "./motion-system.css";
import "./landing-pro.css";
import "./inner-polish.css";
import "./refine.css";
import { AuthProvider } from "../components/auth/AuthProvider";
import { AppShell } from "../components/shell/AppShell";

const inter = Inter({
  subsets: ["latin"],
  variable: "--font-ssi-inter",
  display: "swap",
});

const tinos = Tinos({
  subsets: ["latin"],
  weight: ["400", "700"],
  style: ["normal", "italic"],
  variable: "--font-ssi-tinos",
  display: "swap",
});

const manrope = Manrope({
  subsets: ["latin"],
  variable: "--font-ssi-manrope",
  display: "swap",
});

export const metadata: Metadata = {
  title: "StudentSuccessful: student career workspace",
  description:
    "Explore a student career workspace with sample opportunities, evidence-based fit analysis, resume preparation and application tracking. This public edition uses fictional demo records by default.",
  icons: {
    icon: [
      { url: "/favicon.svg", type: "image/svg+xml" },
    ],
    apple: [{ url: "/apple-touch-icon.png", sizes: "180x180", type: "image/png" }],
  },
  openGraph: {
    title: "StudentSuccessful: student career workspace",
    description:
      "Explore a student career workspace with sample opportunities, evidence-based fit analysis, resume preparation and application tracking. This public edition uses fictional demo records by default.",
  },
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en" className={`${inter.variable} ${tinos.variable} ${manrope.variable}`}>
      {/* Ignore only harmless <body> attribute differences inserted before React loads
          (e.g. data-smart-converter-loaded by browser/system integrations).
          Do not suppress hydration warnings on application components. */}
      <body className="min-h-screen antialiased" suppressHydrationWarning>
        <AuthProvider>
          <AppShell>{children}</AppShell>
        </AuthProvider>
      </body>
    </html>
  );
}
