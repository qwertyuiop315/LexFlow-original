import { AudioLines, BookOpen, BookOpenCheck, BriefcaseBusiness, FileText, Film, Gauge, LayoutDashboard, Map, ScanFace, ScanSearch, ScanText, Scale, Settings, ShieldCheck, type LucideIcon } from "lucide-react";

import { FileCode2 } from "lucide-react";

export type NavigationItem = { href: string; label: string; description: string; keywords: string; icon: LucideIcon };
export type NavigationGroup = { id: string; label: string; icon: LucideIcon; collapsible?: boolean; items: NavigationItem[] };

export const NAVIGATION: NavigationGroup[] = [
  { id: "workspace", label: "工作空间", icon: BriefcaseBusiness, items: [
    { href: "/", label: "工作台", description: "常用工具与最近案件", keywords: "home 首页 待办", icon: LayoutDashboard },
    { href: "/content-matters", label: "内容核验任务", description: "核验记录与任务材料", keywords: "任务 场景 版权 仿声 换脸 核验", icon: ShieldCheck },
    { href: "/ai-case-map", label: "AI 法律案例地图", description: "浏览司法判例与监管案例", keywords: "AI case map 案例 地图 图谱", icon: Map },
    { href: "/cases", label: "案件管理", description: "查找和继续办理案件", keywords: "case 全部 案件 工作区", icon: BriefcaseBusiness },
    { href: "/legal-docs", label: "法律文书", description: "从案件生成和审阅法律意见", keywords: "文书 报告 意见书 documents", icon: FileText },
    { href: "/counsel", label: "律师建议与初稿", description: "从已采纳证据研判缺口并起草文书", keywords: "补证 律师函 起诉状 答辩状 备忘录", icon: Scale },
  ] },
  { id: "evidence", label: "证据工具", icon: ScanSearch, items: [
    { href: "/ai-origin", label: "AI 生成来源分析", description: "核对媒体、中文文本与源码的生成线索", keywords: "AI 来源 生成 标识 C2PA 元数据", icon: ShieldCheck },
    { href: "/software-comparison", label: "软件作品技术比较", description: "比较两份源码与共同上游，定位对应行", keywords: "软件 代码 源码 指纹 比对 知识产权 著作权", icon: FileCode2 },
    { href: "/ocr", label: "图片与扫描件识别", description: "提取图片、扫描 PDF 中的文字", keywords: "OCR 文字识别 扫描 中文 材料 recognition", icon: ScanText },
    { href: "/aigc", label: "AI / 深伪检测", description: "对图片和视频运行本地模型初筛", keywords: "AI 成分 合成 生成 真假 检测 deepfake synthetic", icon: ScanSearch },
    { href: "/copyright/video-verification", label: "视频二创比对", description: "比对相似片段与权利线索", keywords: "video copyright 视频 二创 版权 侵权 相似度 比对", icon: Film },
    { href: "/audio", label: "音频仿声检测", description: "逐段检查语音合成与转换线索", keywords: "音频 仿声 录音 voice audio spoof AASIST 克隆", icon: AudioLines },
    { href: "/vision", label: "视频证据定位", description: "定位人物、目标与关键画面", keywords: "YOLO 人脸 追踪 证据 定位 video face tracking", icon: ScanFace },
  ] },
  { id: "research", label: "研究与资料", icon: BookOpen, collapsible: true, items: [
    { href: "/research", label: "法律研究", description: "检索法律依据与类案参考", keywords: "research 法律 研究 检索 法规 类案", icon: Scale },
    { href: "/knowledge", label: "法律知识库", description: "查阅专业知识与资料", keywords: "知识库 knowledge", icon: BookOpen },
    { href: "/memory", label: "法律记忆", description: "已审阅的法律分析", keywords: "memory 法律 记忆", icon: BookOpenCheck },
  ] },
  { id: "advanced", label: "更多工具", icon: Gauge, collapsible: true, items: [
    { href: "/benchmark", label: "模型评测", description: "检查模型评测记录与指标", keywords: "benchmark 测试 评测 模型", icon: Gauge },
  ] },
];

export const SETTINGS_NAV: NavigationItem = { href: "/settings/ai", label: "服务设置", description: "配置分析引擎与数据来源", keywords: "settings 设置 服务 接入 模型", icon: Settings };
export const COMMON_TOOLS = NAVIGATION.find((group) => group.id === "evidence")!.items;
export function isNavigationActive(href: string, path: string) {
  return href === "/" ? path === "/" : path === href || path.startsWith(`${href}/`);
}
