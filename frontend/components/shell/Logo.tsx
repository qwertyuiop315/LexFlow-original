import Link from "next/link";

/** 一架天平：左边蓝圆，右边红菱，黄色支点。 */
export function LogoMark() {
  return <svg viewBox="0 0 44 20" aria-hidden="true">
    <path className="lg-beam" d="M5 6.4h34" fill="none" stroke="var(--ink)" strokeWidth="2.2" strokeLinecap="round" />
    <circle className="lg-f" cx="22" cy="6.4" r="5" fill="#ffce3a" />
    <circle className="lg-a" cx="8" cy="12.8" r="6.4" fill="#2140ff" />
    <path className="lg-b" d="M36 6.2l6.6 6.6-6.6 6.6-6.6-6.6z" fill="#ff4a1c" stroke="#ff4a1c" strokeWidth="1.6" strokeLinejoin="round" />
  </svg>;
}

export function Logo({ href = "/" }: { href?: string | null }) {
  const inner = <><LogoMark /><strong>LexFlow</strong></>;
  return href ? <Link href={href} className="logo" aria-label="LexFlow 工作台">{inner}</Link> : <span className="logo">{inner}</span>;
}
