// Easy Money Pro — Arabic code-review report generator (docx-js, RTL).
// Cover: recipe R1 (mirrored for RTL) with IG-1 Ink Gold palette (finance).
// Sections: cover (no page#) -> front matter (TOC, Roman) -> body (Arabic, start 1).
"use strict";

const {
  Document, Packer, Paragraph, TextRun, Table, TableRow, TableCell,
  ImageRun, PageBreak, Header, Footer, PageNumber, NumberFormat,
  AlignmentType, HeadingLevel, WidthType, BorderStyle, ShadingType,
  TableLayoutType, SectionType, TableOfContents,
} = require("docx");
const fs = require("fs");
const { S } = require("/home/z/my-project/scripts/review_content.js");

// ───────────────────────── palette (IG-1 Ink Gold — finance)
const PAL = {
  bg: "1A1A1A", accent: "C9A84C",
  cover: { titleColor: "FFFFFF", subtitleColor: "B0B8C0", metaColor: "90989F", footerColor: "687078" },
  table: { headerBg: "C9A84C", headerText: "1A1A1A", innerLine: "DDD5C0", surface: "F5F2E8" },
  primary: "1A1A1A", secondary: "505050",
};
const FNT = { ascii: "Arial", hAnsi: "Arial", cs: "Arial", eastAsia: "Arial" };
const MONO = { ascii: "Courier New", hAnsi: "Courier New" };

const NB = { style: BorderStyle.NONE, size: 0, color: "FFFFFF" };
const noBorders = { top: NB, bottom: NB, left: NB, right: NB };
const allNoBorders = { top: NB, bottom: NB, left: NB, right: NB, insideHorizontal: NB, insideVertical: NB };

// ───────────────────────── cover layout helpers (design-system.md)
function estimateTextWidth(text, pt) {
  let w = 0;
  for (const ch of text) {
    const code = ch.codePointAt(0);
    const isCJK = (code >= 0x4e00 && code <= 0x9fff) || (code >= 0x3000 && code <= 0x303f);
    w += isCJK ? pt * 20 : pt * 11;
  }
  return w;
}
function splitTitleLinesWidth(title, maxWidth, pt) {
  const words = title.split(" ");
  const lines = [];
  let cur = "";
  for (const word of words) {
    const cand = cur ? cur + " " + word : word;
    if (estimateTextWidth(cand, pt) <= maxWidth || !cur) cur = cand;
    else { lines.push(cur); cur = word; }
  }
  if (cur) lines.push(cur);
  // orphan prevention: merge a very short last line into the previous one
  if (lines.length > 1 && lines[lines.length - 1].length <= 3) {
    const last = lines.pop();
    lines[lines.length - 1] += " " + last;
  }
  return lines;
}
function calcTitleLayout(title, maxWidthTwips, preferredPt = 40, minPt = 24) {
  let titlePt = preferredPt, lines;
  while (titlePt >= minPt) {
    lines = splitTitleLinesWidth(title, maxWidthTwips, titlePt);
    const fits = lines.every((l) => estimateTextWidth(l, titlePt) <= maxWidthTwips);
    if (lines.length <= 3 && fits) break;
    titlePt -= 2;
  }
  if (!lines || lines.length > 3) { titlePt = minPt; lines = splitTitleLinesWidth(title, maxWidthTwips, minPt); }
  return { titlePt, titleLines: lines };
}
function calcCoverSpacing(params) {
  const { titleLineCount = 1, titlePt = 36, hasSubtitle = false, hasEnglishLabel = false,
    metaLineCount = 0, fixedHeight = 800, pageHeight = 16838 } = params;
  const SAFETY = 1200;
  const usable = pageHeight - SAFETY;
  const titleH = titleLineCount * (titlePt * 23 + 200);
  const subH = hasSubtitle ? 12 * 23 + 600 : 0;
  const engH = hasEnglishLabel ? 9 * 23 + 600 : 0;
  const metaH = metaLineCount * (10 * 23 + 100);
  const implicit = 3 * 300;
  const content = titleH + subH + engH + metaH + fixedHeight + implicit;
  const remaining = Math.max(usable - content, 400);
  const FOOTER_MIN = 800;
  const rawTop = Math.floor(remaining * 0.45);
  const rawBottom = Math.floor(remaining * 0.45);
  const bottomSpacing = Math.max(rawBottom, FOOTER_MIN);
  const topSpacing = Math.max(rawTop - Math.max(0, FOOTER_MIN - rawBottom), 400);
  const midSpacing = Math.max(remaining - topSpacing - bottomSpacing, 0);
  return { topSpacing, midSpacing, bottomSpacing };
}

// ───────────────────────── cover R1 mirrored for RTL
function buildCoverR1RTL(cfg) {
  const P = cfg.palette;
  const padL = 1200, padR = 800;
  const availableWidth = 11906 - padL - padR - 300;
  const { titlePt, titleLines } = calcTitleLayout(cfg.title, availableWidth, 40, 24);
  const titleSize = titlePt * 2;
  const spacing = calcCoverSpacing({
    titleLineCount: titleLines.length, titlePt,
    hasSubtitle: !!cfg.subtitle, hasEnglishLabel: !!cfg.englishLabel,
    metaLineCount: (cfg.metaLines || []).length, fixedHeight: 400,
  });
  const accentRight = { style: BorderStyle.SINGLE, size: 8, color: P.accent, space: 12 };
  const children = [];

  children.push(new Paragraph({ spacing: { before: spacing.topSpacing } }));

  // English label with accent bottom border (right-aligned for RTL cover)
  if (cfg.englishLabel) {
    children.push(new Paragraph({
      alignment: AlignmentType.RIGHT,
      indent: { right: padL, left: padR }, spacing: { after: 500 },
      border: { bottom: { style: BorderStyle.SINGLE, size: 6, color: P.accent, space: 8 } },
      children: [new TextRun({ text: cfg.englishLabel.split("").join("  "), size: 18,
        color: P.accent, font: FNT, characterSpacing: 40 })],
    }));
  }

  // Title lines (dynamic size, explicit line spacing to prevent clipping)
  for (let i = 0; i < titleLines.length; i++) {
    children.push(new Paragraph({
      alignment: AlignmentType.RIGHT, bidirectional: true,
      indent: { right: padL, left: padR },
      spacing: { after: i < titleLines.length - 1 ? 100 : 300, line: Math.ceil(titlePt * 23), lineRule: "atLeast" },
      children: [new TextRun({ text: titleLines[i], size: titleSize, sizeComplexScript: titleSize,
        bold: true, boldComplexScript: true, rightToLeft: true,
        color: P.cover.titleColor, font: FNT })],
    }));
  }

  if (cfg.subtitle) {
    children.push(new Paragraph({
      alignment: AlignmentType.RIGHT, bidirectional: true,
      indent: { right: padL, left: padR }, spacing: { after: 800 },
      children: [new TextRun({ text: cfg.subtitle, size: 24, sizeComplexScript: 24,
        rightToLeft: true, color: P.cover.subtitleColor, font: FNT })],
    }));
  }

  for (const line of (cfg.metaLines || [])) {
    children.push(new Paragraph({
      alignment: AlignmentType.RIGHT, bidirectional: true,
      indent: { right: padL + 200, left: padR }, spacing: { after: 80 },
      border: { right: accentRight },
      children: [new TextRun({ text: line, size: 24, sizeComplexScript: 24,
        rightToLeft: true, color: P.cover.metaColor, font: FNT })],
    }));
  }

  children.push(new Paragraph({ spacing: { before: spacing.bottomSpacing } }));

  children.push(new Paragraph({
    alignment: AlignmentType.RIGHT, bidirectional: true,
    indent: { right: padL, left: padR },
    border: { top: { style: BorderStyle.SINGLE, size: 2, color: P.accent, space: 8 } },
    spacing: { before: 200 },
    children: [
      new TextRun({ text: cfg.footerRight || "", size: 16, sizeComplexScript: 16,
        rightToLeft: true, color: P.cover.footerColor, font: FNT }),
      new TextRun({ text: "                                   ", size: 16 }),
      new TextRun({ text: cfg.footerLeft || "", size: 16, color: P.cover.footerColor, font: FNT }),
    ],
  }));

  return [new Table({
    width: { size: 100, type: WidthType.PERCENTAGE },
    layout: TableLayoutType.FIXED,
    borders: allNoBorders,
    rows: [new TableRow({
      height: { value: 16838, rule: "exact" },
      children: [new TableCell({
        shading: { type: ShadingType.CLEAR, fill: P.bg }, borders: noBorders,
        verticalAlign: "top",
        children,
      })],
    })],
  })];
}

// ───────────────────────── body builders
function arRun(text, o = {}) {
  return new TextRun({
    text,
    rightToLeft: true,
    size: o.size || 24, sizeComplexScript: o.size || 24,
    bold: !!o.bold, boldComplexScript: !!o.bold,
    italics: !!o.italics,
    color: o.color || "000000",
    font: FNT,
  });
}
function pAr(text, o = {}) {
  return new Paragraph({
    bidirectional: true,
    alignment: o.align || AlignmentType.JUSTIFIED,
    spacing: { line: 312, after: o.after != null ? o.after : 140, before: o.before || 0 },
    children: [arRun(text, o)],
  });
}
function heading(text, level) {
  const size = level === HeadingLevel.HEADING_1 ? 32 : 28;
  return new Paragraph({
    heading: level,
    bidirectional: true,
    alignment: AlignmentType.RIGHT,
    spacing: { before: level === HeadingLevel.HEADING_1 ? 400 : 260, after: level === HeadingLevel.HEADING_1 ? 180 : 120, line: 312 },
    children: [arRun(text, { bold: true, size, color: PAL.primary })],
  });
}
function bulletAr(text) {
  return new Paragraph({
    bidirectional: true,
    alignment: AlignmentType.JUSTIFIED,
    indent: { right: 260 },
    spacing: { line: 312, after: 100 },
    children: [
      arRun("•  ", { color: PAL.accent, bold: true }),
      arRun(text),
    ],
  });
}
function codeLine(text) {
  return new Paragraph({
    alignment: AlignmentType.LEFT,
    indent: { left: 360 },
    spacing: { line: 276, after: 40 },
    shading: { type: ShadingType.CLEAR, fill: PAL.table.surface },
    children: [new TextRun({ text, size: 18, color: "3A3A3A", font: MONO })],
  });
}
function cellPara(text, { bold = false, center = false, color = "000000" } = {}) {
  return new Paragraph({
    bidirectional: true,
    alignment: center ? AlignmentType.CENTER : AlignmentType.RIGHT,
    spacing: { line: 276 },
    children: [arRun(text, { bold, size: 21, color })],
  });
}
function buildTable(t) {
  const out = [];
  out.push(new Paragraph({
    bidirectional: true, alignment: AlignmentType.RIGHT, keepNext: true,
    spacing: { before: 220, after: 100, line: 312 },
    children: [arRun(t.caption, { bold: true, size: 21, color: PAL.primary })],
  }));
  const margins = { top: 60, bottom: 60, left: 120, right: 120 };
  const headerRow = new TableRow({
    tableHeader: true, cantSplit: true,
    children: t.headers.map((h, i) => new TableCell({
      width: { size: t.widths[i], type: WidthType.PERCENTAGE },
      shading: { type: ShadingType.CLEAR, fill: PAL.table.headerBg },
      margins,
      children: [cellPara(h, { bold: true, color: PAL.table.headerText, center: true })],
    })),
  });
  const dataRows = t.rows.map((row, r) => new TableRow({
    cantSplit: true,
    children: row.map((c, i) => new TableCell({
      width: { size: t.widths[i], type: WidthType.PERCENTAGE },
      shading: { type: ShadingType.CLEAR, fill: r % 2 === 0 ? "FFFFFF" : PAL.table.surface },
      margins,
      children: [cellPara(c, { center: i === 0 })],
    })),
  }));
  out.push(new Table({
    width: { size: 100, type: WidthType.PERCENTAGE },
    visuallyRightToLeft: true,
    borders: {
      top: { style: BorderStyle.SINGLE, size: 4, color: PAL.accent },
      bottom: { style: BorderStyle.SINGLE, size: 4, color: PAL.accent },
      left: NB, right: NB,
      insideHorizontal: { style: BorderStyle.SINGLE, size: 1, color: PAL.table.innerLine },
      insideVertical: NB,
    },
    rows: [headerRow, ...dataRows],
  }));
  out.push(new Paragraph({ spacing: { after: 140 }, children: [] }));
  return out;
}
function pngDims(path) {
  const buf = fs.readFileSync(path);
  return { w: buf.readUInt32BE(16), h: buf.readUInt32BE(20), buf };
}
function buildImage(img) {
  const out = [];
  const { w, h, buf } = pngDims(img.path);
  const displayWidth = 480;
  const displayHeight = Math.round(displayWidth * (h / w));
  out.push(new Paragraph({
    alignment: AlignmentType.CENTER, keepNext: true,
    spacing: { before: 160, after: 80 },
    children: [new ImageRun({ data: buf, transformation: { width: displayWidth, height: displayHeight }, type: "png" })],
  }));
  out.push(new Paragraph({
    bidirectional: true, alignment: AlignmentType.CENTER,
    spacing: { after: 200, line: 312 },
    children: [arRun(img.caption, { size: 21, color: PAL.secondary })],
  }));
  return out;
}

// ───────────────────────── body assembly
const bodyChildren = [];
for (const b of S) {
  if (b.h1) bodyChildren.push(heading(b.h1, HeadingLevel.HEADING_1));
  else if (b.h2) bodyChildren.push(heading(b.h2, HeadingLevel.HEADING_2));
  else if (b.p) bodyChildren.push(pAr(b.p));
  else if (b.bullets) { for (const it of b.bullets) bodyChildren.push(bulletAr(it)); bodyChildren.push(new Paragraph({ spacing: { after: 60 }, children: [] })); }
  else if (b.code) bodyChildren.push(codeLine(b.code));
  else if (b.table) bodyChildren.push(...buildTable(b.table));
  else if (b.image) bodyChildren.push(...buildImage(b.image));
}

// ───────────────────────── footers / header
function pageFooter(marker) {
  return new Footer({
    children: [new Paragraph({
      alignment: AlignmentType.CENTER,
      children: [
        new TextRun({ children: [PageNumber.CURRENT], size: 18, color: "808080", font: FNT }),
        new TextRun({ text: marker, size: 2, color: "FFFFFF", font: FNT }),
      ],
    })],
  });
}
const bodyHeader = new Header({
  children: [new Paragraph({
    bidirectional: true, alignment: AlignmentType.CENTER,
    border: { bottom: { style: BorderStyle.SINGLE, size: 2, color: PAL.table.innerLine, space: 4 } },
    children: [arRun("تقرير مراجعة تطبيق Easy Money Pro", { size: 18, color: "808080" })],
  })],
});

// ───────────────────────── front matter (TOC)
const frontChildren = [
  new Paragraph({
    bidirectional: true, alignment: AlignmentType.CENTER,
    spacing: { before: 480, after: 360, line: Math.ceil(16 * 23), lineRule: "atLeast" },
    children: [arRun("المحتويات", { bold: true, size: 32, color: PAL.primary })],
  }),
  new TableOfContents("Table of Contents", { hyperlink: true, headingStyleRange: "1-2" }),
  new Paragraph({
    bidirectional: true, alignment: AlignmentType.RIGHT,
    spacing: { before: 200, line: 312 },
    children: [arRun("ملاحظة: هذا الجدول مولّد برموز الحقول؛ لضمان دقة أرقام الصفحات بعد أي تعديل، انقر بزر الفأرة الأيمن على الجدول واختر تحديث الحقل.", { italics: true, size: 18, color: "888888" })],
  }),
];

// ───────────────────────── document
const pgSize = { width: 11906, height: 16838 };
const pgMargin = { top: 1440, bottom: 1440, left: 1701, right: 1417 };

const doc = new Document({
  creator: "Code Review",
  title: "تقرير مراجعة تطبيق Easy Money Pro",
  styles: {
    default: {
      document: {
        run: { font: FNT, size: 24, color: "000000" },
        paragraph: { spacing: { line: 312 } },
      },
      heading1: {
        run: { font: FNT, size: 32, bold: true, color: PAL.primary },
        paragraph: { spacing: { before: 400, after: 180, line: 312 }, outlineLevel: 0 },
      },
      heading2: {
        run: { font: FNT, size: 28, bold: true, color: PAL.primary },
        paragraph: { spacing: { before: 260, after: 120, line: 312 }, outlineLevel: 1 },
      },
    },
  },
  sections: [
    { // Section 1: cover — margin 0, no footer/header
      properties: { page: { size: pgSize, margin: { top: 0, bottom: 0, left: 0, right: 0 } } },
      children: buildCoverR1RTL({
        title: "تقرير مراجعة تطبيق Easy Money Pro",
        subtitle: "مراجعة فنية شاملة للبنية والأمان والأداء وجودة الكود",
        englishLabel: "CODE REVIEW REPORT",
        metaLines: [
          "المشروع: Easy Money Pro — منصة إشارات تداول (XAUUSDT)",
          "حجم المراجعة: 159 ملفًا · نحو 12,700 سطر كود",
          "المنهجية: قراءة يدوية · تشغيل الاختبارات · إعادة إنتاج الأعطال",
          "التاريخ: 3 ديسمبر 2026",
        ],
        footerLeft: "Easy Money Pro v1.0.0 — Trading Signal Platform",
        footerRight: "ديسمبر 2026",
        palette: PAL,
      }),
    },
    { // Section 2: front matter — Roman numerals
      properties: {
        type: SectionType.NEXT_PAGE,
        page: { size: pgSize, margin: pgMargin, pageNumbers: { start: 1, formatType: NumberFormat.UPPER_ROMAN } },
      },
      footers: { default: pageFooter("RMK") },
      children: frontChildren,
    },
    { // Section 3: body — Arabic numerals restart at 1
      properties: {
        type: SectionType.NEXT_PAGE,
        page: { size: pgSize, margin: pgMargin, pageNumbers: { start: 1, formatType: NumberFormat.DECIMAL } },
      },
      headers: { default: bodyHeader },
      footers: { default: pageFooter("AMK") },
      children: bodyChildren,
    },
  ],
});

const OUT = "/home/z/my-project/download/تقرير-مراجعة-EasyMoneyPro.docx";
Packer.toBuffer(doc).then((buf) => {
  fs.writeFileSync(OUT, buf);
  console.log("WROTE", OUT, buf.length, "bytes");
});
