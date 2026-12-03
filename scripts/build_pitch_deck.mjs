import fs from "node:fs/promises";
import { Presentation, PresentationFile } from "file:///C:/Program%20Files/WindowsApps/OpenAI.CodexPrimaryRuntime.v26-1130-1169-0_26.1130.1169.0_x64__3k8sg7r9htsxt/dependencies/node/node_modules/@oai/artifact-tool/dist/artifact_tool.mjs";

const OUT_DIR = "output/pitch_deck";
const PPTX_PATH = `${OUT_DIR}/ledgerflow_pitch_deck.pptx`;

const C = {
  ink: "#17212B",
  navy: "#183B56",
  teal: "#0F766E",
  coral: "#F4512C",
  amber: "#F2B84B",
  cream: "#F8F7F3",
  paper: "#FFFFFF",
  mist: "#E9EEF0",
  slate: "#5E6B75",
  paleTeal: "#D9F0EC",
  paleCoral: "#FDE4DE",
  paleAmber: "#FFF0C9",
  green: "#1F8A70",
  red: "#C73E3A",
};

const W = 1280;
const H = 720;
const M = 64;

function addText(slide, name, text, left, top, width, height, style = {}) {
  const shape = slide.shapes.add({
    name,
    geometry: "textbox",
    position: { left, top, width, height },
    fill: "none",
    line: { style: "solid", fill: "none", width: 0 },
  });
  shape.text = text;
  shape.text.style = {
    fontSize: style.fontSize ?? "17pt",
    color: style.color ?? C.ink,
    bold: style.bold ?? false,
    italic: style.italic ?? false,
  };
  if (style.alignment) shape.text.alignment = style.alignment;
  return shape;
}

function addRect(slide, name, left, top, width, height, fill, radius = false, line = "none") {
  return slide.shapes.add({
    name,
    geometry: radius ? "roundRect" : "rect",
    position: { left, top, width, height },
    fill: { type: "solid", color: fill },
    line: { style: "solid", fill: line === "none" ? "none" : line, width: line === "none" ? 0 : 1 },
  });
}

function addLine(slide, name, x1, y1, x2, y2, color = C.mist, width = 1) {
  return slide.shapes.add({
    name,
    geometry: "line",
    position: { left: x1, top: y1, width: x2 - x1, height: y2 - y1 },
    fill: "none",
    line: { style: "solid", fill: color, width },
  });
}

function addFooter(slide, page, source = "") {
  addLine(slide, `footer-rule-${page}`, M, 674, W - M, 674, C.mist, 1);
  addText(slide, `page-${page}`, String(page).padStart(2, "0"), W - 100, 683, 36, 18, {
    fontSize: "9pt",
    color: C.slate,
    alignment: "right",
  });
  if (source) {
    addText(slide, `source-${page}`, `Source: ${source}`, M, 683, W - 160, 18, {
      fontSize: "8.5pt",
      color: C.slate,
    });
  }
}

function addTitle(slide, page, title, subtitle = "") {
  addText(slide, `title-${page}`, title, M, 46, 1030, 54, {
    fontSize: "28pt",
    color: C.navy,
    bold: true,
  });
  if (subtitle) {
    addText(slide, `subtitle-${page}`, subtitle, M, 103, 1030, 38, {
      fontSize: "15pt",
      color: C.slate,
    });
  }
}

function addPill(slide, name, text, left, top, width, fill, color = C.navy) {
  addRect(slide, name, left, top, width, 28, fill, true);
  addText(slide, `${name}-text`, text, left + 10, top + 5, width - 20, 20, {
    fontSize: "10pt",
    color,
    bold: true,
    alignment: "center",
  });
}

function addStat(slide, name, value, label, left, top, width, fill = C.paper) {
  addRect(slide, name, left, top, width, 110, fill, true);
  addText(slide, `${name}-value`, value, left + 18, top + 16, width - 36, 42, {
    fontSize: "27pt",
    color: C.coral,
    bold: true,
  });
  addText(slide, `${name}-label`, label, left + 18, top + 64, width - 36, 32, {
    fontSize: "11pt",
    color: C.ink,
  });
}

function addCheckRow(slide, name, label, value, left, top, width, valueColor = C.green) {
  addText(slide, `${name}-label`, label, left, top, width * 0.68, 26, {
    fontSize: "12pt",
    color: C.ink,
  });
  addText(slide, `${name}-value`, value, left + width * 0.68, top, width * 0.32, 26, {
    fontSize: "12pt",
    color: valueColor,
    bold: true,
    alignment: "right",
  });
}

async function writeBlob(path, blob) {
  await fs.writeFile(path, new Uint8Array(await blob.arrayBuffer()));
}

function buildDeck() {
  const presentation = Presentation.create({ slideSize: { width: W, height: H } });

  // Slide 1: cover
  {
    const slide = presentation.slides.add();
    slide.background.fill = C.navy;
    addText(slide, "cover-kicker", "INFER-A-THON  |  TRACK 1  |  DEC 2026", M, 62, 580, 26, {
      fontSize: "12pt",
      color: C.paleTeal,
      bold: true,
    });
    addText(slide, "cover-title", "LedgerFlow", M, 150, 580, 90, {
      fontSize: "48pt",
      color: C.paper,
      bold: true,
    });
    addText(slide, "cover-subtitle", "A WhatsApp-style invoice agent that knows when to pause", M, 254, 560, 100, {
      fontSize: "25pt",
      color: C.paper,
      bold: false,
    });
    addText(slide, "cover-body", "For small traders who need faster books without giving an AI the final say", M, 385, 480, 56, {
      fontSize: "16pt",
      color: "#D7E2E8",
    });
    addText(slide, "cover-date", "3 Dec 2026", M, 620, 180, 24, {
      fontSize: "11pt",
      color: "#B7C9D6",
      italic: true,
    });

    // Editable visual: message bubbles, invoice, approval mark
    addRect(slide, "cover-panel", 720, 82, 430, 520, "#234B67", true);
    addPill(slide, "cover-whatsapp", "WHATSAPP-STYLE INPUT", 760, 118, 218, C.paleTeal, C.teal);
    addRect(slide, "cover-bubble-1", 760, 178, 300, 74, C.paper, true);
    addText(slide, "cover-bubble-1-text", "Invoice photo received", 786, 196, 250, 24, { fontSize: "15pt", color: C.ink, bold: true });
    addText(slide, "cover-bubble-1-sub", "Sharma Traders  |  10:42 AM", 786, 224, 250, 20, { fontSize: "10pt", color: C.slate });
    addRect(slide, "cover-bubble-2", 835, 282, 275, 62, C.paleCoral, true);
    addText(slide, "cover-bubble-2-text", "₹1,180 invoice found", 858, 301, 230, 24, { fontSize: "14pt", color: C.coral, bold: true });
    addRect(slide, "cover-invoice", 790, 390, 280, 150, C.paper, false);
    addText(slide, "cover-invoice-title", "DEMO-001", 812, 410, 130, 24, { fontSize: "16pt", color: C.navy, bold: true });
    addText(slide, "cover-invoice-total", "₹1,180.00", 812, 452, 210, 34, { fontSize: "22pt", color: C.coral, bold: true });
    addText(slide, "cover-invoice-check", "✓ totals  ✓ HSN  ✓ GST", 812, 500, 220, 20, { fontSize: "10pt", color: C.teal, bold: true });
    addText(slide, "cover-footer", "AI reads. Rules check. A person approves.", 720, 630, 430, 24, { fontSize: "13pt", color: C.paleTeal, bold: true, alignment: "center" });
  }

  // Slide 2: market/problem
  {
    const slide = presentation.slides.add();
    slide.background.fill = C.cream;
    addTitle(slide, 2, "India’s small-business workflow still starts in chat", "The opportunity is large, but the work behind each invoice is still fragmented");
    addText(slide, "problem-copy", "A trader may receive an invoice as a photo, a PDF, or a voice note, then reconcile the payment separately. The result is slow data entry, uncertain tax treatment, and books that wait for someone to check them.", M, 170, 450, 160, { fontSize: "18pt", color: C.ink });
    addPill(slide, "problem-pill", "WHY NOW", M, 370, 112, C.paleCoral, C.coral);
    addText(slide, "problem-now", "Digital payments create more records to reconcile, while MSMEs remain a major part of India’s economy.", M, 412, 450, 90, { fontSize: "16pt", color: C.navy, bold: true });
    addStat(slide, "stat-msme", "5.77 Cr", "MSMEs registered on Udyam / UAP", 600, 170, 250, C.paper);
    addStat(slide, "stat-gdp", "30.1%", "MSME share of GDP in 2022-23", 880, 170, 250, C.paper);
    addStat(slide, "stat-jobs", "24.4 Cr", "Employment linked to MSMEs", 600, 305, 250, C.paper);
    addStat(slide, "stat-upi", "25.47B", "UPI transactions in Oct 2026", 880, 305, 250, C.paper);
    addText(slide, "problem-foot", "The product wedge: turn messy business messages into trusted, reviewable ledger actions.", 600, 474, 530, 60, { fontSize: "17pt", color: C.teal, bold: true });
    addFooter(slide, 2, "Ministry of MSME Annual Report 2024-25; NPCI UPI Product Statistics, October 2026");
  }

  // Slide 3: product workflow
  {
    const slide = presentation.slides.add();
    slide.background.fill = C.paper;
    addTitle(slide, 3, "LedgerFlow closes the gap between capture and trusted posting", "One pipeline handles the messy input and keeps the money decision explicit");
    const xs = [70, 320, 570, 820, 1070];
    const labels = [
      ["1", "Capture", "Photo, PDF, voice note, UPI CSV", C.paleTeal, C.teal],
      ["2", "Extract", "Fields, line items, language", C.paleAmber, "#9B6B00"],
      ["3", "Check", "Totals, HSN, GSTIN, 2B", C.paleCoral, C.coral],
      ["4", "Decide", "Approve, hold, clarify", C.paleTeal, C.teal],
      ["5", "Record", "Ledger, reply, audit", C.paleAmber, "#9B6B00"],
    ];
    labels.forEach(([num, title, body, fill, color], i) => {
      addRect(slide, `flow-card-${i}`, xs[i], 238, 170, 190, fill, true);
      addText(slide, `flow-num-${i}`, num, xs[i] + 18, 258, 34, 34, { fontSize: "20pt", color, bold: true });
      addText(slide, `flow-title-${i}`, title, xs[i] + 18, 312, 134, 28, { fontSize: "18pt", color: C.navy, bold: true });
      addText(slide, `flow-body-${i}`, body, xs[i] + 18, 354, 134, 56, { fontSize: "11pt", color: C.ink });
      if (i < labels.length - 1) addLine(slide, `flow-line-${i}`, xs[i] + 170, 332, xs[i + 1], 332, C.slate, 2);
    });
    addRect(slide, "flow-guardrail", 240, 510, 800, 64, C.navy, true);
    addText(slide, "flow-guardrail-text", "AI proposes the entry. Python rules and a human approval control the posting.", 270, 531, 740, 26, { fontSize: "16pt", color: C.paper, bold: true, alignment: "center" });
    addFooter(slide, 3);
  }

  // Slide 4: architecture
  {
    const slide = presentation.slides.add();
    slide.background.fill = C.cream;
    addTitle(slide, 4, "Specialist AI handles the messy parts; hard gates protect the ledger", "The design keeps reasoning flexible and the final money decision testable");
    addRect(slide, "arch-left", 70, 170, 510, 400, C.paper, true);
    addText(slide, "arch-left-title", "SIE specialist layer", 100, 198, 420, 28, { fontSize: "19pt", color: C.navy, bold: true });
    const sieRows = [
      ["Document extraction", "invoice fields and line items"],
      ["Search + rerank", "HSN candidates and party evidence"],
      ["Structured output", "stable JSON at each boundary"],
      ["Future capabilities", "speech, translation, guardrails"],
    ];
    sieRows.forEach((row, i) => {
      addRect(slide, `sie-row-${i}`, 100, 250 + i * 64, 420, 48, i % 2 === 0 ? C.paleTeal : C.cream, true);
      addText(slide, `sie-row-title-${i}`, row[0], 116, 263 + i * 64, 175, 22, { fontSize: "12pt", color: C.teal, bold: true });
      addText(slide, `sie-row-body-${i}`, row[1], 300, 263 + i * 64, 200, 22, { fontSize: "11pt", color: C.ink });
    });
    addRect(slide, "arch-right", 700, 170, 510, 400, C.navy, true);
    addText(slide, "arch-right-title", "Trust layer", 730, 198, 420, 28, { fontSize: "19pt", color: C.paper, bold: true });
    const trustRows = [
      ["Pure Python rules", "arithmetic, GST, ITC"],
      ["Postgres state", "checkpoint, ledger, audit"],
      ["Approval gate", "no silent posting"],
      ["Traceable reasons", "why the run passed or held"],
    ];
    trustRows.forEach((row, i) => {
      addRect(slide, `trust-row-${i}`, 730, 250 + i * 64, 420, 48, i % 2 === 0 ? "#234B67" : "#20425C", true);
      addText(slide, `trust-row-title-${i}`, row[0], 746, 263 + i * 64, 175, 22, { fontSize: "12pt", color: C.paleTeal, bold: true });
      addText(slide, `trust-row-body-${i}`, row[1], 930, 263 + i * 64, 200, 22, { fontSize: "11pt", color: C.paper });
    });
    addFooter(slide, 4);
  }

  // Slide 5: proof
  {
    const slide = presentation.slides.add();
    slide.background.fill = C.paper;
    addTitle(slide, 5, "A single invoice becomes an explainable decision", "The current prototype already demonstrates the core trust loop");
    addRect(slide, "proof-json", 70, 170, 520, 390, C.ink, true);
    addText(slide, "proof-json-title", "Structured candidate", 100, 198, 360, 28, { fontSize: "18pt", color: C.paleTeal, bold: true });
    addText(slide, "proof-json-body", '{\n  "invoice_number": "DEMO-001",\n  "supplier": "Sharma Traders & Co.",\n  "total": "INR 1,180.00",\n  "hsn": "4820",\n  "confidence": 0.95,\n  "source": "sie"\n}', 100, 250, 420, 230, { fontSize: "16pt", color: C.paper });
    addRect(slide, "proof-rules", 650, 170, 560, 390, C.cream, true);
    addText(slide, "proof-rules-title", "Decision evidence", 680, 198, 380, 28, { fontSize: "18pt", color: C.navy, bold: true });
    addCheckRow(slide, "proof-row-1", "Invoice totals", "PASS", 690, 255, 460);
    addCheckRow(slide, "proof-row-2", "Extraction confidence", "PASS", 690, 300, 460);
    addCheckRow(slide, "proof-row-3", "HSN + tax rate", "PASS", 690, 345, 460);
    addCheckRow(slide, "proof-row-4", "Party match", "PASS", 690, 390, 460);
    addCheckRow(slide, "proof-row-5", "GSTR-2B presence", "PASS", 690, 435, 460);
    addRect(slide, "proof-result", 690, 490, 460, 42, C.paleTeal, true);
    addText(slide, "proof-result-text", "Status: needs approval", 710, 501, 420, 22, { fontSize: "14pt", color: C.teal, bold: true, alignment: "center" });
    addFooter(slide, 5, "LedgerFlow local demo run; synthetic invoice and mock GSTR-2B data");
  }

  // Slide 6: competitors
  {
    const slide = presentation.slides.add();
    slide.background.fill = C.cream;
    addTitle(slide, 6, "The market has billing tools. LedgerFlow starts where they stop", "Existing products manage records and outbound documents; LedgerFlow focuses on inbound uncertainty");
    const x = [70, 365, 580, 795, 1010];
    const widths = [280, 200, 200, 200, 200];
    addRect(slide, "comp-table", 70, 170, 1140, 410, C.paper, true);
    addRect(slide, "comp-header", 70, 170, 1140, 55, C.navy, true);
    addText(slide, "comp-header-feature", "Workflow", 92, 188, 240, 24, { fontSize: "13pt", color: C.paper, bold: true });
    ["Zoho", "Vyapar", "TallyPrime", "LedgerFlow"].forEach((label, i) => {
      addText(slide, `comp-head-${i}`, label, x[i + 1], 188, widths[i + 1] - 24, 24, { fontSize: "12pt", color: i === 3 ? C.paleTeal : C.paper, bold: true, alignment: "center" });
    });
    const rows = [
      ["Create invoices / books", "Yes", "Yes", "Yes", "Not the wedge"],
      ["Share documents on WhatsApp", "Yes", "Share PDFs", "Yes", "Inbound-first"],
      ["Read messy invoice photos", "Not core", "Not core", "Not core", "SIE extraction"],
      ["Hold on tax / confidence risk", "Review tools", "Reports", "Controls", "Rules + approval"],
      ["Match payment to invoice", "Available", "Available", "Available", "Approval reminder"],
    ];
    rows.forEach((row, r) => {
      const y = 225 + r * 67;
      if (r % 2 === 0) addRect(slide, `comp-band-${r}`, 70, y, 1140, 67, "#F3F7FA", false);
      addText(slide, `comp-row-label-${r}`, row[0], 92, y + 21, 240, 22, { fontSize: "11pt", color: C.ink, bold: true });
      row.slice(1).forEach((value, i) => addText(slide, `comp-cell-${r}-${i}`, value, x[i + 1], y + 21, widths[i + 1] - 24, 22, { fontSize: "10.5pt", color: i === 3 ? C.teal : C.slate, bold: i === 3, alignment: "center" }));
    });
    addText(slide, "comp-note", "Positioning based on publicly documented product capabilities; LedgerFlow is an early prototype, not a replacement accounting suite.", 70, 600, 1140, 32, { fontSize: "10pt", color: C.slate, italic: true });
    addFooter(slide, 6, "Zoho Invoice India; Vyapar; TallyPrime with WhatsApp product documentation");
  }

  // Slide 7: impact
  {
    const slide = presentation.slides.add();
    slide.background.fill = C.paper;
    addTitle(slide, 7, "The wedge is a trusted back office for vendors who already live in chat", "The pilot should measure time saved and mistakes avoided, not just model accuracy");
    addRect(slide, "impact-left", 70, 170, 510, 390, C.navy, true);
    addText(slide, "impact-left-title", "Vendor impact", 100, 198, 400, 28, { fontSize: "19pt", color: C.paleTeal, bold: true });
    const impacts = [
      "Less typing from photos and PDFs",
      "Fewer silent GST and total errors",
      "Faster payment follow-up",
      "A clear reason for every hold",
    ];
    impacts.forEach((t, i) => {
      addText(slide, `impact-item-${i}`, `0${i + 1}`, 104, 260 + i * 58, 32, 24, { fontSize: "14pt", color: C.coral, bold: true });
      addText(slide, `impact-copy-${i}`, t, 150, 260 + i * 58, 360, 28, { fontSize: "14pt", color: C.paper, bold: i === 0 });
    });
    addRect(slide, "impact-right", 650, 170, 560, 390, C.cream, true);
    addText(slide, "impact-right-title", "Pilot scorecard", 680, 198, 400, 28, { fontSize: "19pt", color: C.navy, bold: true });
    const metrics = [
      ["Time to candidate", "from file received to JSON"],
      ["Straight-through rate", "share reaching approval"],
      ["Hold precision", "share of holds a reviewer agrees with"],
      ["Payment match rate", "full and partial payments matched"],
    ];
    metrics.forEach((m, i) => {
      addRect(slide, `metric-${i}`, 680, 250 + i * 62, 500, 48, i % 2 === 0 ? C.paper : "#EEF4F2", true);
      addText(slide, `metric-title-${i}`, m[0], 698, 263 + i * 62, 210, 22, { fontSize: "12pt", color: C.teal, bold: true });
      addText(slide, `metric-body-${i}`, m[1], 918, 263 + i * 62, 240, 22, { fontSize: "10.5pt", color: C.ink });
    });
    addFooter(slide, 7);
  }

  // Slide 8: roadmap and ask
  {
    const slide = presentation.slides.add();
    slide.background.fill = C.navy;
    addText(slide, "roadmap-kicker", "THE NEXT DECISION", M, 56, 280, 22, { fontSize: "11pt", color: C.paleTeal, bold: true });
    addText(slide, "roadmap-title", "Build the trusted pipeline first. Then put it inside WhatsApp.", M, 100, 1050, 70, { fontSize: "30pt", color: C.paper, bold: true });
    addText(slide, "roadmap-sub", "A focused pilot can prove the workflow before a larger integration", M, 183, 900, 32, { fontSize: "16pt", color: "#D7E2E8" });
    const roadmap = [
      ["Now", "Image/PDF SIE extraction", "Rules, HSN rerank, approval queue", C.paleTeal, C.teal],
      ["Next", "Voice notes + UPI CSV", "Payment matching and reminders", C.paleAmber, "#9B6B00"],
      ["Pilot", "WhatsApp Cloud API", "Multilingual replies and buttons", C.paleCoral, C.coral],
    ];
    roadmap.forEach((r, i) => {
      const x = 80 + i * 380;
      addRect(slide, `roadmap-card-${i}`, x, 282, 320, 190, r[3], true);
      addText(slide, `roadmap-label-${i}`, r[0], x + 22, 304, 100, 22, { fontSize: "12pt", color: r[4], bold: true });
      addText(slide, `roadmap-title-${i}`, r[1], x + 22, 345, 275, 50, { fontSize: "18pt", color: C.navy, bold: true });
      addText(slide, `roadmap-body-${i}`, r[2], x + 22, 414, 270, 34, { fontSize: "12pt", color: C.ink });
    });
    addRect(slide, "ask-panel", 80, 518, 1080, 70, "#234B67", true);
    addText(slide, "ask-text", "Ask: pilot LedgerFlow with five small traders and measure time to books, hold precision, and payment matching.", 110, 540, 1020, 28, { fontSize: "16pt", color: C.paper, bold: true, alignment: "center" });
    addText(slide, "roadmap-footer", "LedgerFlow  |  AI reads. Rules check. A person approves.", M, 648, 650, 24, { fontSize: "11pt", color: C.paleTeal, bold: true });
    addText(slide, "roadmap-page", "08", W - 100, 648, 36, 20, { fontSize: "9pt", color: "#B7C9D6", alignment: "right" });
  }

  return presentation;
}

async function main() {
  await fs.mkdir(OUT_DIR, { recursive: true });
  const presentation = buildDeck();
  for (const [index, slide] of presentation.slides.items.entries()) {
    const stem = `slide-${String(index + 1).padStart(2, "0")}`;
    const png = await presentation.export({ slide, format: "png", scale: 1 });
    await writeBlob(`${OUT_DIR}/${stem}.png`, png);
  }
  const montage = await presentation.export({ format: "webp", montage: true });
  await writeBlob(`${OUT_DIR}/montage.webp`, montage);
  const pptx = await PresentationFile.exportPptx(presentation);
  await pptx.save(PPTX_PATH);
  console.log(PPTX_PATH);
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
