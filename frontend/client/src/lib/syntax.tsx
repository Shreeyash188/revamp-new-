import React from "react";

/**
 * Minimal, dependency-free syntax highlighter for diff views.
 *
 * It is intentionally heuristic (not a full grammar): comments, strings,
 * numbers, keywords, types and call sites are enough to make a patch readable
 * without shipping a multi-megabyte highlighter.
 */

export type SyntaxLang = "clike" | "hash" | "dash" | "xml" | "plain";

const KEYWORDS = new Set(
  [
    "abstract", "as", "assert", "async", "await", "base", "break", "case", "catch", "class", "const",
    "constructor", "continue", "debugger", "declare", "def", "default", "defer", "delete", "do", "elif",
    "else", "enum", "except", "export", "extends", "extern", "false", "final", "finally", "float", "for",
    "from", "func", "function", "get", "global", "goto", "if", "implements", "import", "in", "instanceof",
    "int", "interface", "internal", "is", "lambda", "let", "local", "long", "match", "mut", "namespace",
    "new", "nil", "none", "not", "null", "nullptr", "of", "operator", "or", "package", "pass", "private",
    "protected", "pub", "public", "raise", "readonly", "return", "sealed", "set", "short", "static", "strictfp",
    "string", "struct", "super", "switch", "synchronized", "this", "throw", "throws", "trait", "transient",
    "true", "try", "type", "typeof", "undefined", "union", "unsafe", "use", "val", "var", "virtual", "void",
    "volatile", "when", "where", "while", "with", "yield",
  ].map((word) => word.toLowerCase())
);

const STATEMENT_KEYWORDS = new Set(
  [
    "assert", "await", "case", "catch", "delete", "do", "else", "for", "if", "instanceof", "lock", "match",
    "new", "return", "super", "switch", "this", "throw", "throws", "try", "typeof", "using", "void", "when",
    "while", "with", "yield",
  ].map((word) => word.toLowerCase())
);

const LANG_BY_EXTENSION: Record<string, SyntaxLang> = {
  java: "clike",
  kt: "clike",
  kts: "clike",
  js: "clike",
  jsx: "clike",
  ts: "clike",
  tsx: "clike",
  c: "clike",
  h: "clike",
  cc: "clike",
  cpp: "clike",
  hpp: "clike",
  cs: "clike",
  go: "clike",
  rs: "clike",
  swift: "clike",
  php: "clike",
  scala: "clike",
  py: "hash",
  rb: "hash",
  sh: "hash",
  bash: "hash",
  zsh: "hash",
  yml: "hash",
  yaml: "hash",
  tf: "hash",
  sql: "dash",
  lua: "dash",
  xml: "xml",
  html: "xml",
  svg: "xml",
  vue: "xml",
};

export function languageForPath(filePath: string): SyntaxLang {
  const extension = filePath.split(".").pop()?.toLowerCase() ?? "";
  return LANG_BY_EXTENSION[extension] ?? "clike";
}

const TOKEN_CLASS = {
  keyword: "text-syntax-keyword",
  string: "text-syntax-string",
  number: "text-syntax-number",
  comment: "text-syntax-comment italic",
  type: "text-syntax-type",
  call: "text-syntax-call",
  plain: "",
} as const;

type TokenType = keyof typeof TOKEN_CLASS;

const IDENT_START = /[A-Za-z_$]/;

function lineCommentFor(lang: SyntaxLang): RegExp | null {
  if (lang === "hash") return /#[^\n]*/y;
  if (lang === "dash") return /--[^\n]*/y;
  if (lang === "clike") return /\/\/[^\n]*/y;
  return null;
}

function blockCommentFor(lang: SyntaxLang): RegExp | null {
  return lang === "clike" || lang === "hash" ? /\/\*[\s\S]*?\*\//y : null;
}

const STRING_RE = /"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`/y;
const NUMBER_RE = /\b\d[\d_]*(?:\.\d+)?(?:[eE][+-]?\d+)?\b/y;
const IDENT_RE = /[A-Za-z_$][\w$]*/y;

/**
 * Highlight a single line of code.
 */
export function highlightLine(line: string, lang: SyntaxLang): React.ReactNode {
  if (!line) return " ";

  const tokens: React.ReactNode[] = [];
  let index = 0;
  let key = 0;

  const push = (type: TokenType, value: string) => {
    const className = TOKEN_CLASS[type];
    tokens.push(
      className ? (
        <span key={`t${key++}`} className={className}>
          {value}
        </span>
      ) : (
        <span key={`t${key++}`}>{value}</span>
      )
    );
  };

  while (index < line.length) {
    const rest = line.slice(index);

    const lineComment = lineCommentFor(lang);
    if (lineComment) {
      lineComment.lastIndex = 0;
      const match = lineComment.exec(rest);
      if (match && match.index === 0) {
        push("comment", match[0]);
        return tokens;
      }
    }

    const blockComment = blockCommentFor(lang);
    if (blockComment) {
      blockComment.lastIndex = 0;
      const match = blockComment.exec(rest);
      if (match && match.index === 0) {
        push("comment", match[0]);
        index += match[0].length;
        continue;
      }
    }

    STRING_RE.lastIndex = 0;
    const stringMatch = STRING_RE.exec(rest);
    if (stringMatch && stringMatch.index === 0) {
      push("string", stringMatch[0]);
      index += stringMatch[0].length;
      continue;
    }

    NUMBER_RE.lastIndex = 0;
    const numberMatch = NUMBER_RE.exec(rest);
    if (numberMatch && numberMatch.index === 0) {
      push("number", numberMatch[0]);
      index += numberMatch[0].length;
      continue;
    }

    if (IDENT_START.test(rest[0])) {
      IDENT_RE.lastIndex = 0;
      const identMatch = IDENT_RE.exec(rest);
      const word = identMatch ? identMatch[0] : rest[0];
      const after = rest.slice(word.length);
      const isCall = /^\s*\(/.test(after);
      const lower = word.toLowerCase();
      const isType = /^[A-Z]/.test(word);
      const isStatement = STATEMENT_KEYWORDS.has(lower);
      const isKeyword = KEYWORDS.has(lower);

      if (isKeyword && isStatement) push("keyword", word);
      else if (isType) push("type", word);
      else if (isCall) push("call", word);
      else if (isKeyword) push("keyword", word);
      else push("plain", word);

      index += word.length;
      continue;
    }

    push("plain", rest[0]);
    index += 1;
  }

  return tokens;
}
