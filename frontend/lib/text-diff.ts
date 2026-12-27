export type Piece = { kind: "same" | "gone" | "new"; text: string };

/** 逐字比较两段话。代号、数字和英文单词当成一个整体，免得「2800」改成「3000」时被拆开标。 */
export function textDiff(before: string, after: string) {
  const a = words(before), b = words(after);
  let start = 0, end = 0;
  while (start < a.length && start < b.length && a[start] === b[start]) start += 1;
  while (end < a.length - start && end < b.length - start && a[a.length - 1 - end] === b[b.length - 1 - end]) end += 1;
  const pieces: Piece[] = [
    { kind: "same", text: a.slice(0, start).join("") },
    ...tidy(compare(a.slice(start, a.length - end), b.slice(start, b.length - end))),
    { kind: "same", text: a.slice(a.length - end).join("") },
  ];
  return pieces.filter((piece) => piece.text);
}

function words(text: string) {
  return text.match(/【[^【】]*】|[A-Za-z0-9.]+|[\uD800-\uDBFF][\uDC00-\uDFFF]|[^]/g) ?? [];
}

/** 最长公共子序列。common[i][j] 是 a 从第 i 个、b 从第 j 个往后，最多有几个词能对上。 */
function compare(a: string[], b: string[]) {
  const common = Array.from({ length: a.length + 1 }, () => new Uint16Array(b.length + 1));
  for (let i = a.length - 1; i >= 0; i -= 1) {
    for (let j = b.length - 1; j >= 0; j -= 1) {
      common[i][j] = a[i] === b[j] ? common[i + 1][j + 1] + 1 : Math.max(common[i + 1][j], common[i][j + 1]);
    }
  }
  const runs: Piece[] = [];
  const add = (kind: Piece["kind"], text: string) => {
    const last = runs[runs.length - 1];
    if (last?.kind === kind) last.text += text;
    else runs.push({ kind, text });
  };
  let i = 0, j = 0;
  while (i < a.length && j < b.length) {
    if (a[i] === b[j]) { add("same", a[i]); i += 1; j += 1; }
    else if (common[i + 1][j] >= common[i][j + 1]) { add("gone", a[i]); i += 1; }
    else { add("new", b[j]); j += 1; }
  }
  add("gone", a.slice(i).join(""));
  add("new", b.slice(j).join(""));
  return runs;
}

/** 一处改动先列删掉的，再列新写的。两处改动中间只隔一个字就并成一处，不然满屏碎片没法读。 */
function tidy(runs: Piece[]) {
  const pieces: Piece[] = [];
  let gone = "", added = "";
  const finish = () => {
    pieces.push({ kind: "gone", text: gone }, { kind: "new", text: added });
    gone = added = "";
  };
  for (const run of runs) {
    if (run.kind === "same" && run.text.length > 1) { finish(); pieces.push(run); continue; }
    if (run.kind !== "new") gone += run.text;
    if (run.kind !== "gone") added += run.text;
  }
  finish();
  return pieces;
}
