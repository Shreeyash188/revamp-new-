import { parseDiff } from "./aiFixApi.ts";

export type BoundaryCheck = {
  expression: string;
  side: "minimum" | "maximum";
  limit: number;
  line: number;
};

const integer = /^(?:0|-?[1-9]\d{0,14})$/;
const comparison = /^([a-zA-Z_]\w*(?:\s*[+-]\s*[a-zA-Z_]\w*)?)\s*(<=|>=|<|>)\s*(-?\d+)$/;

// Recognize a single-line rejection guard. Never evaluate repository code.
function guards(text: string, line: number): BoundaryCheck[] {
  if (text.length > 512 || /["'\x60#\/\\]/.test(text)) return [];
  const source = text.trim();
  const python = /^if\s+([^:]+):\s*return\s+-1$/.exec(source);
  const braced = /^(?:[^{};]*\{\s*)?if\s*\(([^()]+)\)\s*(?:return\s+-1;|\{\s*return\s+-1;\s*\})/.exec(source);
  const condition = python?.[1] ?? braced?.[1];
  if (!condition) return [];
  const result: BoundaryCheck[] = [];
  for (const clause of condition.split(python ? /\s+or\s+/ : /\|\|/)) {
    const match = comparison.exec(clause.trim());
    if (!match) {
      // Other simple comparisons may have a variable right-hand side.
      if (/^[A-Za-z_]\w*\s*(?:<=|>=|<|>)\s*[A-Za-z_]\w*$/.test(clause.trim())) continue;
      return [];
    }
    const [, left, operator, raw] = match;
    if (!integer.test(raw)) return [];
    const side = operator.startsWith("<") ? "minimum" : "maximum";
    const limit = Number(raw) + (operator === "<=" ? 1 : operator === ">=" ? -1 : 0);
    if (!integer.test(String(limit))) return [];
    result.push({ expression: left.replace(/\s*([+-])\s*/, " $1 "), side, limit, line });
  }
  return result;
}

export function boundaryChecks(diff: string) {
  if (!diff || diff.length > 150000 || (diff.match(/^\+\+\+ b\//gm)?.length ?? 0) > 1) return [];
  const result: BoundaryCheck[] = [];
  let previous = new Set<string>();
  const key = (item: BoundaryCheck) => [item.expression, item.side, item.limit].join(":");
  for (const row of parseDiff(diff)) {
    if (row.kind === "hunk" || row.kind === "context") {
      previous = new Set();
    } else if (row.kind === "deletion") {
      for (const item of guards(row.content, 0)) previous.add(key(item));
    } else if (row.newLine) {
      for (const item of guards(row.content, row.newLine)) {
        if (!previous.has(key(item))) result.push(item);
        if (result.length >= 4) return result;
      }
    }
  }
  return result;
}

// A witness differs on this clause alone. Other guards may still reject that input.
export function compareLimit(check: BoundaryCheck, input: string) {
  if (!integer.test(input.trim())) return {status: "invalid"} as const;
  const expected = Number(input);
  if (expected === check.limit) return {status: "match"} as const;
  const lower = check.side === "minimum";
  const witness = lower ? Math.max(expected, check.limit) - 1 : Math.min(expected, check.limit) + 1;
  return {status: "conflict", witness, rejected: lower ? witness < check.limit : witness > check.limit} as const;
}
