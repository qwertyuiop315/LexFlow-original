"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Suspense, useEffect, useRef, useState, type ReactNode } from "react";
import { ChevronDown, LockKeyhole, Menu, MoreHorizontal, Plus, Search, X } from "lucide-react";
import { ContentMatterContext } from "@/components/ContentMatterContext";
import { CaseIntakeDraftProvider } from "@/components/CaseIntakeDraft";
import { GlobalCommandPalette } from "@/components/GlobalCommandPalette";
import { ThemePicker } from "@/components/ThemePicker";
import { WorkspaceModeProvider, WorkspaceModeSwitch, useWorkspaceMode } from "@/components/WorkspaceMode";
import { Logo } from "@/components/shell/Logo";
import { Rail, RailSlot, type RailItem } from "@/components/shell/Rail";
import { Pip } from "@/components/ui/Display";
import { useSlide } from "@/components/ui/Slide";
import { api } from "@/lib/api";
import { GROUPED_NAV, NAVIGATION, PRIMARY_NAV, REGION_NAV, RESEARCH_ENTRIES, SETTINGS_NAV, isNavigationActive, type NavigationGroup } from "@/lib/navigation";
import { isWorkspaceHome, workspaceModeHome } from "@/lib/workspace-mode";

const AREAS: [string, string][] = [
  ["/cases", "cases"], ["/handoff", "cases"], ["/redaction", "research"], ["/content-matters", "matters"], ["/legal-docs", "documents"], ["/counsel", "documents"], ["/ai-case-map", "map"],
  ...GROUPED_NAV[0].items.map((item): [string, string] => [item.href, "evidence"]),
  ["/research", "research"], ["/knowledge", "research"], ["/memory", "research"], ["/benchmark", "research"],
];

function areaOf(path: string) {
  return AREAS.find(([href]) => isNavigationActive(href, path))?.[1] || "home";
}

/** 证据工具、研究资料、案例地图各有几个平级页面，默认用底部轨道切换；案件和首页自己给轨道。 */
function SectionRail({ pathname }: { pathname: string }) {
  const area = areaOf(pathname);
  const [evidence, research] = GROUPED_NAV;
  const entries: { href: string; label: string; short?: string }[] | null = area === "evidence" ? evidence.items
    : area === "research" ? [research.items[0], ...RESEARCH_ENTRIES, ...research.items.slice(1)]
    : area === "map" ? REGION_NAV : null;
  if (!entries) return null;
  // 取最长匹配，/research/laws 不会同时点亮 /research
  const current = [...entries].sort((a, b) => b.href.length - a.href.length).find((item) => isNavigationActive(item.href, pathname));
  const items: RailItem[] = entries.map((item) => ({
    key: item.href, href: item.href, label: item.short || item.label, title: item.label,
    current: item === current, tone: item === current ? "ok" : "none",
  }));
  const at = items.findIndex((item) => item.current);
  const before = items[at - 1], after = items[(at + 1) % items.length];
  return <Rail label={area === "evidence" ? "证据工具" : area === "research" ? "研究资料" : "司法区域"} items={items}
    prev={before && { label: before.label, ariaLabel: `上一项：${before.title}`, href: before.href }}
    next={{ label: after.label, ariaLabel: `下一项：${after.title}`, href: after.href }} />;
}

function GroupTab({ group, pathname }: { group: NavigationGroup; pathname: string }) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const active = group.items.some((item) => isNavigationActive(item.href, pathname));
  useEffect(() => { setOpen(false); }, [pathname]);
  useEffect(() => {
    if (!open) return;
    const outside = (event: PointerEvent) => { if (!root.current?.contains(event.target as Node)) setOpen(false); };
    window.addEventListener("pointerdown", outside);
    return () => window.removeEventListener("pointerdown", outside);
  }, [open]);
  return <div ref={root} className="tab-more" onBlur={(event) => { if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setOpen(false); }}
    onKeyDown={(event) => { if (event.key === "Escape" && open) { event.stopPropagation(); setOpen(false); trigger.current?.focus(); } }}>
    <button ref={trigger} type="button" className="tab" aria-expanded={open} aria-current={active ? "true" : undefined}
      aria-controls={`nav-${group.id}`} onClick={() => setOpen((value) => !value)}>{group.label}<ChevronDown /></button>
    {open && <div className="mega" id={`nav-${group.id}`}><div>
      {group.items.map((item) => <Link key={item.href} href={item.href} prefetch={false} onClick={() => setOpen(false)}
        aria-current={isNavigationActive(item.href, pathname) ? "page" : undefined}>
        <span aria-hidden="true"><item.icon strokeWidth={1.7} /></span><strong>{item.label}</strong><small>{item.description}</small>
      </Link>)}
    </div></div>}
  </div>;
}

export function AppShell({ children }: { children: ReactNode }) {
  return <WorkspaceModeProvider><CaseIntakeDraftProvider><WorkspaceShell>{children}</WorkspaceShell></CaseIntakeDraftProvider></WorkspaceModeProvider>;
}

function WorkspaceShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const { mode } = useWorkspaceMode();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [moreOpen, setMoreOpen] = useState(false);
  const [focusMode, setFocusMode] = useState(false);
  const [commandOpen, setCommandOpen] = useState(false);
  const [serviceOnline, setServiceOnline] = useState<boolean | null>(null);
  const [recheck, setRecheck] = useState(0);
  const [accessRequired, setAccessRequired] = useState(false);
  const [shortcut, setShortcut] = useState("Ctrl K");
  const [railSlot, setRailSlot] = useState<HTMLElement | null>(null);
  const tabs = useSlide<HTMLElement>();
  const drawer = useRef<HTMLElement>(null);
  const more = useRef<HTMLDivElement>(null);
  const home = mode ? workspaceModeHome(mode) : "/";
  const navPath = isWorkspaceHome(pathname) ? "/" : pathname;

  useEffect(() => {
    setAccessRequired(document.documentElement.dataset.lexflowAccessRequired === "true");
    if (/Mac|iPhone|iPad/.test(navigator.platform)) setShortcut("⌘ K");
    const onFocusMode = (event: Event) => setFocusMode(Boolean((event as CustomEvent<{ active?: boolean }>).detail?.active));
    window.addEventListener("lexflow:focus-mode", onFocusMode);
    return () => window.removeEventListener("lexflow:focus-mode", onFocusMode);
  }, []);

  useEffect(() => { setMobileOpen(false); setMoreOpen(false); }, [pathname]);

  useEffect(() => {
    let active = true;
    async function checkHealth() {
      try { await api<{ status: string }>("/health"); if (active) setServiceOnline(true); }
      catch { if (active) setServiceOnline(false); }
    }
    window.addEventListener("online", checkHealth);
    void checkHealth();
    const timer = process.env.NEXT_PUBLIC_DEPLOYMENT_TARGET === "vercel"
      ? undefined : window.setInterval(() => { void checkHealth(); }, 60_000);
    return () => {
      active = false;
      window.removeEventListener("online", checkHealth);
      if (timer !== undefined) window.clearInterval(timer);
    };
  }, [recheck]);

  useEffect(() => {
    function onShortcut(event: KeyboardEvent) {
      if (!event.isComposing && !event.repeat && (event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault(); setMobileOpen(false); setCommandOpen((value) => !value);
      }
    }
    window.addEventListener("keydown", onShortcut);
    return () => window.removeEventListener("keydown", onShortcut);
  }, []);

  useEffect(() => {
    if (!moreOpen) return;
    const outside = (event: PointerEvent) => { if (!more.current?.contains(event.target as Node)) setMoreOpen(false); };
    window.addEventListener("pointerdown", outside);
    return () => window.removeEventListener("pointerdown", outside);
  }, [moreOpen]);

  useEffect(() => {
    if (!mobileOpen) return;
    const previousFocus = document.activeElement as HTMLElement | null;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    drawer.current?.querySelector<HTMLButtonElement>('button[aria-label="关闭导航"]')?.focus();
    const desktop = window.matchMedia("(min-width: 1081px)");
    const close = () => { if (desktop.matches) setMobileOpen(false); };
    desktop.addEventListener("change", close);
    return () => {
      desktop.removeEventListener("change", close);
      document.body.style.overflow = previousOverflow;
      previousFocus?.focus();
    };
  }, [mobileOpen]);

  function lockWorkspace() {
    setMobileOpen(false); setMoreOpen(false);
    window.dispatchEvent(new CustomEvent("lexflow:lock-workspace"));
  }

  return <RailSlot.Provider value={railSlot}><div className="app-shell" data-area={areaOf(pathname)} data-focus={focusMode}>
    <a href="#workspace-content" className="skip-to-content">跳转到主要内容</a>

    <header className="top" inert={mobileOpen}>
      <button type="button" className="icon-button menu-open" aria-label="打开导航" onClick={() => setMobileOpen(true)}><Menu /></button>
      <Logo href={home} />
      <nav ref={tabs} className="tabs" aria-label="主导航">
        {PRIMARY_NAV.map((item) => <Link key={item.href} className="tab" href={item.href === "/" ? home : item.href} prefetch={false}
          aria-current={isNavigationActive(item.href, navPath) ? "page" : undefined} title={item.label}>{item.short || item.label}</Link>)}
        {GROUPED_NAV.map((group) => <GroupTab key={group.id} group={group} pathname={navPath} />)}
      </nav>
      <div className="top-r">
        <button type="button" className="icon-button" aria-label="搜索功能与案件" title={`搜索功能与案件（${shortcut}）`} onClick={() => setCommandOpen(true)}><Search /></button>
        <div ref={more} className="more" onBlur={(event) => { if (!event.currentTarget.contains(event.relatedTarget as Node | null) && event.relatedTarget) setMoreOpen(false); }}
          onKeyDown={(event) => { if (event.key === "Escape" && moreOpen) { event.stopPropagation(); setMoreOpen(false); more.current?.querySelector("button")?.focus(); } }}>
          <button type="button" className="icon-button" aria-label={serviceOnline === false ? "更多，服务未连接" : "更多"} aria-expanded={moreOpen} aria-controls="shell-more" onClick={() => setMoreOpen((value) => !value)}><MoreHorizontal /></button>
          {serviceOnline === false && <span className="offline" aria-hidden="true" />}
          {moreOpen && <div className="menu" id="shell-more">
            <Link href={SETTINGS_NAV.href} onClick={() => setMoreOpen(false)}><SETTINGS_NAV.icon />{SETTINGS_NAV.label}</Link>
            {accessRequired && <button type="button" onClick={lockWorkspace}><LockKeyhole />锁定工作区</button>}
            <ThemePicker />
            <p>服务状态<button type="button" className="svc" aria-live="polite" disabled={serviceOnline !== false}
              onClick={() => { setServiceOnline(null); setRecheck((value) => value + 1); }}>
              <Pip tone={serviceOnline === null ? "none" : serviceOnline ? "ok" : "miss"} />{serviceOnline === null ? "连接中" : serviceOnline ? "服务就绪" : "重新连接"}
            </button></p>
          </div>}
        </div>
        <WorkspaceModeSwitch />
        <Link className="cta" href="/cases/new" aria-label="新建案件" aria-current={pathname === "/cases/new" ? "page" : undefined}><Plus /><b>新建案件</b></Link>
      </div>
    </header>

    {mobileOpen && <div className="drawer-layer" role="dialog" aria-modal="true" aria-label="全局导航" onKeyDown={(event) => {
      if (event.key === "Escape") setMobileOpen(false);
      if (event.key === "Tab") {
        const elements = Array.from(drawer.current?.querySelectorAll<HTMLElement>("a[href],button:not(:disabled)") || []).filter((element) => element.getClientRects().length);
        const first = elements[0], last = elements[elements.length - 1];
        if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last?.focus(); }
        else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus(); }
      }
    }}>
      <button className="scrim" tabIndex={-1} aria-label="关闭导航遮罩" onClick={() => setMobileOpen(false)} />
      <aside ref={drawer} className="drawer">
        <header><Logo href={home} /><button type="button" className="icon-button" aria-label="关闭导航" onClick={() => setMobileOpen(false)}><X /></button></header>
        {NAVIGATION.map((group) => <section key={group.id}><h2>{group.label}</h2><nav aria-label={group.label}>
          {group.items.map((item) => <Link key={item.href} href={item.href === "/" ? home : item.href} prefetch={false} onClick={() => setMobileOpen(false)}
            aria-current={isNavigationActive(item.href, navPath) ? "page" : undefined}><item.icon />{item.label}</Link>)}
        </nav></section>)}
        <nav aria-label="设置">
          <Link href={SETTINGS_NAV.href} onClick={() => setMobileOpen(false)}><SETTINGS_NAV.icon />{SETTINGS_NAV.label}</Link>
          {accessRequired && <button type="button" onClick={lockWorkspace}><LockKeyhole />锁定工作区</button>}
        </nav>
      </aside>
    </div>}

    <main key={pathname} id="workspace-content" tabIndex={-1} className="app-content" inert={mobileOpen}>
      <Suspense fallback={null}><ContentMatterContext /></Suspense>
      {children}
    </main>
    <footer ref={setRailSlot} className="rail" inert={mobileOpen} />
    <SectionRail pathname={pathname} />
    <GlobalCommandPalette open={commandOpen} onOpenChange={setCommandOpen} />
  </div></RailSlot.Provider>;
}
