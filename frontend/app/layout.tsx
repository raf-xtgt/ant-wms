import type { Metadata } from "next"
import { Geist, Geist_Mono } from "next/font/google"
import { TooltipProvider } from "@/components/ui/tooltip"
import { AppShell } from "@/components/app-shell"
import { AuthProvider } from "@/components/providers/auth-provider"
import { LookupProvider } from "@/components/providers/lookup-provider"
import { DevtoolsInit } from "@/lib/devtools"
import "./globals.css"

const geistSans = Geist({
  subsets: ["latin"],
  variable: "--font-geist-sans",
})

const geistMono = Geist_Mono({
  subsets: ["latin"],
  variable: "--font-geist-mono",
})

export const metadata: Metadata = {
  title: "Ant WMS — Warehouse Management",
  description:
    "AI powered warehouse management system designed for frictionless operations.",
}

export default function RootLayout({
  children,
}: {
  children: React.ReactNode
}) {
  return (
    <html lang="en" className="bg-background">
      <body
        className={`${geistSans.variable} ${geistMono.variable} font-sans antialiased`}
      >
        <DevtoolsInit />
        <AuthProvider>
          <LookupProvider>
            <TooltipProvider delayDuration={200}>
              <AppShell>{children}</AppShell>
            </TooltipProvider>
          </LookupProvider>
        </AuthProvider>
      </body>
    </html>
  )
}
