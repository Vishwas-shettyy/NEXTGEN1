import type { Metadata } from "next";
import { Inter } from "next/font/google";

import { ToastProvider } from "@/components/Toast";
import TopBar from "@/components/TopBar";
import { AuthProvider } from "@/lib/auth";
import "./globals.css";

const inter = Inter({ variable: "--font-inter", subsets: ["latin"] });

export const metadata: Metadata = {
  title: "SymbioMatch",
  description: "A marketplace for industrial by-products: upload a PDF, get matched, close the deal.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={`${inter.variable} h-full antialiased`}>
      <body className="flex min-h-full flex-col">
        <AuthProvider>
          <ToastProvider>
            <TopBar />
            <main className="flex flex-1 flex-col">{children}</main>
          </ToastProvider>
        </AuthProvider>
      </body>
    </html>
  );
}
