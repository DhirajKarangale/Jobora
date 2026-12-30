export interface ParsedInlineSegment {
  type: "text" | "link" | "bold";
  text: string;
  href?: string;
}

const INLINE_TOKEN_RE = /\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)|\*\*([^*\n]+?)\*\*/g;
const MARKDOWN_LINK_RE = /\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g;
const MARKDOWN_BOLD_RE = /\*\*([^*\n]+?)\*\*/g;

function escapeHtml(text: string): string {
  return text
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function isSafeHttpUrl(url: string): boolean {
  try {
    const parsed = new URL(url);
    return parsed.protocol === "https:" || parsed.protocol === "http:";
  } catch {
    return false;
  }
}

export function parseInlineSegments(line: string): ParsedInlineSegment[] {
  const segments: ParsedInlineSegment[] = [];
  let lastIndex = 0;
  INLINE_TOKEN_RE.lastIndex = 0;

  let match: RegExpExecArray | null;
  while ((match = INLINE_TOKEN_RE.exec(line)) !== null) {
    if (match.index > lastIndex) {
      segments.push({ type: "text", text: line.slice(lastIndex, match.index) });
    }

    if (match[1] !== undefined && match[2] !== undefined) {
      const label = match[1];
      const url = match[2];
      if (isSafeHttpUrl(url)) {
        segments.push({ type: "link", text: label, href: url });
      } else {
        segments.push({ type: "text", text: match[0] });
      }
    } else if (match[3] !== undefined) {
      const boldText = match[3].trim();
      if (boldText) {
        segments.push({ type: "bold", text: boldText });
      }
    }

    lastIndex = INLINE_TOKEN_RE.lastIndex;
  }

  if (lastIndex < line.length) {
    segments.push({ type: "text", text: line.slice(lastIndex) });
  }

  return segments.length > 0 ? segments : [{ type: "text", text: line }];
}

function renderLineToHtml(line: string, allowBold = true): string {
  const segments = parseInlineSegments(line);
  return segments
    .map((seg) => {
      if (seg.type === "link" && seg.href) {
        return `<a href="${escapeHtml(seg.href)}" target="_blank" rel="noopener noreferrer" style="color: #1a73e8; text-decoration: underline;">${escapeHtml(seg.text)}</a>`;
      }
      if (seg.type === "bold" && allowBold) {
        return `<strong>${escapeHtml(seg.text)}</strong>`;
      }
      return escapeHtml(seg.text);
    })
    .join("");
}

function renderLineToPlain(line: string): string {
  return line
    .replace(MARKDOWN_LINK_RE, "$1 ($2)")
    .replace(MARKDOWN_BOLD_RE, "$1");
}

export interface ParsedEmailBody {
  paragraphs: string[];
  signatureLines: string[];
}

export function splitEmailBodyAndSignature(body: string, signoffPrefix?: string): ParsedEmailBody {
  const normalized = (body || "").replace(/\r\n/g, "\n").replace(/\r/g, "\n").trim();
  if (!normalized) {
    return { paragraphs: [], signatureLines: [] };
  }

  const blocks = normalized
    .split(/\n{2,}/)
    .map((b) => b.trim())
    .filter(Boolean);

  if (blocks.length >= 2) {
    const last = blocks[blocks.length - 1];
    const extraPrefix = signoffPrefix ? `${signoffPrefix.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}|` : "";
    if (new RegExp(`^(?:${extraPrefix}best regards|warm regards|kind regards|regards|sincerely|thanks)[,!]?\\s*\\n`, "i").test(last)) {
      return {
        paragraphs: blocks.slice(0, -1),
        signatureLines: last
          .split("\n")
          .map((l) => l.trim())
          .filter(Boolean),
      };
    }
  }

  return { paragraphs: blocks, signatureLines: [] };
}

/**
 * Build clean, email-client-safe HTML (compatible with Gmail, Outlook, Apple Mail).
 * Renders selective bold keywords, real clickable hyperlinks, and crisp paragraph spacing.
 * Candidate name in signature is intentionally NOT bolded.
 */
export function buildEmailHtml(body: string): string {
  const { paragraphs, signatureLines } = splitEmailBodyAndSignature(body);
  const parts: string[] = [];

  paragraphs.forEach((para, idx) => {
    const isLastBeforeSig = idx === paragraphs.length - 1 && signatureLines.length > 0;
    const marginBottom = isLastBeforeSig ? "18px" : "12px";
    const linesHtml = para
      .split("\n")
      .map((line) => renderLineToHtml(line, true))
      .join("<br>");
    parts.push(`<p style="margin: 0 0 ${marginBottom} 0;">${linesHtml}</p>`);
  });

  if (signatureLines.length > 0) {
    const sigHtml = signatureLines
      .map((line) => {
        if (/\[[^\]]+\]\(https?:\/\//.test(line) || line.includes("http")) {
          const linked = renderLineToHtml(line, false).replace(/\s*\|\s*/g, " &nbsp;|&nbsp; ");
          return `<div style="margin: 4px 0 0 0;">${linked}</div>`;
        }
        if (/^\+?\d[\d\s\-()]{6,}$/.test(line)) {
          return `<div style="margin: 0 0 2px 0; color: #444444;">${escapeHtml(line)}</div>`;
        }
        return `<div style="margin: 0 0 2px 0;">${renderLineToHtml(line, false)}</div>`;
      })
      .join("");
    parts.push(`<div style="margin: 0;">${sigHtml}</div>`);
  }

  return `<div style="font-family: Arial, Helvetica, sans-serif; font-size: 14px; line-height: 1.6; color: #222222;">${parts.join("")}</div>`;
}

/**
 * Plain-text fallback with clean readable URLs and no raw markdown syntax.
 */
export function buildEmailPlainText(body: string): string {
  const { paragraphs, signatureLines } = splitEmailBodyAndSignature(body);
  const cleanParas = paragraphs.map((p) =>
    p
      .split("\n")
      .map((l) => renderLineToPlain(l))
      .join("\n")
  );
  if (signatureLines.length > 0) {
    const cleanSig = signatureLines
      .map((l) => renderLineToPlain(l))
      .join("\n");
    return [...cleanParas, cleanSig].join("\n\n");
  }
  return cleanParas.join("\n\n");
}

/**
 * Copy formatted email HTML (with selective bolding & clickable hyperlinks) + clean plain-text fallback.
 */
export async function copyFormattedEmailToClipboard(body: string): Promise<void> {
  const html = buildEmailHtml(body);
  const plain = buildEmailPlainText(body);

  if (
    typeof ClipboardItem !== "undefined" &&
    navigator.clipboard &&
    typeof navigator.clipboard.write === "function"
  ) {
    try {
      const item = new ClipboardItem({
        "text/html": new Blob([html], { type: "text/html" }),
        "text/plain": new Blob([plain], { type: "text/plain" }),
      });
      await navigator.clipboard.write([item]);
      return;
    } catch {
      // Fall through to execCommand fallback
    }
  }

  const container = document.createElement("div");
  container.innerHTML = html;
  container.contentEditable = "true";
  container.style.position = "fixed";
  container.style.left = "-9999px";
  container.style.top = "0";
  container.style.opacity = "0";
  document.body.appendChild(container);

  const selection = window.getSelection();
  const range = document.createRange();
  range.selectNodeContents(container);
  selection?.removeAllRanges();
  selection?.addRange(range);

  let copied: boolean;
  try {
    copied = document.execCommand("copy");
  } catch {
    copied = false;
  } finally {
    selection?.removeAllRanges();
    document.body.removeChild(container);
  }

  if (!copied) {
    await navigator.clipboard.writeText(plain);
  }
}
