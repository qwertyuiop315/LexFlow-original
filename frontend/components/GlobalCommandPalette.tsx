"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import { api, type CaseItem, type MemoryItem } from "@/lib/api";
import { NAVIGATION, SETTINGS_NAV } from "@/lib/navigation";
import { useWorkspaceMode } from "@/components/WorkspaceMode";
import { workspaceModeHome } from "@/lib/workspace-mode";
import {
  BookOpenCheck,
  BriefcaseBusiness,
  Command,
  CornerDownLeft,
  Home,
  Plus,
  Search,
  SearchCheck,
  ShieldCheck,
  X,
} from "lucide-react";

type CommandItem = {
  href: string;
  label: string;
  description: string;
  keywords: string;
  icon: typeof Home;
  primary?: boolean;
  category?: string;
};

const COMMANDS: CommandItem[] = [
  { href: "/cases/new", label: "新建案件", description: "录入材料并开始分析", keywords: "create 新建 创建 案件", icon: Plus, primary: true },
  ...NAVIGATION.flatMap((group) => group.items.map((item) => ({ ...item, category: group.label }))),
  { href: "/redaction", label: "材料脱敏", description: "进入案件材料安全处理", keywords: "redaction 脱敏 材料 隐私", icon: ShieldCheck },
  { href: "/research/laws", label: "法律依据", description: "选择案件核验法规来源", keywords: "laws 法规 法律依据 来源", icon: BookOpenCheck },
  { href: "/research/cases", label: "类案参考", description: "选择案件比较裁判案例", keywords: "cases 类案 案例 裁判", icon: SearchCheck },
  SETTINGS_NAV,
];

export function GlobalCommandPalette({ open, onOpenChange }: { open: boolean; onOpenChange: (open: boolean) => void }) {
  const router = useRouter();
  const pathname = usePathname();
  const { mode } = useWorkspaceMode();
  const inputRef = useRef<HTMLInputElement>(null);
  const [query, setQuery] = useState("");
  const [activeIndex, setActiveIndex] = useState(0);
  const [records, setRecords] = useState<CommandItem[]>([]);
  const [indexState, setIndexState] = useState("");
  const dialogRef = useRef<HTMLElement>(null);

  const filtered = useMemo(() => {
    const tokens = query.normalize("NFKC").trim().toLowerCase().split(/\s+/).filter(Boolean);
    if (!tokens.length) return [...COMMANDS.slice(0, 7), ...records.slice(0, 4)];
    return [...COMMANDS, ...records].filter((item) =>
      tokens.every((token) => `${item.label} ${item.description} ${item.keywords}`.normalize("NFKC").toLowerCase().includes(token)),
    ).sort((a, b) => {
      const score = (item: CommandItem) => tokens.reduce((sum, token) => {
        const label = item.label.toLowerCase();
        const aliases = item.keywords.toLowerCase().split(/\s+/);
        return sum + (label === token ? 8 : label.includes(token) ? 4 : 0)
          + (aliases.includes(token) ? 6 : aliases.some((alias) => alias.includes(token)) ? 1 : 0)
          + (item.description.toLowerCase().includes(token) ? 1 : 0);
      }, 0);
      return score(b) - score(a);
    }).slice(0, 30);
  }, [query, records]);

  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    const { signal } = controller;
    setIndexState("正在读取索引");
    setRecords([]);
    Promise.allSettled([api<CaseItem[]>("/cases", { signal }), api<MemoryItem[]>("/memory", { signal })]).then(([caseResult, memoryResult]) => {
      if (signal.aborted) return;
      const cases = caseResult.status === "fulfilled" ? caseResult.value.filter(item => !item.deleted_at) : [];
      const memories = memoryResult.status === "fulfilled" ? memoryResult.value : [];
      setRecords([
        ...cases.map((item) => ({ href: `/cases/${item.id}`, label: item.title,
          description: `${item.case_no || `LF-${item.id}`} · ${item.case_type}`,
          keywords: `${item.claimant} ${item.employer} ${item.handler} ${item.summary}`,
          icon: BriefcaseBusiness, category: "案件" })),
        ...memories.map((item) => ({ href: `/memory?q=${encodeURIComponent(item.title)}`, label: item.title,
          description: item.category, keywords: `${item.legal_issue} ${item.tags.join(" ")} ${item.rule_summary}`,
          icon: BookOpenCheck, category: "法律记忆" })),
      ]);
      const missing = [caseResult.status === "rejected" && "案件", memoryResult.status === "rejected" && "法律记忆"].filter(Boolean);
      setIndexState(missing.length ? missing.join("、") + "暂不可用" : `${cases.length} 个案件 · ${memories.length} 条法律记忆`);
    });
    return () => controller.abort();
  }, [open]);

  useEffect(() => {
    onOpenChange(false);
  }, [pathname, onOpenChange]);

  useEffect(() => {
    if (!open) return;
    const previousFocus = document.activeElement as HTMLElement | null;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    setQuery("");
    setActiveIndex(0);
    const timer = window.setTimeout(() => inputRef.current?.focus(), 0);
    return () => {
      window.clearTimeout(timer);
      document.body.style.overflow = previousOverflow;
      previousFocus?.focus();
    };
  }, [open]);

  useEffect(() => {
    setActiveIndex((index) => Math.min(index, Math.max(filtered.length - 1, 0)));
  }, [filtered.length]);

  useEffect(() => {
    if (open) dialogRef.current?.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: "nearest" });
  }, [open, activeIndex, query]);

  function navigate(item: CommandItem) {
    onOpenChange(false);
    router.push(item.href === "/" && mode ? workspaceModeHome(mode) : item.href);
  }

  if (!open) return null;

  return (
    <div className="command-palette-layer" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onOpenChange(false); }}>
      <section
        ref={dialogRef}
        className="command-palette"
        role="dialog"
        aria-modal="true"
        aria-labelledby="command-palette-title"
        onKeyDown={(event) => {
          if (event.nativeEvent.isComposing || event.keyCode === 229) return;
          if (event.key === "Escape") onOpenChange(false);
          if (event.key === "Tab") {
            const elements = dialogRef.current?.querySelectorAll<HTMLElement>("button:not(:disabled):not([tabindex='-1']),input");
            const first = elements?.[0], last = elements?.[elements.length - 1];
            if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last?.focus(); }
            else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus(); }
          }
          if (event.target !== inputRef.current) return;
          if (event.key === "ArrowDown") {
            event.preventDefault();
            setActiveIndex((index) => filtered.length ? (index + 1) % filtered.length : 0);
          }
          if (event.key === "ArrowUp") {
            event.preventDefault();
            setActiveIndex((index) => filtered.length ? (index - 1 + filtered.length) % filtered.length : 0);
          }
          if (event.key === "Enter" && filtered[activeIndex]) {
            event.preventDefault();
            navigate(filtered[activeIndex]);
          }
        }}
      >
        <header className="command-palette-header">
          <div className="flex min-w-0 items-center gap-3">
            <span className="command-palette-mark"><Command size={17} /></span>
            <div className="min-w-0">
              <h2 id="command-palette-title" className="text-sm font-semibold text-ink">工作区检索</h2>
              <p className="text-xs text-slate-500" role="status">{indexState}</p>
            </div>
          </div>
          <button type="button" className="button-ghost h-8 w-8 p-0" aria-label="关闭快速操作" onClick={() => onOpenChange(false)}><X size={16} /></button>
        </header>

        <div className="command-palette-search">
          <Search size={18} className="shrink-0 text-slate-400" />
          <input
            ref={inputRef}
            value={query}
            onChange={(event) => { setQuery(event.target.value); setActiveIndex(0); }}
            placeholder="搜索功能、案号、当事人或法律记忆"
            aria-label="搜索操作"
            role="combobox"
            aria-autocomplete="list"
            aria-expanded="true"
            aria-controls="command-results"
            aria-activedescendant={filtered[activeIndex] ? `command-result-${activeIndex}` : undefined}
            autoComplete="off"
          />
          <kbd>Esc</kbd>
        </div>

        <div className="command-palette-list" role="listbox" id="command-results" aria-label="可用操作">
          {filtered.map((item, index) => {
            const Icon = item.icon;
            const active = index === activeIndex;
            return (
              <button
                type="button"
                role="option"
                aria-selected={active}
                key={`${item.href}-${index}`}
                id={`command-result-${index}`}
                tabIndex={-1}
                onMouseDown={event => event.preventDefault()}
                className={`command-palette-item ${active ? "command-palette-item-active" : ""}`}
                onMouseEnter={() => setActiveIndex(index)}
                onClick={() => navigate(item)}
              >
                <span className={`command-palette-item-icon ${item.primary ? "command-palette-item-icon-primary" : ""}`}><Icon size={17} /></span>
                <span className="min-w-0 flex-1 text-left">
                  <span className="block text-sm font-medium text-ink">{item.label}</span>
                  <span className="block truncate text-xs text-slate-500">{item.category ? `${item.category} · ` : ""}{item.description}</span>
                </span>
                {active && <CornerDownLeft size={14} className="text-slate-400" />}
              </button>
            );
          })}
          {!filtered.length && (
            <div className="command-palette-empty">
              <Search size={20} />
              <span>无匹配结果</span>
            </div>
          )}
        </div>

        <footer className="command-palette-footer"><span>{filtered.length} 条结果</span></footer>
      </section>
    </div>
  );
}
