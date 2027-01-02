"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

export default function SiteNav() {
  const pathname = usePathname();
  const items = [
    { href: "/", label: "New submission", active: pathname === "/" },
    { href: "/submissions", label: "Submissions", active: pathname.startsWith("/submissions") },
  ];
  return (
    <nav className="site-nav" aria-label="Application">
      {items.map((item) => (
        <Link key={item.href} href={item.href} className={item.active ? "active" : ""} aria-current={item.active ? "page" : undefined}>
          {item.label}
        </Link>
      ))}
    </nav>
  );
}
