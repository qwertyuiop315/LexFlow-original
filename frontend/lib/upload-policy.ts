const LOCAL_MAX_UPLOAD_SIZE_BYTES = 20 * 1024 * 1024;
const VERCEL_MAX_UPLOAD_SIZE_BYTES = 4_000_000;

const isHosted = process.env.NODE_ENV === "production" && process.env.NEXT_PUBLIC_LOCAL_WORKBENCH !== "true" && process.env.NEXT_PUBLIC_DEPLOYMENT_TARGET !== "container";

export const MAX_UPLOAD_SIZE_BYTES = isHosted
  ? VERCEL_MAX_UPLOAD_SIZE_BYTES
  : LOCAL_MAX_UPLOAD_SIZE_BYTES;

export const MAX_UPLOAD_SIZE_LABEL = isHosted ? "4 MB" : "20 MB";

export function uploadValidationError(files: File[]): string | null {
  const oversized = files.find((file) => file.size > MAX_UPLOAD_SIZE_BYTES);
  if (oversized) return `${oversized.name} 超过 ${MAX_UPLOAD_SIZE_LABEL} 上传上限。`;

  const totalSize = files.reduce((sum, file) => sum + file.size, 0);
  if (totalSize > MAX_UPLOAD_SIZE_BYTES) {
    return `本次所选材料总计超过 ${MAX_UPLOAD_SIZE_LABEL} 上传上限，请分次提交。`;
  }
  return null;
}
