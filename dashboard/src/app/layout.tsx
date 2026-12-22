import type { Metadata, Viewport } from "next";
import localFont from "next/font/local";
import type { CSSProperties, ReactNode } from "react";
import Stars from "@/components/Stars";
import siteConfig from "@/config/site.json";
import { eclWaterfall, theme } from "@/lib/data";
import "./globals.css";

const heading = localFont({
  src: "../../node_modules/@fontsource-variable/inter-tight/files/inter-tight-latin-wght-normal.woff2",
  weight: "100 900",
  display: "swap",
  preload: true,
  adjustFontFallback: false,
  variable: "--font-heading",
});
const body = localFont({
  src: "../../node_modules/@fontsource-variable/source-sans-3/files/source-sans-3-latin-wght-normal.woff2",
  weight: "200 900",
  display: "swap",
  preload: false,
  adjustFontFallback: false,
  variable: "--font-body",
});

const site = process.env.NEXT_PUBLIC_SITE_URL || siteConfig.url;
const { title: finding, alt } = eclWaterfall();
const title = "Credit Risk Lab";
const image = { url: "/og.png", width: 1200, height: 630, alt };

export const metadata: Metadata = {
  metadataBase: new URL(site),
  title,
  description: finding,
  alternates: { canonical: "/" },
  openGraph: { title, description: finding, type: "website", url: "/", images: [image] },
  twitter: { card: "summary_large_image", title, description: finding, images: [image] },
};
export const viewport: Viewport = { themeColor: theme.background, colorScheme: "dark" };

export default function Layout({ children }: { children: ReactNode }) {
  const vars = Object.fromEntries(Object.entries(theme).filter(([, v]) => typeof v === "string").map(([k, v]) => [`--${k}`, v])) as CSSProperties;
  return (
    <html lang="en" className={`${heading.variable} ${body.variable}`} style={vars}>
      <body>
        <Stars />
        {children}
      </body>
    </html>
  );
}
