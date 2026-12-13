"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Suspense, useEffect, useId, useRef, useState, type ReactNode } from "react";
import { ContentMatterContext } from "@/components/ContentMatterContext";
import { CaseIntakeDraftProvider } from "@/components/CaseIntakeDraft";
import { ChevronDown, LockKeyhole, Menu, PanelLeftClose, PanelLeftOpen, Scale, Search, ShieldCheck, X } from "lucide-react";
import { GlobalCommandPalette } from "@/components/GlobalCommandPalette";
import { ThemePicker } from "@/components/ThemePicker";
import { NAVIGATION, SETTINGS_NAV, isNavigationActive, type NavigationGroup } from "@/lib/navigation";
import { api } from "@/lib/api";
import { WorkspaceModeProvider, WorkspaceModeSwitch, useWorkspaceMode } from "@/components/WorkspaceMode";
import { isWorkspaceHome, workspaceModeHome } from "@/lib/workspace-mode";

function Brand({ compact = false }: { compact?: boolean }) {
  return <Link href="/" className={`brand-lockup ${compact ? "brand-lockup-compact" : ""}`} aria-label="LexFlow 工作台">
    <span className="brand-symbol" aria-hidden="true"><Scale size={18} strokeWidth={1.8} /></span>
    {!compact && <span className="brand-wordmark"><strong>LexFlow</strong></span>}
  </Link>;
}

function NavGroup({ group, compact, onNavigate }: { group: NavigationGroup; compact: boolean; onNavigate?: () => void }) {
  const pathname = usePathname();
  const { mode } = useWorkspaceMode();
  const itemActive = (href: string) => href === "/" ? isWorkspaceHome(pathname) : isNavigationActive(href, pathname);
  const hasActive = group.items.some((item) => itemActive(item.href));
  const [expanded, setExpanded] = useState(hasActive);
  const id = useId();
  const GroupIcon = group.icon;
  useEffect(() => { if (hasActive) setExpanded(true); }, [hasActive]);
  const visible = !group.collapsible || expanded;
  return <div className={`nav-group ${compact ? "nav-group-compact" : ""}`}>
    {group.collapsible ? <button type="button" className="nav-group-toggle" aria-expanded={visible} aria-controls={id}
      aria-label={`${visible ? "收起" : "展开"}${group.label}`} title={compact ? group.label : undefined} onClick={() => setExpanded((value) => !value)}>
      {compact && <GroupIcon size={18} />}{!compact && <><span>{group.label}</span><ChevronDown size={13} /></>}
    </button> : !compact && <div className="rail-section-label">{group.label}</div>}
    <div className="nav-group-content" data-expanded={visible} inert={!visible} aria-hidden={!visible}><nav id={id} aria-label={group.label}>
      {group.items.map((item) => {
        const active = itemActive(item.href);
        const Icon = item.icon;
        return <Link key={item.href} href={item.href === "/" && mode ? workspaceModeHome(mode) : item.href} onClick={onNavigate} prefetch={false}
          className={`side-link ${compact ? "side-link-compact" : ""} ${active ? "side-link-active" : ""}`}
          aria-current={active ? "page" : undefined} aria-label={item.label} title={compact ? item.label : undefined}>
          <Icon size={18} strokeWidth={1.8} />{!compact && <span>{item.label}</span>}
        </Link>;
      })}
    </nav></div>
  </div>;
}

export function AppShell({ children }: { children: ReactNode }) {
  return <WorkspaceModeProvider><CaseIntakeDraftProvider><WorkspaceShell>{children}</WorkspaceShell></CaseIntakeDraftProvider></WorkspaceModeProvider>;
}

function WorkspaceShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const { mode } = useWorkspaceMode();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [focusMode, setFocusMode] = useState(false);
  const [commandOpen, setCommandOpen] = useState(false);
  const [serviceOnline, setServiceOnline] = useState<boolean | null>(null);
  const [recheck, setRecheck] = useState(0);
  const [accessRequired, setAccessRequired] = useState(false);
  const [shortcut, setShortcut] = useState("Ctrl K");
  const drawer = useRef<HTMLElement>(null);

  useEffect(() => {
    try { setSidebarCollapsed(window.localStorage.getItem("lexflow:sidebar-collapsed") === "true"); } catch { /* Use expanded navigation. */ }
    setAccessRequired(document.documentElement.dataset.lexflowAccessRequired === "true");
    if (/Mac|iPhone|iPad/.test(navigator.platform)) setShortcut("⌘ K");
    const onFocusMode = (event: Event) => setFocusMode(Boolean((event as CustomEvent<{ active?: boolean }>).detail?.active));
    window.addEventListener("lexflow:focus-mode", onFocusMode);
    return () => window.removeEventListener("lexflow:focus-mode", onFocusMode);
  }, []);

  useEffect(() => { setMobileOpen(false); }, [pathname]);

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
    if (!mobileOpen) return;
    const previousFocus = document.activeElement as HTMLElement | null;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    drawer.current?.querySelector<HTMLButtonElement>('button[aria-label="关闭导航"]')?.focus();
    const desktop = window.matchMedia("(min-width: 1100px)");
    const close = () => { if (desktop.matches) setMobileOpen(false); };
    desktop.addEventListener("change", close);
    return () => {
      desktop.removeEventListener("change", close);
      document.body.style.overflow = previousOverflow;
      previousFocus?.focus();
    };
  }, [mobileOpen]);

  function toggleSidebar() {
    const next = !sidebarCollapsed;
    setSidebarCollapsed(next);
    try { window.localStorage.setItem("lexflow:sidebar-collapsed", String(next)); } catch { /* Session-only navigation. */ }
  }
  function lockWorkspace() { setMobileOpen(false); window.dispatchEvent(new CustomEvent("lexflow:lock-workspace")); }
  const compact = sidebarCollapsed || focusMode;
  const navPath = isWorkspaceHome(pathname) ? "/" : pathname;
  const activeGroup = NAVIGATION.find((group) => group.items.some((item) => isNavigationActive(item.href, navPath)));
  const activeItem = activeGroup?.items.find((item) => isNavigationActive(item.href, navPath));
  const pageLabel = pathname === "/corporate" ? "法务工作台" : pathname === "/lawyer" ? "律师工作台" : pathname.startsWith("/settings") ? "服务设置" : activeItem?.label || "案件工作区";

  const settingsLink = (small = false) => <Link href={SETTINGS_NAV.href} onClick={() => setMobileOpen(false)}
    className={`side-link ${small ? "side-link-compact" : ""}`} aria-label={SETTINGS_NAV.label} title={small ? SETTINGS_NAV.label : undefined}>
    <SETTINGS_NAV.icon size={18} />{!small && <span>{SETTINGS_NAV.label}</span>}
  </Link>;

  return <div className="app-shell" data-workspace-mode={mode || "default"} data-area={pathname.startsWith("/aigc") ? "forensics" : pathname.startsWith("/legal-docs") ? "legal-docs" : "legal"}>
    <a href="#workspace-content" className="skip-to-content">跳转到主要内容</a>
    <aside className={`app-sidebar ${compact ? "app-sidebar-collapsed" : ""}`} aria-label="主导航" inert={mobileOpen}>
      <div className="app-sidebar-brand"><Brand compact={compact} />
        <button type="button" className="sidebar-collapse-button" disabled={focusMode} onClick={toggleSidebar}
          aria-label={focusMode ? "专注模式下导航保持收起" : compact ? "展开导航" : "收起导航"} title={compact ? "展开导航" : "收起导航"}>
          {compact ? <PanelLeftOpen size={17} /> : <PanelLeftClose size={17} />}
        </button>
      </div>
      <div className="workspace-sidebar-mode"><WorkspaceModeSwitch compact={compact} /></div>
      <div className="app-sidebar-nav">{NAVIGATION.map((group) => <NavGroup key={group.id} group={group} compact={compact} />)}</div>
      <div className="app-sidebar-footer">
        {settingsLink(compact)}
        {accessRequired && <button type="button" className={`side-link ${compact ? "side-link-compact" : ""}`} onClick={lockWorkspace} aria-label="锁定工作区" title={compact ? "锁定工作区" : undefined}><LockKeyhole size={17} />{!compact && <span>锁定工作区</span>}</button>}
      </div>
    </aside>

    <header className="app-topbar" inert={mobileOpen}>
      <button type="button" className="icon-button" aria-label="打开导航" onClick={() => setMobileOpen(true)}><Menu size={18} /></button>
      <Brand />
      <button type="button" className="icon-button ml-auto" aria-label="搜索功能与案件" onClick={() => setCommandOpen(true)}><Search size={17} /></button>
      <ThemePicker compact />
    </header>

    {mobileOpen && <div className="mobile-nav-layer" role="dialog" aria-modal="true" aria-label="全局导航" onKeyDown={(event) => {
      if (event.key === "Escape") setMobileOpen(false);
      if (event.key === "Tab") {
        const elements = Array.from(drawer.current?.querySelectorAll<HTMLElement>('a[href],button:not(:disabled)') || []).filter((element) => !element.closest("[inert]") && element.getClientRects().length);
        const first = elements[0], last = elements[elements.length - 1];
        if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last?.focus(); }
        else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus(); }
      }
    }}>
      <button className="mobile-nav-backdrop" tabIndex={-1} aria-label="关闭导航" onClick={() => setMobileOpen(false)} />
      <aside ref={drawer} className="mobile-nav-drawer">
        <div className="mobile-nav-header"><Brand /><button type="button" className="icon-button" aria-label="关闭导航" onClick={() => setMobileOpen(false)}><X size={18} /></button></div>
        <div className="workspace-drawer-mode"><WorkspaceModeSwitch onSelect={() => setMobileOpen(false)} /></div>
        {NAVIGATION.map((group) => <NavGroup key={group.id} group={group} compact={false} onNavigate={() => setMobileOpen(false)} />)}
        <div className="mobile-nav-settings">{settingsLink()}{accessRequired && <button className="side-link" onClick={lockWorkspace}><LockKeyhole size={17} />锁定工作区</button>}</div>
      </aside>
    </div>}

    <div className={`app-main ${compact ? "app-main-collapsed" : ""} ${focusMode ? "app-main-focus" : ""}`} inert={mobileOpen}>
      {!focusMode && <div className="workspace-mobile-mode"><WorkspaceModeSwitch /></div>}
      {!focusMode && <div className="app-desktop-topbar">
        <div className="workspace-location"><span>{activeGroup?.label || "工作空间"}</span><span>/</span><strong>{pageLabel}</strong></div>
        <button type="button" className="desktop-command-trigger" onClick={() => setCommandOpen(true)}><Search size={15} /><span>搜索功能、案件…</span><kbd>{shortcut}</kbd></button>
        <button type="button" className="desktop-topbar-status" aria-live="polite" data-online={serviceOnline === true}
          disabled={serviceOnline !== false} onClick={() => { setServiceOnline(null); setRecheck(value => value + 1); }}>
          <span />{serviceOnline === null ? "连接中" : serviceOnline ? "服务就绪" : "重新连接"}
        </button>
        <ThemePicker />
      </div>}
      <main key={pathname} id="workspace-content" tabIndex={-1} className="app-content"><Suspense fallback={null}><ContentMatterContext/></Suspense>{children}</main>
    </div>
    <GlobalCommandPalette open={commandOpen} onOpenChange={setCommandOpen} />
  </div>;
}
