import { ModelBenchmarkCenter } from "@/components/ModelBenchmarkCenter";
import "./benchmark.css";

export const metadata = {
  title: "模型评测中心 · LexFlow",
  description: "检测模型在公开基准集上的真实质量评测：混淆矩阵、核心指标与分组构成。",
};

export default function BenchmarkPage() {
  return <ModelBenchmarkCenter />;
}
