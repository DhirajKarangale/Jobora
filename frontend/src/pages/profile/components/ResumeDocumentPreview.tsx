import * as React from "react";
import {
  FileText,
  Printer,
  ZoomIn,
  ZoomOut,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { cn } from "@/lib/utils";
import { AccordionGroup, AccordionItem } from "./AccordionGroup";

/* ---------------- LaTeX Parsing Helpers ---------------- */

interface SourceSpan {
  start: number;
  end: number;
  raw: string;
}

interface ParsedItem extends SourceSpan {
  id: string;
}

interface ParsedBlock {
  kind: "subsection" | "paragraph" | "skillslist" | "itemize";
  raw?: string;
  start?: number;
  end?: number;
  items?: ParsedItem[];
  id: string;
}

interface ParsedSection {
  id: string;
  title: string;
  titleSpan: SourceSpan;
  blocks: ParsedBlock[];
}

interface ParsedResumeDoc {
  marginX: string;
  marginY: string;
  headerBlocks: SourceSpan[];
  sections: ParsedSection[];
  rawBodyStart: number;
  rawBodyEnd: number;
}

/**
 * Strips unescaped % comments inside a slice for rendering while preserving exact characters when needed.
 */
function stripLatexComments(input: string): string {
  const lines = input.split(/\r?\n/);
  const out: string[] = [];
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    let cut = -1;
    for (let j = 0; j < line.length; j++) {
      if (line[j] === "\\") {
        j++;
        continue;
      }
      if (line[j] === "%") {
        cut = j;
        break;
      }
    }
    if (cut !== -1) {
      const before = line.slice(0, cut);
      if (before.trim().length > 0) {
        // Trailing % joins directly to next line without space
        if (i + 1 < lines.length) {
          lines[i + 1] = before + lines[i + 1].trimStart();
          continue;
        }
        out.push(before);
      }
    } else {
      out.push(line);
    }
  }
  return out.join("\n");
}

function findMatchingBrace(src: string, openIdx: number): number {
  let depth = 0;
  for (let i = openIdx; i < src.length; i++) {
    const ch = src[i];
    if (ch === "\\") {
      i++;
      continue;
    }
    if (ch === "{") depth++;
    else if (ch === "}") {
      depth--;
      if (depth === 0) return i;
    }
  }
  return -1;
}

function isCommentedOutAt(src: string, idx: number): boolean {
  const lineStart = src.lastIndexOf("\n", idx - 1) + 1;
  for (let i = lineStart; i < idx; i++) {
    if (src[i] === "\\") {
      i++;
      continue;
    }
    if (src[i] === "%") return true;
  }
  return false;
}

function extractLength(preamble: string, name: string, fallback: string): string {
  const re = new RegExp(`\\\\setlength\\{\\\\${name}\\}\\{([^}]+)\\}`);
  const m = re.exec(preamble);
  return m?.[1]?.trim() || fallback;
}

function parseListItems(source: string, envStart: number, envEnd: number, prefix: string): ParsedItem[] {
  const items: ParsedItem[] = [];
  const slice = source.slice(envStart, envEnd);
  const itemMatches: number[] = [];
  const re = /\\item\b/g;
  let m: RegExpExecArray | null;
  while ((m = re.exec(slice)) !== null) {
    if (!isCommentedOutAt(source, envStart + m.index)) {
      itemMatches.push(m.index);
    }
  }

  for (let i = 0; i < itemMatches.length; i++) {
    const cmdStart = envStart + itemMatches[i];
    let contentStart = cmdStart + 5; // length of "\item"
    while (contentStart < envEnd && /[ \t]/.test(source[contentStart])) contentStart++;
    const nextCmdStart = i + 1 < itemMatches.length ? envStart + itemMatches[i + 1] : envEnd;
    let contentEnd = nextCmdStart;
    while (contentEnd > contentStart && /\s/.test(source[contentEnd - 1])) contentEnd--;
    if (contentEnd > contentStart) {
      items.push({
        id: `${prefix}_${i}`,
        start: contentStart,
        end: contentEnd,
        raw: source.slice(contentStart, contentEnd),
      });
    }
  }
  return items;
}

function parseLatexResume(source: string): ParsedResumeDoc {
  const beginDocToken = "\\begin{document}";
  const endDocToken = "\\end{document}";
  const beginIdx = source.indexOf(beginDocToken);
  const endIdx = source.lastIndexOf(endDocToken);

  const preamble = beginIdx !== -1 ? source.slice(0, beginIdx) : "";
  const rawBodyStart = beginIdx !== -1 ? beginIdx + beginDocToken.length : 0;
  const rawBodyEnd = endIdx !== -1 && endIdx > rawBodyStart ? endIdx : source.length;

  const marginX = extractLength(preamble, "PageMarginX", "0.35in");
  const marginY = extractLength(preamble, "PageMarginY", "0.2in");

  // Locate all uncommented \section{...} commands
  const sectionStarts: Array<{ cmdStart: number; cmdEnd: number; titleStart: number; titleEnd: number; title: string }> = [];
  const secRe = /\\section\*?\{/g;
  let m: RegExpExecArray | null;
  while ((m = secRe.exec(source)) !== null) {
    if (m.index < rawBodyStart || m.index >= rawBodyEnd) continue;
    if (isCommentedOutAt(source, m.index)) continue;
    const braceOpen = m.index + m[0].length - 1;
    const braceClose = findMatchingBrace(source, braceOpen);
    if (braceClose === -1) continue;
    sectionStarts.push({
      cmdStart: m.index,
      cmdEnd: braceClose + 1,
      titleStart: braceOpen + 1,
      titleEnd: braceClose,
      title: stripLatexComments(source.slice(braceOpen + 1, braceClose)).trim(),
    });
  }

  // Parse header lines before first \section
  const headerEnd = sectionStarts.length > 0 ? sectionStarts[0].cmdStart : rawBodyEnd;
  const headerBlocks: SourceSpan[] = [];
  const headerRaw = source.slice(rawBodyStart, headerEnd);
  // Capture key centered header blocks: name, subtitle, contact
  const hugeIdx = headerRaw.indexOf("{\\huge");
  if (hugeIdx !== -1) {
    const close = findMatchingBrace(source, rawBodyStart + hugeIdx);
    if (close !== -1) {
      headerBlocks.push({ start: rawBodyStart + hugeIdx, end: close + 1, raw: source.slice(rawBodyStart + hugeIdx, close + 1) });
    }
  }
  const fontSizeIdx = headerRaw.indexOf("{\\fontsize");
  if (fontSizeIdx !== -1) {
    const close = findMatchingBrace(source, rawBodyStart + fontSizeIdx);
    if (close !== -1) {
      headerBlocks.push({ start: rawBodyStart + fontSizeIdx, end: close + 1, raw: source.slice(rawBodyStart + fontSizeIdx, close + 1) });
    }
  }
  const smallIdx = headerRaw.indexOf("{\\small");
  if (smallIdx !== -1) {
    const close = findMatchingBrace(source, rawBodyStart + smallIdx);
    if (close !== -1) {
      headerBlocks.push({ start: rawBodyStart + smallIdx, end: close + 1, raw: source.slice(rawBodyStart + smallIdx, close + 1) });
    }
  }
  // Fallback if custom header doesn't match the 3 standard braces
  if (headerBlocks.length === 0) {
    const cleaned = stripLatexComments(headerRaw).trim();
    if (cleaned) {
      headerBlocks.push({ start: rawBodyStart, end: headerEnd, raw: headerRaw.trim() });
    }
  }

  // Parse each section body
  const sections: ParsedSection[] = sectionStarts.map((sec, sIdx) => {
    const bodyStart = sec.cmdEnd;
    const bodyEnd = sIdx + 1 < sectionStarts.length ? sectionStarts[sIdx + 1].cmdStart : rawBodyEnd;
    const blocks: ParsedBlock[] = [];
    let pos = bodyStart;
    let bCounter = 0;

    while (pos < bodyEnd) {
      // Skip whitespace and full comment lines
      while (pos < bodyEnd && /\s/.test(source[pos])) pos++;
      if (pos >= bodyEnd) break;
      if (source[pos] === "%") {
        const nl = source.indexOf("\n", pos);
        pos = nl === -1 ? bodyEnd : nl + 1;
        continue;
      }

      if (source.startsWith("\\subsection", pos)) {
        const openBrace = source.indexOf("{", pos + 11);
        if (openBrace !== -1 && openBrace < bodyEnd) {
          const closeBrace = findMatchingBrace(source, openBrace);
          if (closeBrace !== -1 && closeBrace <= bodyEnd) {
            blocks.push({
              id: `sec_${sIdx}_sub_${bCounter++}`,
              kind: "subsection",
              start: openBrace + 1,
              end: closeBrace,
              raw: source.slice(openBrace + 1, closeBrace),
            });
            pos = closeBrace + 1;
            continue;
          }
        }
      }

      if (source.startsWith("\\begin{skillslist}", pos)) {
        const envContentStart = pos + "\\begin{skillslist}".length;
        const envClose = source.indexOf("\\end{skillslist}", envContentStart);
        if (envClose !== -1 && envClose <= bodyEnd) {
          blocks.push({
            id: `sec_${sIdx}_skills_${bCounter++}`,
            kind: "skillslist",
            start: envContentStart,
            end: envClose,
            items: parseListItems(source, envContentStart, envClose, `sec_${sIdx}_sk_${bCounter}`),
          });
          pos = envClose + "\\end{skillslist}".length;
          continue;
        }
      }

      if (source.startsWith("\\begin{itemize}", pos)) {
        const envContentStart = pos + "\\begin{itemize}".length;
        const envClose = source.indexOf("\\end{itemize}", envContentStart);
        if (envClose !== -1 && envClose <= bodyEnd) {
          blocks.push({
            id: `sec_${sIdx}_list_${bCounter++}`,
            kind: "itemize",
            start: envContentStart,
            end: envClose,
            items: parseListItems(source, envContentStart, envClose, `sec_${sIdx}_it_${bCounter}`),
          });
          pos = envClose + "\\end{itemize}".length;
          continue;
        }
      }

      // Otherwise read until newline (skipping trailing \vspace{...} & \par)
      const nl = source.indexOf("\n", pos);
      const lineEnd = nl === -1 ? bodyEnd : Math.min(nl, bodyEnd);
      const rawLine = source.slice(pos, lineEnd).trim();
      if (rawLine && !rawLine.startsWith("\\vspace") && rawLine !== "\\par") {
        // Trim trailing \par\vspace{...} from editable span
        let spanEnd = lineEnd;
        const parIdx = source.slice(pos, lineEnd).search(/\\par\b/);
        if (parIdx !== -1) {
          spanEnd = pos + parIdx;
        }
        while (spanEnd > pos && /\s/.test(source[spanEnd - 1])) spanEnd--;
        let spanStart = pos;
        if (source.startsWith("\\noindent", spanStart)) {
          spanStart += 9;
          while (spanStart < spanEnd && /[ \t]/.test(source[spanStart])) spanStart++;
        }
        if (spanEnd > spanStart) {
          blocks.push({
            id: `sec_${sIdx}_p_${bCounter++}`,
            kind: "paragraph",
            start: spanStart,
            end: spanEnd,
            raw: source.slice(spanStart, spanEnd),
          });
        }
      }
      pos = lineEnd + 1;
    }

    return {
      id: `section_${sIdx}`,
      title: sec.title,
      titleSpan: { start: sec.titleStart, end: sec.titleEnd, raw: sec.title },
      blocks,
    };
  });

  return { marginX, marginY, headerBlocks, sections, rawBodyStart, rawBodyEnd };
}

/* ---------------- Safe Inline LaTeX -> React JSX Renderer ---------------- */

function decodeLatexText(text: string): string {
  return text
    .replace(/\\&/g, "&")
    .replace(/\\%/g, "%")
    .replace(/\\\$/g, "$")
    .replace(/\\_/g, "_")
    .replace(/\\#/g, "#")
    .replace(/~/g, "\u00A0")
    .replace(/---/g, "—")
    .replace(/--/g, "–")
    .replace(/``/g, "“")
    .replace(/''/g, "”");
}

function readBraceArg(src: string, start: number): { value: string; next: number } | null {
  let i = start;
  while (i < src.length && /\s/.test(src[i])) i++;
  if (src[i] !== "{") return null;
  const close = findMatchingBrace(src, i);
  if (close === -1) return null;
  return { value: src.slice(i + 1, close), next: close + 1 };
}

function renderLatexInline(input: string, keyPrefix = "r"): React.ReactNode[] {
  const src = stripLatexComments(input);
  const nodes: React.ReactNode[] = [];
  let buf = "";
  let i = 0;
  let k = 0;

  const flush = () => {
    if (buf) {
      nodes.push(<React.Fragment key={`${keyPrefix}_t_${k++}`}>{decodeLatexText(buf)}</React.Fragment>);
      buf = "";
    }
  };

  while (i < src.length) {
    const ch = src[i];

    if (ch === "\\") {
      const nextCh = src[i + 1];
      if (!nextCh) {
        i++;
        continue;
      }
      // Escaped single symbol
      if (/^[&%$_#{}]$/.test(nextCh)) {
        buf += ch + nextCh;
        i += 2;
        continue;
      }
      if (nextCh === "\\") {
        flush();
        nodes.push(<br key={`${keyPrefix}_br_${k++}`} />);
        i += 2;
        continue;
      }
      // Control word
      let end = i + 1;
      while (end < src.length && /[a-zA-Z]/.test(src[end])) end++;
      const cmd = src.slice(i + 1, end);

      if (cmd === "textbf") {
        const arg = readBraceArg(src, end);
        if (arg) {
          flush();
          nodes.push(<strong key={`${keyPrefix}_b_${k++}`} className="font-bold">{renderLatexInline(arg.value, `${keyPrefix}_b${k}`)}</strong>);
          i = arg.next;
          continue;
        }
      }
      if (cmd === "textit" || cmd === "emph") {
        const arg = readBraceArg(src, end);
        if (arg) {
          flush();
          nodes.push(<em key={`${keyPrefix}_i_${k++}`} className="italic">{renderLatexInline(arg.value, `${keyPrefix}_i${k}`)}</em>);
          i = arg.next;
          continue;
        }
      }
      if (cmd === "underLine" || cmd === "underline") {
        const arg = readBraceArg(src, end);
        if (arg) {
          flush();
          nodes.push(
            <span key={`${keyPrefix}_u_${k++}`} className="underline decoration-[0.65px] underline-offset-[1.5px]">
              {renderLatexInline(arg.value, `${keyPrefix}_u${k}`)}
            </span>
          );
          i = arg.next;
          continue;
        }
      }
      if (cmd === "texttt") {
        const arg = readBraceArg(src, end);
        if (arg) {
          flush();
          nodes.push(<code key={`${keyPrefix}_c_${k++}`} className="font-mono text-[0.92em]">{decodeLatexText(arg.value)}</code>);
          i = arg.next;
          continue;
        }
      }
      if (cmd === "mbox") {
        const arg = readBraceArg(src, end);
        if (arg) {
          flush();
          nodes.push(<span key={`${keyPrefix}_m_${k++}`} className="whitespace-nowrap">{renderLatexInline(arg.value, `${keyPrefix}_m${k}`)}</span>);
          i = arg.next;
          continue;
        }
      }
      if (cmd === "href") {
        const urlArg = readBraceArg(src, end);
        if (urlArg) {
          const textArg = readBraceArg(src, urlArg.next);
          if (textArg) {
            flush();
            nodes.push(
              <a
                key={`${keyPrefix}_a_${k++}`}
                href={urlArg.value.trim()}
                target="_blank"
                rel="noreferrer"
                className="text-inherit hover:text-indigo-700 transition-colors"
              >
                {renderLatexInline(textArg.value, `${keyPrefix}_a${k}`)}
              </a>
            );
            i = textArg.next;
            continue;
          }
        }
      }
      if (cmd === "fontsize") {
        const a1 = readBraceArg(src, end);
        const a2 = a1 ? readBraceArg(src, a1.next) : null;
        i = a2 ? a2.next : end;
        continue;
      }
      if (cmd === "vspace" || cmd === "color") {
        const a1 = readBraceArg(src, end);
        i = a1 ? a1.next : end;
        continue;
      }
      if (cmd === "textbullet") {
        buf += "•";
        i = end;
        continue;
      }
      if (cmd === "par") {
        flush();
        i = end;
        continue;
      }
      // Layout/font switches inside a span are skipped cleanly
      if (
        [
          "bfseries",
          "normalfont",
          "small",
          "large",
          "huge",
          "centering",
          "raggedright",
          "selectfont",
          "noindent",
          "hfill",
        ].includes(cmd)
      ) {
        i = end;
        while (i < src.length && src[i] === " ") i++;
        continue;
      }

      i = end;
      continue;
    }

    if (ch === "{") {
      const close = findMatchingBrace(src, i);
      if (close !== -1) {
        flush();
        const inner = src.slice(i + 1, close);
        const isBold = /^\s*\\bfseries\b/.test(inner) || /^\s*\\huge\\bfseries\b/.test(inner);
        const isSmall = /^\s*\\small\b/.test(inner) || /^\s*\\normalfont\\small\b/.test(inner);
        if (isBold) {
          nodes.push(<strong key={`${keyPrefix}_gb_${k++}`} className="font-bold">{renderLatexInline(inner, `${keyPrefix}_gb${k}`)}</strong>);
        } else if (isSmall) {
          nodes.push(<span key={`${keyPrefix}_gs_${k++}`} className="font-normal text-[0.9em]">{renderLatexInline(inner, `${keyPrefix}_gs${k}`)}</span>);
        } else {
          nodes.push(...renderLatexInline(inner, `${keyPrefix}_g${k++}`));
        }
        i = close + 1;
        continue;
      }
    }

    buf += ch;
    i++;
  }

  flush();
  return nodes;
}

function splitAtHfill(raw: string): { left: string; right: string | null } {
  const cleaned = stripLatexComments(raw);
  const idx = cleaned.indexOf("\\hfill");
  if (idx === -1) return { left: cleaned.trim(), right: null };
  return {
    left: cleaned.slice(0, idx).trim(),
    right: cleaned.slice(idx + 6).trim(),
  };
}

function plainLatexText(raw: string): string {
  return decodeLatexText(
    stripLatexComments(raw)
      .replace(/\\(textbf|textit|emph|underLine|underline|texttt|mbox)\{/g, "{")
      .replace(/\\href\{[^}]*\}\{((?:[^{}]|\{[^{}]*\})*)\}/g, "$1")
      .replace(/\\(fontsize|vspace|color)\{[^}]*\}(\{[^}]*\})?/g, "")
      .replace(/\\(bfseries|normalfont|small|large|huge|centering|raggedright|selectfont|noindent|hfill|par)\b/g, " ")
      .replace(/[{}]/g, "")
      .replace(/\s+/g, " ")
      .trim()
  );
}

function applySpanEdit(source: string, span: SourceSpan, replacement: string): string {
  return source.slice(0, span.start) + replacement + source.slice(span.end);
}

/* ---------------- PDF-Like Document Renderer ---------------- */

export function ResumeDocumentPreview({
  source,
  title = "Resume Preview",
}: {
  source: string;
  title?: string;
}) {
  const [zoom, setZoom] = React.useState<number>(0.9);
  const sheetRef = React.useRef<HTMLDivElement | null>(null);
  const doc = React.useMemo(() => parseLatexResume(source), [source]);

  const handlePrint = () => {
    const el = sheetRef.current;
    if (!el) return;
    const win = window.open("", "_blank", "width=920,height=1100");
    if (!win) return;
    win.document.open();
    win.document.write(`<!doctype html>
<html>
<head>
  <meta charset="utf-8" />
  <title>${title.replace(/</g, "&lt;")}</title>
  <style>
    @page { size: letter; margin: 0; }
    * { box-sizing: border-box; }
    body { margin: 0; background: #fff; color: #000; font-family: "Times New Roman", Times, Georgia, serif; }
    .sheet { width: 8.5in; min-height: 11in; padding: ${doc.marginY} ${doc.marginX}; background: #fff; color: #000; }
    a { color: inherit; text-decoration: none; }
    ul { margin: 2px 0; padding-left: 16px; }
    ul.skills { list-style: none; padding-left: 0; }
    li { margin-bottom: 1.6pt; }
    h1, h2, h3, p { margin: 0; }
    .sec-title { font-size: 11.2pt; font-weight: 700; border-bottom: 0.9pt solid #000; padding-bottom: 1pt; margin-top: 6pt; margin-bottom: 3pt; letter-spacing: 0.01em; }
    .row-between { display: flex; justify-content: space-between; align-items: baseline; gap: 12px; }
    .underline { text-decoration: underline; text-underline-offset: 1.5px; text-decoration-thickness: 0.65px; }
    .whitespace-nowrap { white-space: nowrap; }
    .font-bold { font-weight: 700; }
    .italic { font-style: italic; }
  </style>
</head>
<body>${el.outerHTML}</body>
</html>`);
    win.document.close();
    win.focus();
    setTimeout(() => win.print(), 200);
  };

  const paperWidthPx = 816; // 8.5in @ 96dpi
  const scaledWidth = Math.round(paperWidthPx * zoom);

  return (
    <div className="rounded-xl border border-border/70 bg-muted/50 dark:bg-zinc-900/60 overflow-hidden flex flex-col">
      {/* PDF Viewer Toolbar */}
      <div className="px-3.5 py-2 border-b border-border/60 bg-background/90 backdrop-blur-sm flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-xs text-muted-foreground min-w-0">
          <FileText className="w-3.5 h-3.5 text-indigo-500 shrink-0" />
          <span className="font-semibold text-foreground truncate">{title}</span>
          <span className="hidden sm:inline text-[11px]">· Letter (8.5 × 11 in)</span>
        </div>

        <div className="flex items-center gap-1.5">
          <Button
            type="button"
            size="icon-xs"
            variant="outline"
            disabled={zoom <= 0.55}
            onClick={() => setZoom((z) => Math.max(0.55, Number((z - 0.1).toFixed(2))))}
            title="Zoom out"
          >
            <ZoomOut className="w-3.5 h-3.5" />
          </Button>
          <span className="text-[11px] font-mono w-10 text-center text-muted-foreground">
            {Math.round(zoom * 100)}%
          </span>
          <Button
            type="button"
            size="icon-xs"
            variant="outline"
            disabled={zoom >= 1.25}
            onClick={() => setZoom((z) => Math.min(1.25, Number((z + 0.1).toFixed(2))))}
            title="Zoom in"
          >
            <ZoomIn className="w-3.5 h-3.5" />
          </Button>
          <Button
            type="button"
            size="xs"
            variant="outline"
            onClick={handlePrint}
            className="ml-1"
          >
            <Printer className="w-3.5 h-3.5 mr-1" />
            Print / PDF
          </Button>
        </div>
      </div>

      {/* Centered Paper Canvas */}
      <div className="overflow-auto p-4 sm:p-6 flex justify-center min-h-[600px] custom-scrollbar">
        <div
          style={{ width: `${scaledWidth}px` }}
          className="relative shrink-0"
        >
          <div
            ref={sheetRef}
            className="sheet bg-white text-black shadow-2xl ring-1 ring-black/15 origin-top-left"
            style={{
              width: `${paperWidthPx}px`,
              minHeight: "1056px",
              padding: `${doc.marginY} ${doc.marginX}`,
              transform: `scale(${zoom})`,
              transformOrigin: "top left",
              fontFamily: '"TeX Gyre Termes", "Times New Roman", Times, Georgia, serif',
              fontSize: "9.8pt",
              lineHeight: 1.22,
            }}
          >
            {/* Header Block */}
            {doc.headerBlocks.length > 0 && (
              <div className="text-center mb-2">
                {doc.headerBlocks.map((hb, idx) => {
                  const isName = idx === 0 && /\\huge/.test(hb.raw);
                  const isSubtitle = /\\fontsize/.test(hb.raw);
                  return (
                    <div
                      key={idx}
                      className={cn(
                        isName && "text-[21pt] font-bold leading-tight tracking-tight mb-[3.5pt]",
                        isSubtitle && "text-[10.8pt] leading-snug mb-[3.5pt]",
                        !isName && !isSubtitle && "text-[8.8pt] leading-snug"
                      )}
                    >
                      {renderLatexInline(hb.raw, `hdr_${idx}`)}
                    </div>
                  );
                })}
              </div>
            )}

            {/* Sections */}
            {doc.sections.map((sec) => (
              <section key={sec.id} className="mt-[5.5pt]">
                <h2
                  className="sec-title font-bold uppercase text-black border-b border-black pb-[1pt] mb-[2.8pt]"
                  style={{ fontSize: "10.8pt", letterSpacing: "0.02em" }}
                >
                  {renderLatexInline(sec.title, `st_${sec.id}`)}
                </h2>

                <div className="space-y-[2pt]">
                  {sec.blocks.map((block) => {
                    if (block.kind === "subsection" && block.raw !== undefined) {
                      const { left, right } = splitAtHfill(block.raw);
                      const isEducationLine = /\\normalfont\\small/.test(block.raw) && sec.title.toUpperCase().includes("EDUCATION");
                      return (
                        <div
                          key={block.id}
                          className={cn(
                            "row-between flex justify-between items-baseline gap-3 pt-[2.5pt]",
                            !isEducationLine && "font-bold text-[9.9pt]"
                          )}
                          style={isEducationLine ? { fontSize: "9pt" } : undefined}
                        >
                          <div className="min-w-0">{renderLatexInline(left, `${block.id}_l`)}</div>
                          {right !== null && (
                            <div className="shrink-0 text-right font-normal" style={{ fontSize: "9pt" }}>
                              {renderLatexInline(right, `${block.id}_r`)}
                            </div>
                          )}
                        </div>
                      );
                    }

                    if (block.kind === "paragraph" && block.raw !== undefined) {
                      const { left, right } = splitAtHfill(block.raw);
                      return (
                        <div
                          key={block.id}
                          className="row-between flex justify-between items-baseline gap-3"
                          style={{ fontSize: "9pt", lineHeight: 1.24 }}
                        >
                          <div className="min-w-0">{renderLatexInline(left, `${block.id}_l`)}</div>
                          {right !== null && (
                            <div className="shrink-0 text-right" style={{ fontSize: "8.9pt" }}>
                              {renderLatexInline(right, `${block.id}_r`)}
                            </div>
                          )}
                        </div>
                      );
                    }

                    if (block.kind === "skillslist" && block.items) {
                      return (
                        <ul key={block.id} className="skills list-none pl-0 space-y-[1.8pt]" style={{ fontSize: "9.2pt" }}>
                          {block.items.map((item) => (
                            <li key={item.id} className="leading-[1.24]">
                              {renderLatexInline(item.raw, item.id)}
                            </li>
                          ))}
                        </ul>
                      );
                    }

                    if (block.kind === "itemize" && block.items) {
                      return (
                        <ul key={block.id} className="list-disc pl-[15px] space-y-[1.8pt]" style={{ fontSize: "9.2pt" }}>
                          {block.items.map((item) => (
                            <li key={item.id} className="leading-[1.24] pl-[1px]">
                              {renderLatexInline(item.raw, item.id)}
                            </li>
                          ))}
                        </ul>
                      );
                    }

                    return null;
                  })}
                </div>
              </section>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}

/* ---------------- Span-Based Visual Editor for Resume Templates ---------------- */

export function ResumeVisualEditor({
  source,
  onChange,
  readOnly = false,
}: {
  source: string;
  onChange: (nextSource: string) => void;
  readOnly?: boolean;
}) {
  const doc = React.useMemo(() => parseLatexResume(source), [source]);

  return (
    <div className="space-y-3">
      <div className="text-xs text-muted-foreground">
        Edit any section below — changes update the underlying <code>.tex</code> file cleanly while keeping layout, margins, and formatting intact. Use <strong>Split</strong> or <strong>LaTeX</strong> mode for full control.
      </div>
      <AccordionGroup>
        {doc.headerBlocks.length > 0 && (
          <AccordionItem
            id="header"
            title="Header & Contact Information"
            description={plainLatexText(doc.headerBlocks[0].raw) || "Name, headline, and contact links"}
          >
            {doc.headerBlocks.map((hb, idx) => {
              const label =
                idx === 0 ? "Name Block" : idx === 1 ? "Headline / Subtitle" : idx === 2 ? "Contact Line & Links" : `Header Block ${idx + 1}`;
              return (
                <div key={idx} className="space-y-1">
                  <label className="text-xs font-semibold text-foreground/90">{label}</label>
                  <Textarea
                    value={hb.raw}
                    readOnly={readOnly}
                    onChange={(e) => onChange(applySpanEdit(source, hb, e.target.value))}
                    className="text-xs font-mono min-h-[60px] leading-relaxed"
                  />
                </div>
              );
            })}
          </AccordionItem>
        )}

        {doc.sections.map((sec) => {
          const itemCount = sec.blocks.reduce(
            (sum, b) => sum + (b.items ? b.items.length : 1),
            0
          );
          return (
            <AccordionItem
              key={sec.id}
              id={sec.id}
              title={plainLatexText(sec.title) || sec.title}
              description={`${itemCount} editable block${itemCount === 1 ? "" : "s"}`}
            >
              <div className="space-y-1">
                <label className="text-[11px] font-semibold text-muted-foreground uppercase tracking-wider">
                  Section Title
                </label>
                <Input
                  value={sec.titleSpan.raw}
                  readOnly={readOnly}
                  onChange={(e) => onChange(applySpanEdit(source, sec.titleSpan, e.target.value))}
                  className="h-8 text-xs font-semibold"
                />
              </div>

              <div className="space-y-3 pt-1">
                {sec.blocks.map((block) => {
                  if ((block.kind === "subsection" || block.kind === "paragraph") && block.start !== undefined && block.end !== undefined && block.raw !== undefined) {
                    const span: SourceSpan = { start: block.start, end: block.end, raw: block.raw };
                    const isSub = block.kind === "subsection";
                    return (
                      <div key={block.id} className="space-y-1">
                        <label className="text-[11px] font-medium text-muted-foreground">
                          {isSub ? "Entry Heading" : "Line / Summary"}
                        </label>
                        <Textarea
                          value={block.raw}
                          readOnly={readOnly}
                          onChange={(e) => onChange(applySpanEdit(source, span, e.target.value))}
                          className={cn(
                            "text-xs font-mono leading-relaxed",
                            isSub ? "min-h-[48px] font-semibold" : "min-h-[60px]"
                          )}
                        />
                      </div>
                    );
                  }

                  if ((block.kind === "itemize" || block.kind === "skillslist") && block.items) {
                    return (
                      <div key={block.id} className="space-y-2 pl-3 border-l-2 border-indigo-500/30">
                        <div className="text-[10px] font-bold uppercase tracking-wider text-muted-foreground">
                          {block.kind === "skillslist" ? "Skill Lines" : "Bullet Points"} ({block.items.length})
                        </div>
                        {block.items.map((item, idx) => (
                          <div key={item.id} className="flex items-start gap-2">
                            <span className="text-[10px] font-mono text-muted-foreground pt-2 w-4 shrink-0 text-right">
                              {idx + 1}.
                            </span>
                            <Textarea
                              value={item.raw}
                              readOnly={readOnly}
                              onChange={(e) => onChange(applySpanEdit(source, item, e.target.value))}
                              className="text-xs font-mono min-h-[58px] flex-1 leading-relaxed"
                            />
                          </div>
                        ))}
                      </div>
                    );
                  }

                  return null;
                })}
              </div>
            </AccordionItem>
          );
        })}
      </AccordionGroup>
    </div>
  );
}
