"use client";
// PWA registration + WebSocket → Notification bridge (in-app alerts even when
// the tab is backgrounded; server-side push via VAPID when configured).
import { useEffect } from "react";
import { usePathname } from "next/navigation";

export function PWARegister() {
  const pathname = usePathname();
  useEffect(() => {
    if (typeof window === "undefined") return;
    if (!("serviceWorker" in navigator)) return;
    const register = () => {
      navigator.serviceWorker
        .register("/sw.js")
        .then((reg) => {
          // ask for notification permission so in-app "push" can show OS banners
          if ("Notification" in window && Notification.permission === "default") {
            Notification.requestPermission().catch(() => {});
          }
        })
        .catch(() => {});
    };
    if (document.readyState === "complete") register();
    else window.addEventListener("load", register, { once: true });
  }, [pathname]);
  return null;
}
