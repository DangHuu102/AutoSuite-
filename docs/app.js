(() => {
  "use strict";

  const CDN = {
    pdfLib: "https://cdn.jsdelivr.net/npm/pdf-lib@1.17.1/dist/pdf-lib.min.js",
    fontkit: "https://cdn.jsdelivr.net/npm/@pdf-lib/fontkit@1.1.1/dist/fontkit.umd.min.js",
    robotoTtf: "https://cdn.jsdelivr.net/gh/googlefonts/roboto@main/src/hinted/Roboto-Regular.ttf",
    pdfJs: "https://cdn.jsdelivr.net/npm/pdfjs-dist@3.11.174/build/pdf.min.js",
    pdfJsWorker: "https://cdn.jsdelivr.net/npm/pdfjs-dist@3.11.174/build/pdf.worker.min.js",
    mammoth: "https://cdn.jsdelivr.net/npm/mammoth@1.8.0/mammoth.browser.min.js",
    xlsx: "https://cdn.jsdelivr.net/npm/xlsx@0.18.5/dist/xlsx.full.min.js",
    html2canvas: "https://cdn.jsdelivr.net/npm/html2canvas@1.4.1/dist/html2canvas.min.js",
    tesseract: "https://cdn.jsdelivr.net/npm/tesseract.js@5/dist/tesseract.min.js",
    heic2any: "https://cdn.jsdelivr.net/npm/heic2any@0.0.4/dist/heic2any.min.js",
  };

  const IMAGE_EXTS = new Set([".png", ".jpg", ".jpeg", ".jfif", ".webp", ".bmp", ".heic", ".heif"]);
  const BROWSER_OFFICE_EXTS = new Set([".docx", ".xlsx", ".xls", ".csv", ".txt", ".rtf"]);
  const SERVER_ONLY_OFFICE_EXTS = new Set([".doc", ".ppt", ".pptx", ".odt", ".ods", ".odp"]);
  const A4_W = 595.28;
  const A4_H = 841.89;
  const MAX_CANVAS_PIXELS = 14_000_000;

  const state = {
    mode: "auto",
    pdfRouteChoice: "docx", // docx | ocr | compress
    wordMode: "layout", // layout | visual | ocr_text
    compressLevel: "balanced",
    imageFormat: "png",
    imgMergeChoice: true,
    serverUrl: "",
    serverHealthy: false,
    files: [],
    objectUrls: [],
    previewObjectUrls: [],
    dragSrcIndex: -1,
    cancelled: false,
    processing: false,
    activeOcrWorker: null,
    outputs: [],
    outputPagesCache: new Map(),
    elapsedSec: 0,
    startedAt: 0,
    elapsedTimer: null,
    serverJobId: null,
    lastRunError: "",
  };

  const $ = (id) => document.getElementById(id);

  const els = {
    dragOverlay: $("drag-overlay"),
    brandHome: $("brand-home"),
    btnOpenServerModal: $("btn-open-server-modal"),
    runtimePillLabel: $("runtime-pill-label"),
    step1: $("step-pill-1"),
    step2: $("step-pill-2"),
    step3: $("step-pill-3"),
    toast: $("global-toast"),
    viewUpload: $("view-upload"),
    viewConverting: $("view-converting"),
    viewDownload: $("view-download"),
    heroTitle: $("hero-title"),
    heroSub: $("hero-subtitle"),
    dropzone: $("dropzone"),
    dropzoneHeadline: $("dropzone-headline"),
    dropzoneHint: $("dropzone-hint"),
    fileInput: $("file-input"),
    btnPickFiles: $("btn-pick-files"),
    chkAutostart: $("chk-autostart"),
    stagedPanel: $("staged-panel"),
    autoRouteChip: $("auto-route-chip"),
    stagedTotalSize: $("staged-total-size"),
    btnRemoveInvalid: $("btn-remove-invalid"),
    btnAddMore: $("btn-add-more"),
    btnClearFiles: $("btn-clear-files"),
    validationBanner: $("validation-banner"),
    smartSwitchBanner: $("smart-switch-banner"),
    routeOptionsBar: $("route-options-bar"),
    optPdfRoute: $("opt-pdf-route"),
    optWordMode: $("opt-word-mode"),
    optOcrControls: $("opt-ocr-controls"),
    chkEnableOcr: $("chk-enable-ocr"),
    selectOcrLang: $("select-ocr-lang"),
    optCompressLevel: $("opt-compress-level"),
    optSplitControls: $("opt-split-controls"),
    inputPageRanges: $("input-page-ranges"),
    selectRotation: $("select-rotation"),
    chkSplitEach: $("chk-split-each"),
    optImgFormat: $("opt-img-format"),
    optImageMerge: $("opt-image-merge"),
    optMergedNameWrap: $("opt-merged-name-wrap"),
    inputMergedName: $("input-merged-name"),
    reorderHint: $("reorder-hint"),
    stagedFileList: $("staged-file-list"),
    btnStartConvert: $("btn-start-convert"),
    progressPhase: $("progress-phase-label"),
    progressElapsed: $("progress-elapsed"),
    progressPct: $("progress-percent"),
    progressHeadline: $("progress-headline"),
    progressSub: $("progress-subtext"),
    progressOuter: $("progress-bar-outer"),
    progressFill: $("progress-bar-fill"),
    progressCounter: $("progress-counter"),
    btnCancelJob: $("btn-cancel-job"),
    downloadIssues: $("download-issues-box"),
    singleCard: $("single-download-card"),
    singleElapsed: $("single-elapsed"),
    singleExtBadge: $("single-ext-badge"),
    singleNameStem: $("single-name-stem"),
    singleExtLocked: $("single-ext-locked"),
    singleMetaChips: $("single-meta-chips"),
    btnSingleDownload: $("btn-single-download"),
    btnSingleSaveAs: $("btn-single-save-as"),
    btnSingleQuickPreview: $("btn-single-quick-preview"),
    btnSingleQuickChat: $("btn-single-quick-chat"),
    singleTextTools: $("single-text-tools"),
    btnSingleCopyText: $("btn-single-copy-text"),
    btnSingleDownloadTxt: $("btn-single-download-txt"),
    singleSaveFeedback: $("single-save-feedback"),
    batchCard: $("batch-download-card"),
    batchElapsed: $("batch-elapsed"),
    batchTitle: $("batch-summary-title"),
    btnBatchZip: $("btn-batch-zip"),
    batchList: $("batch-output-list"),
    optionalDrawers: $("optional-drawers"),
    drawerPreview: $("drawer-preview"),
    previewSelectorRow: $("preview-selector-row"),
    selectPreviewOutput: $("select-preview-output"),
    linkPreviewNewtab: $("link-preview-newtab"),
    previewContainer: $("preview-container"),
    drawerDocChat: $("drawer-doc-chat"),
    docChatEnginePill: $("doc-chat-engine-pill"),
    docChatFileRow: $("doc-chat-file-row"),
    selectChatOutput: $("select-chat-output"),
    btnChatClear: $("btn-chat-clear"),
    docChatChips: $("doc-chat-chips"),
    docChatMessages: $("doc-chat-messages"),
    formDocChat: $("form-doc-chat"),
    inputDocChat: $("input-doc-chat"),
    btnChatSend: $("btn-chat-send"),
    btnConvertAnother: $("btn-convert-another"),
    serverModal: $("server-modal"),
    btnCloseServerModal: $("btn-close-server-modal"),
    inputServerUrl: $("input-server-url"),
    serverModalStatus: $("server-modal-status"),
    btnDisconnectServer: $("btn-disconnect-server"),
    btnTestConnectServer: $("btn-test-connect-server"),
  };

  // Lazy CDN Script Loaders
  const _scriptPromises = new Map();
  let _robotoFontBytes = null;

  function loadScript(src) {
    if (_scriptPromises.has(src)) return _scriptPromises.get(src);
    const p = new Promise((resolve, reject) => {
      const s = document.createElement("script");
      s.src = src;
      s.async = true;
      s.onload = () => resolve();
      s.onerror = () => {
        _scriptPromises.delete(src);
        reject(new Error("Không tải được thư viện xử lý từ CDN. Hãy kiểm tra kết nối mạng."));
      };
      document.head.appendChild(s);
    });
    _scriptPromises.set(src, p);
    return p;
  }

  async function ensurePdfLib() {
    if (!window.PDFLib) await loadScript(CDN.pdfLib);
    return window.PDFLib;
  }

  async function ensureFontkitAndRoboto() {
    try {
      if (!window.fontkit) await loadScript(CDN.fontkit);
      if (!_robotoFontBytes) {
        const res = await fetch(CDN.robotoTtf);
        if (res.ok) _robotoFontBytes = new Uint8Array(await res.arrayBuffer());
      }
      return { fontkit: window.fontkit, fontBytes: _robotoFontBytes };
    } catch (_) {
      return { fontkit: null, fontBytes: null };
    }
  }

  async function ensurePdfJs() {
    if (!window.pdfjsLib) {
      await loadScript(CDN.pdfJs);
      window.pdfjsLib.GlobalWorkerOptions.workerSrc = CDN.pdfJsWorker;
    }
    return window.pdfjsLib;
  }

  async function ensureMammoth() {
    if (!window.mammoth) await loadScript(CDN.mammoth);
    return window.mammoth;
  }

  async function ensureXlsx() {
    if (!window.XLSX) await loadScript(CDN.xlsx);
    return window.XLSX;
  }

  async function ensureHtml2Canvas() {
    if (!window.html2canvas) await loadScript(CDN.html2canvas);
    return window.html2canvas;
  }

  async function ensureTesseract() {
    if (!window.Tesseract) await loadScript(CDN.tesseract);
    return window.Tesseract;
  }

  async function ensureHeic2Any() {
    if (!window.heic2any) await loadScript(CDN.heic2any);
    return window.heic2any;
  }

  // Utilities
  function showToast(msg) {
    els.toast.textContent = msg;
    els.toast.hidden = false;
    clearTimeout(showToast._t);
    showToast._t = setTimeout(() => {
      els.toast.hidden = true;
    }, 3600);
  }

  function formatBytes(n) {
    if (!n || n < 1024) return `${n || 0} B`;
    if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
    return `${(n / (1024 * 1024)).toFixed(2)} MB`;
  }

  function getExt(name) {
    const i = (name || "").lastIndexOf(".");
    return i >= 0 ? name.slice(i).toLowerCase() : "";
  }

  function stripExt(name) {
    const i = (name || "").lastIndexOf(".");
    return i > 0 ? name.slice(0, i) : name || "tai-lieu";
  }

  function cleanStem(stem) {
    return (stem || "tai-lieu")
      .replace(/[\\/:*?"<>|]+/g, "-")
      .replace(/\s+/g, " ")
      .trim() || "tai-lieu";
  }

  function deduplicateNames(items) {
    const seen = new Map();
    return items.map((item) => {
      const key = item.name.toLowerCase();
      const count = seen.get(key) || 0;
      seen.set(key, count + 1);
      if (count === 0) return item;
      const ext = getExt(item.name);
      const stem = stripExt(item.name);
      return { ...item, name: `${stem}-${count + 1}${ext}` };
    });
  }

  function fileKind(file) {
    const ext = getExt(file.name);
    if (ext === ".pdf" || file.type === "application/pdf") return "pdf";
    if (IMAGE_EXTS.has(ext) || (file.type && file.type.startsWith("image/"))) return "image";
    if (BROWSER_OFFICE_EXTS.has(ext)) return "office";
    if (SERVER_ONLY_OFFICE_EXTS.has(ext)) return "office_legacy";
    return "other";
  }

  function isMobilePreview() {
    return window.innerWidth < 720 || (window.matchMedia && window.matchMedia("(pointer: coarse)").matches);
  }

  function setStepper(stepIdx) {
    [els.step1, els.step2, els.step3].forEach((el, i) => {
      el.classList.remove("active", "done");
      if (i + 1 < stepIdx) el.classList.add("done");
      else if (i + 1 === stepIdx) el.classList.add("active");
    });
  }

  function showView(view) {
    els.viewUpload.hidden = view !== "upload";
    els.viewConverting.hidden = view !== "converting";
    els.viewDownload.hidden = view !== "download";
    setStepper(view === "upload" ? 1 : view === "converting" ? 2 : 3);
  }

  function revokePreviewUrls() {
    for (const u of state.previewObjectUrls) {
      try { URL.revokeObjectURL(u); } catch (_) {}
    }
    state.previewObjectUrls = [];
  }

  function revokeOutputUrls() {
    revokePreviewUrls();
    for (const o of state.outputs) {
      if (o.blobUrl) {
        try { URL.revokeObjectURL(o.blobUrl); } catch (_) {}
      }
    }
    state.outputs = [];
    state.outputPagesCache.clear();
  }

  function revokeStagedThumbUrls() {
    for (const u of state.objectUrls) {
      try { URL.revokeObjectURL(u); } catch (_) {}
    }
    state.objectUrls = [];
  }

  async function terminateActiveJob() {
    state.cancelled = true;
    clearInterval(state.elapsedTimer);
    if (state.activeOcrWorker) {
      const w = state.activeOcrWorker;
      state.activeOcrWorker = null;
      try { await w.terminate(); } catch (_) {}
    }
    if (state.serverJobId && state.serverUrl) {
      const jid = state.serverJobId;
      state.serverJobId = null;
      try { fetch(`${state.serverUrl}/api/jobs/${jid}`, { method: "DELETE" }); } catch (_) {}
    }
    state.processing = false;
  }

  // Strict HTML Sanitizer (DOMParser allowlist) to prevent XSS from malicious DOCX/XLSX/CSV
  const SAFE_HTML_TAGS = new Set([
    "H1", "H2", "H3", "H4", "H5", "H6",
    "P", "DIV", "SPAN", "BR", "HR",
    "STRONG", "B", "EM", "I", "U", "S", "SUB", "SUP", "BLOCKQUOTE", "PRE", "CODE",
    "UL", "OL", "LI",
    "TABLE", "THEAD", "TBODY", "TFOOT", "TR", "TH", "TD", "CAPTION",
    "IMG", "A",
  ]);
  const BLOCKED_SUBTREE_TAGS = new Set([
    "SCRIPT", "STYLE", "IFRAME", "OBJECT", "EMBED", "SVG", "MATH",
    "LINK", "META", "BASE", "FORM", "INPUT", "BUTTON", "TEXTAREA", "SELECT", "TEMPLATE", "NOSCRIPT",
  ]);

  function sanitizeHtmlToFragment(rawHtml) {
    const parser = new DOMParser();
    const doc = parser.parseFromString(String(rawHtml || ""), "text/html");
    const frag = document.createDocumentFragment();

    function cloneSafe(node) {
      if (node.nodeType === Node.TEXT_NODE) {
        return document.createTextNode(node.nodeValue || "");
      }
      if (node.nodeType !== Node.ELEMENT_NODE) return null;
      const tag = node.tagName.toUpperCase();
      if (BLOCKED_SUBTREE_TAGS.has(tag)) return null;

      let outEl;
      if (SAFE_HTML_TAGS.has(tag)) {
        outEl = document.createElement(tag === "A" ? "span" : tag.toLowerCase());
        if (tag === "IMG") {
          const src = (node.getAttribute("src") || "").trim();
          if (/^data:image\/(png|jpeg|jpg|webp|gif|bmp);base64,/i.test(src)) {
            outEl.setAttribute("src", src);
          } else {
            return null;
          }
          const alt = node.getAttribute("alt");
          if (alt) outEl.setAttribute("alt", alt.slice(0, 200));
        } else if (tag === "TD" || tag === "TH") {
          const cs = parseInt(node.getAttribute("colspan") || "", 10);
          const rs = parseInt(node.getAttribute("rowspan") || "", 10);
          if (cs > 1 && cs <= 30) outEl.setAttribute("colspan", String(cs));
          if (rs > 1 && rs <= 100) outEl.setAttribute("rowspan", String(rs));
        } else if (tag === "DIV" && node.classList.contains("as-sheet-title")) {
          outEl.className = "as-sheet-title";
        }
      } else {
        outEl = document.createElement("span");
      }

      for (const child of node.childNodes) {
        const safeChild = cloneSafe(child);
        if (safeChild) outEl.appendChild(safeChild);
      }
      return outEl;
    }

    for (const child of doc.body.childNodes) {
      const safeChild = cloneSafe(child);
      if (safeChild) frag.appendChild(safeChild);
    }
    return frag;
  }

  // Zero-dependency CRC32 uncompressed ZIP creator (used for .ZIP & .DOCX OOXML)
  const CRC_TABLE = (() => {
    const t = new Uint32Array(256);
    for (let i = 0; i < 256; i++) {
      let c = i;
      for (let k = 0; k < 8; k++) c = (c & 1) ? (0xedb88320 ^ (c >>> 1)) : (c >>> 1);
      t[i] = c >>> 0;
    }
    return t;
  })();

  function crc32(bytes) {
    let c = 0xffffffff;
    for (let i = 0; i < bytes.length; i++) c = CRC_TABLE[(c ^ bytes[i]) & 0xff] ^ (c >>> 8);
    return (c ^ 0xffffffff) >>> 0;
  }

  async function buildZipBlob(entries, mimeType = "application/zip") {
    const encoder = new TextEncoder();
    const uniqueEntries = deduplicateNames(entries);
    const localParts = [];
    const centralParts = [];
    let offset = 0;

    for (const entry of uniqueEntries) {
      const data = entry.bytes instanceof Uint8Array
        ? entry.bytes
        : typeof entry.text === "string"
          ? encoder.encode(entry.text)
          : new Uint8Array(await entry.blob.arrayBuffer());
      const nameBytes = encoder.encode(entry.name);
      const crc = crc32(data);
      const size = data.length;

      const localHeader = new Uint8Array(30 + nameBytes.length);
      const lv = new DataView(localHeader.buffer);
      lv.setUint32(0, 0x04034b50, true);
      lv.setUint16(4, 20, true);
      lv.setUint16(6, 0x0800, true);
      lv.setUint16(8, 0, true);
      lv.setUint32(14, crc, true);
      lv.setUint32(18, size, true);
      lv.setUint32(22, size, true);
      lv.setUint16(26, nameBytes.length, true);
      localHeader.set(nameBytes, 30);
      localParts.push(localHeader, data);

      const central = new Uint8Array(46 + nameBytes.length);
      const cv = new DataView(central.buffer);
      cv.setUint32(0, 0x02014b50, true);
      cv.setUint16(4, 20, true);
      cv.setUint16(6, 20, true);
      cv.setUint16(8, 0x0800, true);
      cv.setUint16(10, 0, true);
      cv.setUint32(16, crc, true);
      cv.setUint32(20, size, true);
      cv.setUint32(24, size, true);
      cv.setUint16(28, nameBytes.length, true);
      cv.setUint32(42, offset, true);
      central.set(nameBytes, 46);
      centralParts.push(central);

      offset += localHeader.length + data.length;
    }

    const centralSize = centralParts.reduce((s, p) => s + p.length, 0);
    const eocd = new Uint8Array(22);
    const ev = new DataView(eocd.buffer);
    ev.setUint32(0, 0x06054b50, true);
    ev.setUint16(8, uniqueEntries.length, true);
    ev.setUint16(10, uniqueEntries.length, true);
    ev.setUint32(12, centralSize, true);
    ev.setUint32(16, offset, true);

    return new Blob([...localParts, ...centralParts, eocd], { type: mimeType });
  }

  // Real OOXML .DOCX Builder (Strict ECMA-376 valid: distinct DrawingML IDs, clean pageBreakBefore)
  function escapeXml(str) {
    return String(str ?? "")
      .replace(/[\x00-\x08\x0B\x0C\x0E-\x1F\uFFFE\uFFFF]/g, "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&apos;");
  }

  function makeParagraphXml(text, opts = {}) {
    const clean = escapeXml(text);
    const sz = opts.fontSizeHalfPt || 22;
    const bold = opts.bold ? "<w:b/>" : "";
    const spaceAfter = opts.spaceAfter ?? 110;
    const pageBreak = opts.pageBreakBefore ? "<w:pageBreakBefore/>" : "";
    return `<w:p><w:pPr>${pageBreak}<w:spacing w:after="${spaceAfter}" w:line="276" w:lineRule="auto"/></w:pPr><w:r><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:cs="Calibri"/>${bold}<w:sz w:val="${sz}"/><w:szCs w:val="${sz}"/></w:rPr><w:t xml:space="preserve">${clean}</w:t></w:r></w:p>`;
  }

  function makeTableXml(rows, pageBreakBefore = false) {
    if (!Array.isArray(rows) || !rows.length) return "";
    const maxCols = rows.reduce((m, r) => Math.max(m, Array.isArray(r) ? r.length : 0), 1);
    const colW = Math.floor(9360 / maxCols);
    const grid = Array.from({ length: maxCols }, () => `<w:gridCol w:w="${colW}"/>`).join("");
    const trXml = rows
      .map((row, rIdx) => {
        const cells = Array.from({ length: maxCols }, (_, cIdx) => {
          const val = escapeXml(Array.isArray(row) ? (row[cIdx] ?? "") : "");
          const shd = rIdx === 0 ? `<w:shd w:val="clear" w:color="auto" w:fill="F1F5F9"/>` : "";
          const bTag = rIdx === 0 ? "<w:b/>" : "";
          return `<w:tc><w:tcPr><w:tcW w:w="${colW}" w:type="dxa"/>${shd}<w:tcMar><w:top w:w="80" w:type="dxa"/><w:bottom w:w="80" w:type="dxa"/><w:left w:w="110" w:type="dxa"/><w:right w:w="110" w:type="dxa"/></w:tcMar></w:tcPr><w:p><w:pPr><w:spacing w:after="40"/></w:pPr><w:r><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:cs="Calibri"/>${bTag}<w:sz w:val="20"/><w:szCs w:val="20"/></w:rPr><w:t xml:space="preserve">${val}</w:t></w:r></w:p></w:tc>`;
        }).join("");
        return `<w:tr>${cells}</w:tr>`;
      })
      .join("");

    const leadBreak = pageBreakBefore ? `<w:p><w:pPr><w:pageBreakBefore/><w:spacing w:after="20"/></w:pPr></w:p>` : "";
    return `${leadBreak}<w:tbl><w:tblPr><w:tblW w:w="9360" w:type="dxa"/><w:tblBorders><w:top w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/><w:left w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/><w:bottom w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/><w:right w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/><w:insideH w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/><w:insideV w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/></w:tblBorders></w:tblPr><w:tblGrid>${grid}</w:tblGrid>${trXml}</w:tbl><w:p><w:pPr><w:spacing w:after="80"/></w:pPr></w:p>`;
  }

  function makeImageParagraphXml(rId, imgIdx, widthPx, heightPx, pageBreakBefore = false) {
    const safeW = Number.isFinite(widthPx) && widthPx > 0 ? widthPx : 800;
    const safeH = Number.isFinite(heightPx) && heightPx > 0 ? heightPx : 1120;
    const maxWidthEmu = 5943600;
    const maxHeightEmu = 8000000;
    const ratio = Math.min(maxWidthEmu / safeW, maxHeightEmu / safeH);
    const cx = Math.max(91440, Math.round(safeW * ratio));
    const cy = Math.max(91440, Math.round(safeH * ratio));
    const docPrId = imgIdx * 2 - 1;
    const cNvPrId = imgIdx * 2;
    const pageBreak = pageBreakBefore ? "<w:pageBreakBefore/>" : "";
    return `<w:p><w:pPr>${pageBreak}<w:jc w:val="center"/><w:spacing w:after="40"/></w:pPr><w:r><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0"><wp:extent cx="${cx}" cy="${cy}"/><wp:docPr id="${docPrId}" name="PageImage${imgIdx}"/><wp:cNvGraphicFramePr><a:graphicFrameLocks xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" noChangeAspect="1"/></wp:cNvGraphicFramePr><a:graphic xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture"><pic:pic xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture"><pic:nvPicPr><pic:cNvPr id="${cNvPrId}" name="page${imgIdx}.jpg"/><pic:cNvPicPr/></pic:nvPicPr><pic:blipFill><a:blip r:embed="${rId}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill><pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="${cx}" cy="${cy}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>`;
  }

  async function buildDocxBlob(blocks) {
    const mediaEntries = [];
    const rels = [
      `<Relationship Id="rIdStyles" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>`,
    ];
    let imgCounter = 0;
    const bodyXmlParts = [];
    let pendingBreak = false;

    for (const blk of blocks) {
      if (blk.type === "pagebreak") {
        if (bodyXmlParts.length > 0) pendingBreak = true;
        continue;
      }
      if (blk.type === "paragraph") {
        bodyXmlParts.push(makeParagraphXml(blk.text, { ...blk, pageBreakBefore: pendingBreak }));
        pendingBreak = false;
      } else if (blk.type === "table" && Array.isArray(blk.rows) && blk.rows.length) {
        bodyXmlParts.push(makeTableXml(blk.rows, pendingBreak));
        pendingBreak = false;
      } else if (blk.type === "image" && blk.bytes) {
        imgCounter += 1;
        const rId = `rIdImg${imgCounter}`;
        const fileName = `media/page${imgCounter}.jpg`;
        mediaEntries.push({ name: `word/${fileName}`, bytes: blk.bytes });
        rels.push(
          `<Relationship Id="${rId}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="${fileName}"/>`
        );
        bodyXmlParts.push(makeImageParagraphXml(rId, imgCounter, blk.width, blk.height, pendingBreak));
        pendingBreak = false;
      }
    }

    if (!bodyXmlParts.length) {
      bodyXmlParts.push(makeParagraphXml("(Tài liệu trống)"));
    }

    const documentXml = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing">
  <w:body>
    ${bodyXmlParts.join("\n    ")}
    <w:sectPr>
      <w:pgSz w:w="11906" w:h="16838"/>
      <w:pgMar w:top="1134" w:right="1134" w:bottom="1134" w:left="1134" w:header="708" w:footer="708" w:gutter="0"/>
    </w:sectPr>
  </w:body>
</w:document>`;

    const stylesXml = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:style w:type="paragraph" w:default="1" w:styleId="Normal">
    <w:name w:val="Normal"/>
    <w:rPr>
      <w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:cs="Calibri"/>
      <w:sz w:val="22"/>
      <w:szCs w:val="22"/>
    </w:rPr>
  </w:style>
</w:styles>`;

    const contentTypesXml = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Default Extension="jpg" ContentType="image/jpeg"/>
  <Default Extension="jpeg" ContentType="image/jpeg"/>
  <Default Extension="png" ContentType="image/png"/>
  <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
  <Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>
</Types>`;

    const rootRelsXml = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>`;

    const docRelsXml = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  ${rels.join("\n  ")}
</Relationships>`;

    return buildZipBlob(
      [
        { name: "[Content_Types].xml", text: contentTypesXml },
        { name: "_rels/.rels", text: rootRelsXml },
        { name: "word/_rels/document.xml.rels", text: docRelsXml },
        { name: "word/styles.xml", text: stylesXml },
        { name: "word/document.xml", text: documentXml },
        ...mediaEntries,
      ],
      "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    );
  }

  // Tool Mode Metadata
  const MODE_META = {
    auto: {
      title: "Chuyển đổi Word, Excel, PDF & Scan OCR ngay trên trình duyệt",
      sub: "Word/Excel sang PDF, PDF sang Word giữ bảng, OCR tiếng Việt (Tesseract), Ghép/Nén/Tách/Xoay PDF, PDF sang Ảnh và Hỏi đáp tài liệu — chạy 100% trên GitHub Pages, không gửi tệp lên mạng.",
      dropHeadline: "Kéo thả tệp Word, Excel, PDF hoặc Ảnh vào đây",
      dropHint: "Hỗ trợ DOCX, XLSX, CSV, TXT, PDF, PNG, JPG, WebP, HEIC iPhone · Hoặc nhấn Ctrl+V để dán ảnh",
      accept: ".pdf,.docx,.xlsx,.xls,.csv,.txt,.rtf,.png,.jpg,.jpeg,.jfif,.webp,.heic,.heif,.bmp",
    },
    office2pdf: {
      title: "Chuyển Word (.docx), Excel (.xlsx), CSV sang PDF chuẩn A4",
      sub: "Giữ font tiếng Việt, bảng biểu và định dạng rõ nét — xử lý ngay trên trình duyệt không cần cài đặt.",
      dropHeadline: "Kéo thả tệp Word (.docx), Excel (.xlsx, .xls, .csv), TXT hoặc RTF",
      dropHint: "Hỗ trợ xuất nhiều trang chuẩn khổ A4 · Chạy 100% cục bộ trên trình duyệt",
      accept: ".docx,.xlsx,.xls,.csv,.txt,.rtf",
    },
    pdf2word: {
      title: "Chuyển PDF sang Word (.docx) giữ văn bản & bảng biểu",
      sub: "Tự nhận diện bảng cột, hỗ trợ xuất nguyên bố cục slide/ảnh hoặc chạy OCR tiếng Việt cho PDF scan.",
      dropHeadline: "Kéo thả tệp PDF cần chuyển sang Word (.docx)",
      dropHint: "Mở chuẩn trên Microsoft Word, Google Docs & LibreOffice",
      accept: ".pdf",
    },
    ocr2pdf: {
      title: "Scan / Ảnh → PDF chuẩn A4 có nhận diện chữ OCR tiếng Việt",
      sub: "Tự căn chỉnh khổ A4 dọc/ngang, hỗ trợ ảnh HEIC iPhone, và chạy Tesseract OCR tiếng Việt ngay trên trình duyệt.",
      dropHeadline: "Kéo thả ảnh scan (JPG, PNG, WebP, HEIC) hoặc PDF scan",
      dropHint: "Tạo PDF tìm kiếm được chữ (Ctrl+F), sao chép văn bản .TXT + hỏi đáp tài liệu",
      accept: ".png,.jpg,.jpeg,.jfif,.webp,.heic,.heif,.bmp,.pdf",
    },
    merge: {
      title: "Ghép nhiều PDF hoặc nhiều Ảnh thành 1 PDF chuẩn A4",
      sub: "Kéo thả để sắp xếp đúng thứ tự trang rồi gộp tức thì ngay trong trình duyệt.",
      dropHeadline: "Chọn từ 2 tệp PDF hoặc từ 2 tệp Ảnh",
      dropHint: "Gộp 100% cục bộ · Giữ nguyên độ nét gốc",
      accept: ".pdf,.png,.jpg,.jpeg,.jfif,.webp,.heic,.heif,.bmp",
    },
    compresspdf: {
      title: "Nén giảm dung lượng tệp PDF",
      sub: "Tối ưu cấu trúc PDF sắc nét hoặc nén mạnh để gửi Email / Zalo nhanh hơn.",
      dropHeadline: "Kéo thả tệp PDF cần nén nhẹ",
      dropHint: "Xử lý ngay trong trình duyệt — không tải tệp lên máy chủ bên ngoài",
      accept: ".pdf",
    },
    splitpdf: {
      title: "Tách trang & Xoay chiều PDF linh hoạt",
      sub: "Trích xuất đúng trang cần gửi (VD: 1-3, 5), tách từng trang hoặc xoay 90°/180°/270°.",
      dropHeadline: "Kéo thả tệp PDF cần tách hoặc xoay",
      dropHint: "Hỗ trợ nhiều khoảng trang và xuất thành tệp lẻ hoặc ZIP",
      accept: ".pdf",
    },
    pdf2img: {
      title: "Xuất từng trang PDF thành ảnh PNG / JPG sắc nét",
      sub: "Chuyển slide, chứng từ, báo cáo PDF thành hình ảnh chất lượng cao sẵn sàng chia sẻ.",
      dropHeadline: "Kéo thả tệp PDF cần xuất thành ảnh",
      dropHint: "Độ phân giải cao 2x · Tải từng ảnh hoặc tải 1 tệp .ZIP",
      accept: ".pdf",
    },
  };

  function updateFileInputAccept() {
    const meta = MODE_META[state.mode] || MODE_META.auto;
    let accept = meta.accept;
    if (state.serverHealthy && (state.mode === "auto" || state.mode === "office2pdf")) {
      accept += ",.doc,.ppt,.pptx,.odt,.ods,.odp";
    }
    els.fileInput.setAttribute("accept", accept);
  }

  function updateRuntimeBadge() {
    if (state.serverHealthy) {
      els.btnOpenServerModal.classList.add("connected");
      els.runtimePillLabel.textContent = "Đã kết nối máy chủ AutoSuite";
    } else {
      els.btnOpenServerModal.classList.remove("connected");
      els.runtimePillLabel.textContent = "Chạy trực tiếp · 100% riêng tư";
    }
    updateFileInputAccept();
  }

  function setMode(mode) {
    if (!MODE_META[mode]) mode = "auto";
    state.mode = mode;
    state.lastRunError = "";
    document.documentElement.dataset.mode = mode;
    document.querySelectorAll(".tool-tab").forEach((btn) => {
      const active = btn.dataset.mode === mode;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-selected", active ? "true" : "false");
    });
    const meta = MODE_META[mode];
    els.heroTitle.textContent = meta.title;
    els.heroSub.textContent = meta.sub;
    els.dropzoneHeadline.textContent = meta.dropHeadline;
    els.dropzoneHint.textContent = meta.dropHint;
    updateFileInputAccept();
    renderStagedPanel();
  }

  function computeRoute() {
    const inspected = state.files.map((f) => ({
      file: f,
      kind: fileKind(f),
      eligible: true,
      reason: "",
    }));

    const pdfs = inspected.filter((x) => x.kind === "pdf");
    const imgs = inspected.filter((x) => x.kind === "image");
    const offices = inspected.filter((x) => x.kind === "office");
    const legacyOffices = inspected.filter((x) => x.kind === "office_legacy");
    const others = inspected.filter((x) => x.kind === "other");
    const allOffices = [...offices, ...legacyOffices];

    let op = state.mode;
    let error = "";
    let switchSuggestion = null;
    let useServer = false;

    for (const it of others) {
      it.eligible = false;
      it.reason = "Định dạng chưa hỗ trợ";
    }
    if (!state.serverHealthy) {
      for (const it of legacyOffices) {
        it.eligible = false;
        it.reason = "Định dạng đời cũ .doc/.ppt/.pptx cần lưu sang .docx/.xlsx hoặc kết nối máy chủ";
      }
    }

    const validGroupCount =
      (pdfs.length > 0 ? 1 : 0) + (imgs.length > 0 ? 1 : 0) + (allOffices.length > 0 ? 1 : 0);

    if (op === "auto") {
      if (validGroupCount > 1) {
        error = "Đang trộn lẫn nhiều loại tệp khác nhau (Word/PDF/Ảnh). Hãy giữ 1 nhóm tệp hoặc bấm 'Loại bỏ tệp không hợp lệ'.";
      } else if (allOffices.length > 0) {
        op = "office2pdf";
      } else if (imgs.length > 0) {
        op = imgs.length > 1 && state.imgMergeChoice ? "ocr_merge_img" : "ocr2pdf";
      } else if (pdfs.length > 0) {
        if (state.pdfRouteChoice === "docx") op = "pdf2word";
        else if (state.pdfRouteChoice === "ocr") op = "ocr2pdf";
        else op = "compresspdf";
      }
    } else if (op === "office2pdf") {
      for (const it of inspected) {
        if (it.kind !== "office" && !(it.kind === "office_legacy" && state.serverHealthy)) {
          it.eligible = false;
          it.reason = it.reason || "Chỉ nhận Word (.docx), Excel (.xlsx/.csv), TXT/RTF";
        }
      }
      if (pdfs.length > 0 && allOffices.length === 0) {
        switchSuggestion = { text: "Bạn vừa thả tệp PDF — muốn chuyển sang Word (.docx)?", targetMode: "pdf2word", btnLabel: "Đổi sang PDF → Word" };
      } else if (imgs.length > 0 && allOffices.length === 0) {
        switchSuggestion = { text: "Bạn vừa thả ảnh — muốn chuyển thành PDF chuẩn A4 / OCR?", targetMode: "ocr2pdf", btnLabel: "Đổi sang Scan / Ảnh → PDF" };
      }
    } else if (op === "pdf2word" || op === "compresspdf" || op === "splitpdf" || op === "pdf2img") {
      for (const it of inspected) {
        if (it.kind !== "pdf") {
          it.eligible = false;
          it.reason = it.reason || "Chế độ này chỉ nhận tệp .pdf";
        }
      }
      if (offices.length > 0 && pdfs.length === 0) {
        switchSuggestion = { text: "Bạn vừa thả tệp Word/Excel — muốn chuyển sang PDF A4?", targetMode: "office2pdf", btnLabel: "Đổi sang Word/Excel → PDF" };
      } else if (imgs.length > 0 && pdfs.length === 0) {
        switchSuggestion = { text: "Bạn vừa thả ảnh — muốn chuyển sang PDF A4 / OCR?", targetMode: "ocr2pdf", btnLabel: "Đổi sang Scan / Ảnh → PDF" };
      }
    } else if (op === "ocr2pdf") {
      for (const it of inspected) {
        if (it.kind !== "image" && it.kind !== "pdf") {
          it.eligible = false;
          it.reason = it.reason || "Chế độ này nhận ảnh hoặc PDF scan";
        }
      }
      if (imgs.length > 1 && pdfs.length === 0 && state.imgMergeChoice) {
        op = "ocr_merge_img";
      } else if (offices.length > 0 && imgs.length === 0 && pdfs.length === 0) {
        switchSuggestion = { text: "Tệp Word/Excel không cần OCR — chuyển thẳng sang PDF A4?", targetMode: "office2pdf", btnLabel: "Đổi sang Word/Excel → PDF" };
      }
    } else if (op === "merge") {
      if (pdfs.length > 0 && imgs.length === 0) {
        op = "merge_pdf";
        for (const it of inspected) {
          if (it.kind !== "pdf") {
            it.eligible = false;
            it.reason = it.reason || "Đang ghép PDF — chỉ nhận tệp .pdf";
          }
        }
        if (pdfs.length < 2) error = "Cần chọn ít nhất 2 tệp PDF để gộp.";
      } else if (imgs.length > 0 && pdfs.length === 0) {
        op = "merge_img";
        for (const it of inspected) {
          if (it.kind !== "image") {
            it.eligible = false;
            it.reason = it.reason || "Đang ghép Ảnh — chỉ nhận tệp hình ảnh";
          }
        }
        if (imgs.length < 2) error = "Cần chọn ít nhất 2 ảnh để gộp (hoặc dùng tab Scan / Ảnh → PDF cho 1 ảnh).";
      } else if (pdfs.length > 0 && imgs.length > 0) {
        error = "Chế độ Ghép chỉ gộp PDF với PDF, hoặc Ảnh với Ảnh.";
      } else if (state.files.length > 0) {
        error = "Chế độ Ghép chỉ nhận tệp PDF hoặc hình ảnh.";
      }
    }

    const invalidItems = inspected.filter((x) => !x.eligible);
    if (!error && invalidItems.length > 0) {
      error = invalidItems[0].reason || "Có tệp không phù hợp với công cụ đang chọn.";
    }

    if (op === "office2pdf" && legacyOffices.length > 0 && state.serverHealthy && invalidItems.length === 0) {
      useServer = true;
    }

    const ocrOn = els.chkEnableOcr && els.chkEnableOcr.checked;
    const eligibleCount = inspected.filter((x) => x.eligible).length;
    const labelMap = {
      office2pdf: useServer
        ? `Word / Office → PDF (Máy chủ AutoSuite)`
        : `Chuyển ${eligibleCount} tệp Word/Excel → PDF chuẩn A4`,
      pdf2word:
        state.wordMode === "ocr_text"
          ? `PDF scan → Word (.docx) kèm OCR tiếng Việt`
          : state.wordMode === "visual"
            ? `PDF → Word (.docx) giữ nguyên bố cục ảnh/slide`
            : `PDF → Word (.docx) giữ văn bản & bảng biểu`,
      ocr2pdf: ocrOn
        ? `Scan / Ảnh → PDF A4 + OCR (${els.selectOcrLang.value})`
        : `Chuyển ${eligibleCount} tệp → PDF chuẩn A4`,
      ocr_merge_img: ocrOn
        ? `Gộp ${imgs.length} ảnh → 1 PDF A4 + OCR (${els.selectOcrLang.value})`
        : `Gộp ${imgs.length} ảnh → 1 PDF chuẩn A4`,
      merge_pdf: `Ghép ${pdfs.length} tệp PDF → 1 PDF`,
      merge_img: `Ghép ${imgs.length} ảnh → 1 PDF chuẩn A4`,
      compresspdf: `Nén tối ưu ${pdfs.length} tệp PDF`,
      splitpdf: `Tách / Xoay trang PDF`,
      pdf2img: `Xuất PDF → Ảnh (${state.imageFormat.toUpperCase()})`,
    };

    return {
      op,
      inspected,
      invalidCount: invalidItems.length,
      useServer,
      routeLabel: labelMap[op] || "Sẵn sàng xử lý",
      error: error || state.lastRunError,
      switchSuggestion,
      allowReorder: (op === "merge_pdf" || op === "merge_img" || op === "ocr_merge_img") && invalidItems.length === 0,
      showPdfRoute: state.mode === "auto" && pdfs.length > 0 && imgs.length === 0 && allOffices.length === 0,
      showWordMode: op === "pdf2word",
      showOcrControls:
        op === "ocr2pdf" || op === "ocr_merge_img" || (op === "pdf2word" && state.wordMode === "ocr_text"),
      showCompress: op === "compresspdf",
      showSplit: op === "splitpdf",
      showImgFmt: op === "pdf2img",
      showImgMerge: (state.mode === "ocr2pdf" || state.mode === "auto") && imgs.length > 1 && pdfs.length === 0,
      showMergedName: (op === "merge_pdf" || op === "merge_img" || op === "ocr_merge_img") && !error,
    };
  }

  function moveFile(from, to) {
    if (from < 0 || to < 0 || from >= state.files.length || to >= state.files.length || from === to) return;
    const [item] = state.files.splice(from, 1);
    state.files.splice(to, 0, item);
    renderStagedPanel();
  }

  function renderStagedPanel() {
    revokeStagedThumbUrls();
    if (!state.files.length) {
      els.stagedPanel.hidden = true;
      return;
    }
    els.stagedPanel.hidden = false;
    const route = computeRoute();
    const totalBytes = state.files.reduce((s, f) => s + (f.size || 0), 0);
    els.autoRouteChip.textContent = route.routeLabel;
    els.stagedTotalSize.textContent = `Tổng dung lượng: ${formatBytes(totalBytes)} (${state.files.length} tệp)`;

    els.btnRemoveInvalid.hidden = route.invalidCount === 0;
    if (route.invalidCount > 0) {
      els.btnRemoveInvalid.textContent = `Loại bỏ ${route.invalidCount} tệp lỗi`;
    }

    if (route.error) {
      els.validationBanner.textContent = route.error;
      els.validationBanner.hidden = false;
    } else {
      els.validationBanner.hidden = true;
    }

    if (route.switchSuggestion) {
      els.smartSwitchBanner.textContent = "";
      const span = document.createElement("span");
      span.textContent = route.switchSuggestion.text;
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "choice-pill active";
      btn.textContent = route.switchSuggestion.btnLabel;
      btn.onclick = () => setMode(route.switchSuggestion.targetMode);
      els.smartSwitchBanner.append(span, btn);
      els.smartSwitchBanner.hidden = false;
    } else {
      els.smartSwitchBanner.hidden = true;
    }

    els.optPdfRoute.hidden = !route.showPdfRoute;
    els.optWordMode.hidden = !route.showWordMode;
    els.optOcrControls.hidden = !route.showOcrControls;
    els.optCompressLevel.hidden = !route.showCompress;
    els.optSplitControls.hidden = !route.showSplit;
    els.optImgFormat.hidden = !route.showImgFmt;
    els.optImageMerge.hidden = !route.showImgMerge;
    els.optMergedNameWrap.hidden = !route.showMergedName;
    els.routeOptionsBar.hidden = !(
      route.showPdfRoute ||
      route.showWordMode ||
      route.showOcrControls ||
      route.showCompress ||
      route.showSplit ||
      route.showImgFmt ||
      route.showImgMerge ||
      route.showMergedName
    );
    els.reorderHint.hidden = !route.allowReorder || state.files.length < 2;

    els.stagedFileList.textContent = "";
    route.inspected.forEach((it, idx) => {
      const file = it.file;
      const li = document.createElement("li");
      li.className = `file-row${it.eligible ? "" : " invalid"}${route.allowReorder ? " draggable" : ""}`;
      if (route.allowReorder) {
        li.draggable = true;
        li.addEventListener("dragstart", () => {
          state.dragSrcIndex = idx;
          li.classList.add("dragging");
        });
        li.addEventListener("dragend", () => li.classList.remove("dragging"));
        li.addEventListener("dragover", (ev) => ev.preventDefault());
        li.addEventListener("drop", (ev) => {
          ev.preventDefault();
          if (state.dragSrcIndex !== -1 && state.dragSrcIndex !== idx) {
            moveFile(state.dragSrcIndex, idx);
          }
          state.dragSrcIndex = -1;
        });
      }

      const left = document.createElement("div");
      left.className = "file-row-left";

      const ext = getExt(file.name);
      if (it.kind === "image" && ext !== ".heic" && ext !== ".heif") {
        const url = URL.createObjectURL(file);
        state.objectUrls.push(url);
        const img = document.createElement("img");
        img.className = "file-thumb";
        img.src = url;
        img.alt = file.name;
        left.appendChild(img);
      } else {
        const badge = document.createElement("span");
        badge.className = "file-ext-mini";
        badge.textContent = (ext.slice(1) || "FILE").toUpperCase();
        left.appendChild(badge);
      }

      const nameEl = document.createElement("span");
      nameEl.className = "file-name-trunc";
      nameEl.textContent = it.eligible ? file.name : `${file.name} — ${it.reason}`;
      nameEl.title = nameEl.textContent;
      left.appendChild(nameEl);

      const right = document.createElement("div");
      right.className = "file-row-right";

      const sizeSpan = document.createElement("span");
      sizeSpan.textContent = formatBytes(file.size);
      right.appendChild(sizeSpan);

      if (route.allowReorder && state.files.length > 1) {
        const up = document.createElement("button");
        up.type = "button";
        up.className = "btn-reorder";
        up.textContent = "↑";
        up.title = "Di chuyển lên";
        up.disabled = idx === 0;
        up.onclick = () => moveFile(idx, idx - 1);
        const down = document.createElement("button");
        down.type = "button";
        down.className = "btn-reorder";
        down.textContent = "↓";
        down.title = "Di chuyển xuống";
        down.disabled = idx === state.files.length - 1;
        down.onclick = () => moveFile(idx, idx + 1);
        right.append(up, down);
      }

      const rm = document.createElement("button");
      rm.type = "button";
      rm.className = "btn-remove-file";
      rm.textContent = "×";
      rm.title = "Bỏ tệp này";
      rm.onclick = () => {
        state.lastRunError = "";
        state.files.splice(idx, 1);
        renderStagedPanel();
      };
      right.appendChild(rm);

      li.append(left, right);
      els.stagedFileList.appendChild(li);
    });

    els.btnStartConvert.disabled = Boolean(route.error) || route.invalidCount > 0 || state.files.length === 0;
  }

  function addFiles(fileList) {
    const incoming = Array.from(fileList || []);
    if (!incoming.length) return;
    state.lastRunError = "";
    for (const f of incoming) {
      if (state.files.length >= 25) {
        showToast("Tối đa 25 tệp trong một lượt xử lý.");
        break;
      }
      state.files.push(f);
    }
    renderStagedPanel();
    if (els.chkAutostart.checked && !els.btnStartConvert.disabled) {
      startProcessing();
    }
  }

  function updateProgress(pct, headline, subtext, counterText) {
    const clamped = Math.max(3, Math.min(100, Math.round(pct)));
    els.progressPct.textContent = `${clamped}%`;
    els.progressFill.style.transform = `scaleX(${clamped / 100})`;
    els.progressOuter.setAttribute("aria-valuenow", String(clamped));
    if (headline) els.progressHeadline.textContent = headline;
    if (subtext) els.progressSub.textContent = subtext;
    if (counterText && els.progressCounter) els.progressCounter.textContent = counterText;
  }

  function parsePageRanges(spec, totalPages) {
    if (!totalPages || totalPages < 1) {
      throw new Error("Tệp PDF không có trang nào hợp lệ.");
    }
    const clean = (spec || "").trim();
    if (!clean) return Array.from({ length: totalPages }, (_, i) => i);
    const indices = [];
    for (const rawPart of clean.split(",")) {
      const part = rawPart.trim();
      if (!part) continue;
      if (part.includes("-")) {
        const [aRaw, bRaw] = part.split("-").map((x) => parseInt(x.trim(), 10));
        if (Number.isNaN(aRaw) || Number.isNaN(bRaw)) continue;
        const a = Math.max(1, Math.min(totalPages, aRaw));
        const b = Math.max(1, Math.min(totalPages, bRaw));
        const step = a <= b ? 1 : -1;
        for (let p = a; step > 0 ? p <= b : p >= b; p += step) {
          indices.push(p - 1);
          if (indices.length > 2000) break;
        }
      } else {
        const p = parseInt(part, 10);
        if (!Number.isNaN(p) && p >= 1 && p <= totalPages) indices.push(p - 1);
      }
    }
    if (!indices.length) {
      throw new Error(`Khoảng trang "${clean}" không hợp lệ (tệp có ${totalPages} trang).`);
    }
    return indices;
  }

  async function loadPdfLibStrict(PDFDocument, arrayBuffer, filename) {
    let doc;
    try {
      doc = await PDFDocument.load(arrayBuffer, { ignoreEncryption: true });
    } catch (_) {
      throw new Error(`Không thể đọc tệp PDF "${filename}" (tệp có thể bị hỏng hoặc đặt mật khẩu).`);
    }
    if (doc.isEncrypted) {
      throw new Error(`Tệp "${filename}" đang được đặt mật khẩu bảo vệ. Hãy mở khóa PDF trước khi xử lý.`);
    }
    if (doc.getPageCount() < 1) {
      throw new Error(`Tệp "${filename}" không có trang nào.`);
    }
    return doc;
  }

  async function openPdfJsStrict(pdfjsLib, arrayBuffer, filename) {
    try {
      const pdf = await pdfjsLib.getDocument({ data: new Uint8Array(arrayBuffer) }).promise;
      if (!pdf.numPages || pdf.numPages < 1) {
        await pdf.destroy();
        throw new Error(`Tệp "${filename}" không có trang nào.`);
      }
      return pdf;
    } catch (err) {
      if (err && (err.name === "PasswordException" || /password/i.test(String(err.message || "")))) {
        throw new Error(`Tệp "${filename}" đang có mật khẩu bảo vệ. Hãy mở khóa PDF trước khi xử lý.`);
      }
      throw err;
    }
  }

  async function canvasToBlobSafe(canvas, mime = "image/jpeg", quality = 0.9) {
    let target = canvas;
    if (target.width * target.height > MAX_CANVAS_PIXELS) {
      const factor = Math.sqrt(MAX_CANVAS_PIXELS / (target.width * target.height));
      const resized = document.createElement("canvas");
      resized.width = Math.max(1, Math.floor(target.width * factor));
      resized.height = Math.max(1, Math.floor(target.height * factor));
      resized.getContext("2d").drawImage(target, 0, 0, resized.width, resized.height);
      target = resized;
    }
    const blob = await new Promise((res) => target.toBlob(res, mime, quality));
    if (!blob) throw new Error("Trình duyệt không đủ bộ nhớ để kết xuất ảnh trang này.");
    return blob;
  }

  async function canvasToJpegBytes(canvas, quality = 0.9) {
    const blob = await canvasToBlobSafe(canvas, "image/jpeg", quality);
    return new Uint8Array(await blob.arrayBuffer());
  }

  async function normalizeImageBlob(file) {
    const ext = getExt(file.name);
    if (ext === ".heic" || ext === ".heif") {
      updateProgress(12, `Đang giải mã ảnh iPhone HEIC (${file.name})…`, "Chuyển sang định dạng chuẩn A4");
      const heic2any = await ensureHeic2Any();
      const converted = await heic2any({ blob: file, toType: "image/jpeg", quality: 0.9 });
      return Array.isArray(converted) ? converted[0] : converted;
    }
    return file;
  }

  async function imageFileToCanvas(file, maxDim = 2200) {
    const blob = await normalizeImageBlob(file);
    const url = URL.createObjectURL(blob);
    try {
      const img = await new Promise((resolve, reject) => {
        const i = new Image();
        i.onload = () => resolve(i);
        i.onerror = () => reject(new Error(`Không đọc được ảnh ${file.name}`));
        i.src = url;
      });
      const w = img.naturalWidth || img.width;
      const h = img.naturalHeight || img.height;
      const scale = Math.min(1, maxDim / Math.max(w, h));
      const cw = Math.max(1, Math.round(w * scale));
      const ch = Math.max(1, Math.round(h * scale));
      const canvas = document.createElement("canvas");
      canvas.width = cw;
      canvas.height = ch;
      const ctx = canvas.getContext("2d");
      ctx.fillStyle = "#ffffff";
      ctx.fillRect(0, 0, cw, ch);
      ctx.drawImage(img, 0, 0, cw, ch);
      return canvas;
    } finally {
      URL.revokeObjectURL(url);
    }
  }

  async function renderPdfPageToCanvas(page, scale = 1.8) {
    const baseVp = page.getViewport({ scale: 1.0 });
    let safeScale = scale;
    const estPixels = baseVp.width * safeScale * baseVp.height * safeScale;
    if (estPixels > MAX_CANVAS_PIXELS) {
      safeScale = Math.max(0.5, Math.sqrt(MAX_CANVAS_PIXELS / Math.max(1, baseVp.width * baseVp.height)));
    }
    const vp = page.getViewport({ scale: safeScale });
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(vp.width));
    canvas.height = Math.max(1, Math.round(vp.height));
    const ctx = canvas.getContext("2d");
    ctx.fillStyle = "#ffffff";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    await page.render({ canvasContext: ctx, viewport: vp }).promise;
    return canvas;
  }

  function safeWinAnsi(str) {
    return foldAscii(str).replace(/[^\x20-\x7E]/g, " ");
  }

  async function drawCanvasOnA4Page(pdfDoc, canvas, ocrText = "", unicodeFont = null) {
    const bytes = await canvasToJpegBytes(canvas, 0.9);
    const embedded = await pdfDoc.embedJpg(bytes);
    const width = canvas.width;
    const height = canvas.height;
    const landscape = width > height * 1.05;
    const pageW = landscape ? A4_H : A4_W;
    const pageH = landscape ? A4_W : A4_H;
    const margin = 16;
    const availW = pageW - margin * 2;
    const availH = pageH - margin * 2;
    const ratio = Math.min(availW / width, availH / height);
    const drawW = width * ratio;
    const drawH = height * ratio;
    const page = pdfDoc.addPage([pageW, pageH]);
    page.drawImage(embedded, {
      x: (pageW - drawW) / 2,
      y: (pageH - drawH) / 2,
      width: drawW,
      height: drawH,
    });

    if (ocrText && ocrText.trim()) {
      const lines = ocrText
        .split(/\r?\n/)
        .map((l) => l.trim())
        .filter(Boolean)
        .slice(0, 140);
      if (lines.length) {
        const stepY = Math.max(6, Math.min(16, (pageH - 40) / lines.length));
        for (let idx = 0; idx < lines.length; idx++) {
          const rawLine = lines[idx].slice(0, 200);
          const yPos = Math.max(14, pageH - 26 - idx * stepY);
          try {
            page.drawText(unicodeFont ? rawLine : safeWinAnsi(rawLine), {
              x: 24,
              y: yPos,
              size: 7.5,
              font: unicodeFont || undefined,
              opacity: 0.001,
            });
          } catch (_) {
            try {
              page.drawText(safeWinAnsi(rawLine), { x: 24, y: yPos, size: 7.5, opacity: 0.001 });
            } catch (_) {}
          }
        }
      }
    }
  }

  // Reusable Tesseract.js Worker per job (prevents WASM thrashing + supports instant cancellation)
  async function createReusableOcrWorker(lang, onStatus) {
    const Tesseract = await ensureTesseract();
    const worker = await Tesseract.createWorker(lang || "vie+eng", 1, {
      logger: (m) => {
        if (!m || !onStatus) return;
        const st = String(m.status || "");
        const prog = typeof m.progress === "number" ? m.progress : 0;
        onStatus(st, prog);
      },
    });
    state.activeOcrWorker = worker;
    return worker;
  }

  function mapTesseractPhaseVi(status) {
    if (/loading tesseract|initializing tesseract/i.test(status)) {
      return "Đang nạp bộ máy OCR WebAssembly…";
    }
    if (/loading language|initializing api/i.test(status)) {
      return "Đang tải gói ngôn ngữ OCR lần đầu (~15–20 MB — lần sau chạy tức thì)…";
    }
    if (/recognizing/i.test(status)) {
      return "Đang nhận diện văn bản OCR";
    }
    return "Đang xử lý OCR…";
  }

  function stripRtfBasic(raw) {
    return raw
      .replace(/\\par[d]?/g, "\n")
      .replace(/\\'([0-9a-fA-F]{2})/g, (_, h) => String.fromCharCode(parseInt(h, 16)))
      .replace(/\\u(-?\d+)\??/g, (_, code) => {
        const n = parseInt(code, 10);
        return String.fromCharCode(n < 0 ? n + 65536 : n);
      })
      .replace(/\\[a-z]+-?\d* ?/gi, "")
      .replace(/[{}]/g, "")
      .replace(/\n{3,}/g, "\n\n")
      .trim();
  }

  // Safe, XSS-sanitized HTML -> Multi-Page A4 PDF with top/bottom margins on EVERY page
  async function renderHtmlToA4PdfBytes(rawHtml, opts = {}) {
    const html2canvas = await ensureHtml2Canvas();
    const { PDFDocument } = await ensurePdfLib();

    const landscape = Boolean(opts.landscape);
    const pagePxW = landscape ? 1123 : 794;
    const pagePxH = landscape ? 794 : 1123;
    const padX = 48;
    const padY = 44;
    const innerH = pagePxH - padY * 2;

    const host = document.createElement("div");
    host.style.position = "fixed";
    host.style.left = "-99999px";
    host.style.top = "0";
    host.style.width = `${pagePxW}px`;
    host.style.background = "#ffffff";
    host.style.color = "#0f172a";
    host.style.padding = `0 ${padX}px`;
    host.style.boxSizing = "border-box";
    host.style.fontFamily = "'Segoe UI', 'Helvetica Neue', Arial, sans-serif";
    host.style.fontSize = "14px";
    host.style.lineHeight = "1.6";

    const styleEl = document.createElement("style");
    styleEl.textContent = `
      .as-render-root h1 { font-size: 21px; margin: 0 0 10px; color: #0f172a; }
      .as-render-root h2 { font-size: 17px; margin: 14px 0 8px; color: #1e293b; }
      .as-render-root h3 { font-size: 15px; margin: 12px 0 6px; color: #334155; }
      .as-render-root p { margin: 0 0 8px; word-break: break-word; }
      .as-render-root ul, .as-render-root ol { margin: 0 0 10px 22px; padding: 0; }
      .as-render-root table { width: 100%; border-collapse: collapse; margin: 10px 0; font-size: 12px; table-layout: auto; }
      .as-render-root th, .as-render-root td { border: 1px solid #cbd5e1; padding: 5px 7px; text-align: left; vertical-align: top; word-break: break-word; }
      .as-render-root th { background: #f1f5f9; font-weight: 700; }
      .as-render-root img { max-width: 100%; height: auto; display: block; margin: 8px 0; }
      .as-sheet-title { font-size: 15px; font-weight: 700; color: #1d4ed8; margin: 14px 0 6px; padding-bottom: 4px; border-bottom: 1.5px solid #bfdbfe; }
    `;
    const root = document.createElement("div");
    root.className = "as-render-root";
    root.appendChild(sanitizeHtmlToFragment(rawHtml));
    host.append(styleEl, root);
    document.body.appendChild(host);

    try {
      if (document.fonts && document.fonts.ready) {
        try { await document.fonts.ready; } catch (_) {}
      }

      const contentHeight = Math.max(100, host.scrollHeight);
      // Cap html2canvas scale to stay safely within browser canvas pixel limits
      let renderScale = 2;
      if (pagePxW * renderScale * contentHeight * renderScale > MAX_CANVAS_PIXELS) {
        renderScale = Math.max(1, Math.min(1.5, Math.sqrt(MAX_CANVAS_PIXELS / (pagePxW * contentHeight))));
      }

      // Compute clean vertical break points avoiding mid-line/mid-row cuts where possible
      const hostRect = host.getBoundingClientRect();
      const blocks = Array.from(root.querySelectorAll("p, h1, h2, h3, h4, li, tr, .as-sheet-title, img"))
        .map((el) => {
          const r = el.getBoundingClientRect();
          return { top: r.top - hostRect.top, bottom: r.bottom - hostRect.top };
        })
        .filter((b) => b.bottom > b.top);

      const pageRanges = [];
      let curTop = 0;
      while (curTop < contentHeight - 4) {
        let nextEnd = Math.min(contentHeight, curTop + innerH);
        if (nextEnd < contentHeight) {
          const crossing = blocks.find((b) => b.top < nextEnd && b.bottom > nextEnd && b.top > curTop + 40);
          if (crossing) nextEnd = crossing.top;
        }
        if (nextEnd <= curTop + 10) nextEnd = Math.min(contentHeight, curTop + innerH);
        pageRanges.push({ top: curTop, height: nextEnd - curTop });
        curTop = nextEnd;
        if (pageRanges.length >= 60) break;
      }

      const pdfDoc = await PDFDocument.create();
      const pageW = landscape ? A4_H : A4_W;
      const pageH = landscape ? A4_W : A4_H;

      // Render each page slice cleanly with html2canvas window y/height (avoids huge single-canvas crash!)
      for (let i = 0; i < pageRanges.length; i++) {
        if (state.cancelled) throw new Error("CANCELLED");
        const seg = pageRanges[i];
        const segCanvas = await html2canvas(host, {
          scale: renderScale,
          y: seg.top,
          height: Math.ceil(seg.height),
          width: pagePxW,
          windowWidth: pagePxW,
          backgroundColor: "#ffffff",
          useCORS: true,
          logging: false,
        });

        // Compose onto full A4 page canvas with top/bottom margins
        const pageCanvas = document.createElement("canvas");
        pageCanvas.width = Math.round(pagePxW * renderScale);
        pageCanvas.height = Math.round(pagePxH * renderScale);
        const pctx = pageCanvas.getContext("2d");
        pctx.fillStyle = "#ffffff";
        pctx.fillRect(0, 0, pageCanvas.width, pageCanvas.height);
        const dy = Math.round(padY * renderScale);
        pctx.drawImage(segCanvas, 0, dy);

        const jpgBytes = await canvasToJpegBytes(pageCanvas, 0.92);
        const jpg = await pdfDoc.embedJpg(jpgBytes);
        const pg = pdfDoc.addPage([pageW, pageH]);
        pg.drawImage(jpg, { x: 0, y: 0, width: pageW, height: pageH });
      }

      // Split plain text across pages proportionally for accurate Q&A citations
      const plainText = (root.innerText || root.textContent || "").trim();
      const pagesText = [];
      if (plainText) {
        const chunkLen = Math.max(1200, Math.ceil(plainText.length / Math.max(1, pageRanges.length)));
        for (let p = 0; p < pageRanges.length; p++) {
          const slice = plainText.slice(p * chunkLen, (p + 1) * chunkLen).trim();
          if (slice) pagesText.push({ pageNum: p + 1, text: slice });
        }
      }

      const bytes = await pdfDoc.save({ useObjectStreams: true });
      return { bytes, pageCount: pdfDoc.getPageCount(), pagesText };
    } finally {
      host.remove();
    }
  }

  // Engine 1: Word (.docx), Excel (.xlsx/.xls/.csv), TXT, RTF -> PDF
  async function officeToPdfClient() {
    const results = [];
    for (let i = 0; i < state.files.length; i++) {
      if (state.cancelled) throw new Error("CANCELLED");
      const f = state.files[i];
      const ext = getExt(f.name);
      updateProgress(
        10 + (i / state.files.length) * 80,
        `Đang chuyển ${f.name} sang PDF…`,
        "Giữ font tiếng Việt & bảng biểu chuẩn A4",
        `Tệp ${i + 1}/${state.files.length}`
      );

      let html = "";
      let landscape = false;
      if (ext === ".docx") {
        const mammoth = await ensureMammoth();
        const res = await mammoth.convertToHtml({ arrayBuffer: await f.arrayBuffer() });
        html = res.value || "<p>(Tài liệu Word trống)</p>";
      } else if (ext === ".xlsx" || ext === ".xls" || ext === ".csv") {
        const XLSX = await ensureXlsx();
        const wb =
          ext === ".csv"
            ? XLSX.read(await f.text(), { type: "string" })
            : XLSX.read(await f.arrayBuffer(), { type: "array" });
        const parts = [];
        let maxCols = 0;
        for (const sheetName of wb.SheetNames) {
          const ws = wb.Sheets[sheetName];
          const ref = ws["!ref"];
          if (ref) {
            const range = XLSX.utils.decode_range(ref);
            maxCols = Math.max(maxCols, range.e.c - range.s.c + 1);
          }
          const tblHtml = XLSX.utils.sheet_to_html(ws, { editable: false });
          const bodyMatch = tblHtml.match(/<table[\s\S]*<\/table>/i);
          parts.push(`<div class="as-sheet-title">${escapeXml(sheetName)}</div>`);
          parts.push(bodyMatch ? bodyMatch[0] : "<p>(Trang tính trống)</p>");
        }
        landscape = maxCols >= 7;
        html = parts.join("\n");
      } else {
        let txt = await f.text();
        if (ext === ".rtf") txt = stripRtfBasic(txt);
        html = txt
          .split(/\r?\n/)
          .map((line) => `<p>${escapeXml(line) || "&nbsp;"}</p>`)
          .join("");
      }

      const { bytes, pageCount, pagesText } = await renderHtmlToA4PdfBytes(html, { landscape });
      results.push({
        id: `out-${i}`,
        name: `${cleanStem(stripExt(f.name))}.pdf`,
        ext: ".pdf",
        kind: "pdf",
        blob: new Blob([bytes], { type: "application/pdf" }),
        pages: pageCount,
        detail: landscape ? `${pageCount} trang A4 ngang` : `${pageCount} trang A4 chuẩn`,
        preExtractedPages: pagesText,
      });
    }
    return deduplicateNames(results);
  }

  // Engine 2: PDF -> Word (.docx)
  function extractStructuredBlocksFromPdfText(textItems) {
    const rows = [];
    for (const item of textItems) {
      const str = (item.str || "").replace(/\s+/g, " ").trim();
      if (!str) continue;
      const x = item.transform ? item.transform[4] : 0;
      const y = item.transform ? item.transform[5] : 0;
      const fontSize = item.transform ? Math.max(Math.abs(item.transform[0]), Math.abs(item.transform[3])) : 11;
      const width = item.width || str.length * fontSize * 0.45;
      let target = rows.find((r) => Math.abs(r.y - y) <= Math.max(4, fontSize * 0.45));
      if (!target) {
        target = { y, fontSize, items: [] };
        rows.push(target);
      }
      target.items.push({ x, width, str, fontSize });
      target.fontSize = Math.max(target.fontSize, fontSize);
    }

    rows.sort((a, b) => b.y - a.y);

    const parsedRows = rows.map((row) => {
      row.items.sort((a, b) => a.x - b.x);
      const cells = [];
      let cur = "";
      let prevEnd = null;
      for (const it of row.items) {
        if (prevEnd !== null && it.x - prevEnd > 24) {
          cells.push(cur.trim());
          cur = it.str;
        } else {
          cur = cur ? `${cur} ${it.str}` : it.str;
        }
        prevEnd = it.x + it.width;
      }
      if (cur.trim()) cells.push(cur.trim());
      return { cells, fontSize: row.fontSize, fullText: cells.join("  ") };
    });

    const blocks = [];
    let tableBuf = [];
    let tableCount = 0;

    const flushTable = () => {
      if (tableBuf.length >= 2) {
        blocks.push({ type: "table", rows: tableBuf });
        tableCount += 1;
      } else {
        for (const r of tableBuf) {
          blocks.push({ type: "paragraph", text: r.join("   ") });
        }
      }
      tableBuf = [];
    };

    for (const r of parsedRows) {
      if (r.cells.length >= 2 && r.cells.length <= 8) {
        tableBuf.push(r.cells);
      } else {
        flushTable();
        const isHeading = r.fontSize >= 14.5 && r.fullText.length < 160;
        blocks.push({
          type: "paragraph",
          text: r.fullText,
          bold: isHeading,
          fontSizeHalfPt: isHeading ? 28 : 22,
          spaceAfter: isHeading ? 160 : 100,
        });
      }
    }
    flushTable();

    const plainText = parsedRows.map((r) => r.cells.join(" | ")).join("\n");
    return { blocks, tableCount, plainText };
  }

  async function pdfToWordClient() {
    const pdfjsLib = await ensurePdfJs();
    const results = [];
    const ocrLang = (els.selectOcrLang && els.selectOcrLang.value) || "vie+eng";
    let ocrWorker = null;
    let ocrPhaseCtx = { base: 10, span: 80, label: "" };

    try {
      if (state.wordMode === "ocr_text") {
        updateProgress(8, "Đang nạp bộ OCR tiếng Việt…", "Lần đầu tải gói ngôn ngữ ~15–20 MB (lần sau chạy ngay).");
        ocrWorker = await createReusableOcrWorker(ocrLang, (status, prog) => {
          const viPhase = mapTesseractPhaseVi(status);
          if (/recognizing/i.test(status)) {
            updateProgress(
              ocrPhaseCtx.base + prog * ocrPhaseCtx.span,
              `${ocrPhaseCtx.label} (${Math.round(prog * 100)}%)…`,
              `Ngôn ngữ OCR: ${ocrLang}`
            );
          } else {
            updateProgress(Math.max(8, ocrPhaseCtx.base * 0.5), viPhase, `Ngôn ngữ OCR: ${ocrLang}`);
          }
        });
      }

      for (let i = 0; i < state.files.length; i++) {
        if (state.cancelled) throw new Error("CANCELLED");
        const f = state.files[i];
        const fileSliceStart = 10 + (i / state.files.length) * 84;
        const fileSliceSpan = 84 / state.files.length;

        const pdf = await openPdfJsStrict(pdfjsLib, await f.arrayBuffer(), f.name);
        try {
          const totalPages = pdf.numPages;
          const allBlocks = [];
          const pagesText = [];
          let totalTables = 0;
          let visualPages = 0;

          for (let p = 1; p <= totalPages; p++) {
            if (state.cancelled) throw new Error("CANCELLED");
            if (p > 1) allBlocks.push({ type: "pagebreak" });

            const page = await pdf.getPage(p);
            const pageBase = fileSliceStart + ((p - 1) / totalPages) * fileSliceSpan;
            const pageSpan = fileSliceSpan / totalPages;
            try {
              if (state.wordMode === "visual") {
                updateProgress(pageBase, `Đang xuất bố cục trang ${p}/${totalPages} sang Word…`, f.name, `Tệp ${i + 1}/${state.files.length}`);
                const canvas = await renderPdfPageToCanvas(page, 1.8);
                const bytes = await canvasToJpegBytes(canvas, 0.9);
                allBlocks.push({ type: "image", bytes, width: canvas.width, height: canvas.height });
                visualPages += 1;
                const tc = await page.getTextContent();
                const t = tc.items.map((x) => x.str || "").join(" ").trim();
                if (t) pagesText.push({ pageNum: p, text: t });
              } else if (state.wordMode === "ocr_text") {
                ocrPhaseCtx = {
                  base: pageBase,
                  span: pageSpan,
                  label: `Đang OCR trang ${p}/${totalPages} (${f.name})`,
                };
                updateProgress(pageBase, `${ocrPhaseCtx.label}…`, `Ngôn ngữ OCR: ${ocrLang}`, `Tệp ${i + 1}/${state.files.length}`);
                const canvas = await renderPdfPageToCanvas(page, 2.0);
                const res = await ocrWorker.recognize(canvas);
                const ocrTxt = (res && res.data && res.data.text ? res.data.text : "").trim();
                if (ocrTxt) {
                  pagesText.push({ pageNum: p, text: ocrTxt });
                  for (const line of ocrTxt.split(/\r?\n/)) {
                    const clean = line.trim();
                    if (clean) allBlocks.push({ type: "paragraph", text: clean });
                  }
                } else {
                  const bytes = await canvasToJpegBytes(canvas, 0.88);
                  allBlocks.push({ type: "image", bytes, width: canvas.width, height: canvas.height });
                  visualPages += 1;
                }
              } else {
                updateProgress(pageBase, `Đang phân tích văn bản & bảng biểu trang ${p}/${totalPages}…`, f.name, `Tệp ${i + 1}/${state.files.length}`);
                const tc = await page.getTextContent();
                const { blocks, tableCount, plainText } = extractStructuredBlocksFromPdfText(tc.items);
                if (plainText.replace(/\s+/g, "").length < 18) {
                  const canvas = await renderPdfPageToCanvas(page, 1.8);
                  const bytes = await canvasToJpegBytes(canvas, 0.9);
                  allBlocks.push({ type: "image", bytes, width: canvas.width, height: canvas.height });
                  visualPages += 1;
                } else {
                  allBlocks.push(...blocks);
                  totalTables += tableCount;
                  pagesText.push({ pageNum: p, text: plainText });
                }
              }
            } finally {
              try { page.cleanup(); } catch (_) {}
            }
          }

          const docxBlob = await buildDocxBlob(allBlocks);
          const isVisualOnly = visualPages === totalPages;
          const detail =
            state.wordMode === "ocr_text"
              ? `${totalPages} trang · Đã OCR (${ocrLang})`
              : state.wordMode === "visual"
                ? `${totalPages} trang · Giữ nguyên bố cục ảnh`
                : totalTables > 0
                  ? `${totalPages} trang · Giữ ${totalTables} bảng biểu`
                  : isVisualOnly
                    ? `${totalPages} trang · Giữ bố cục slide/ảnh`
                    : `${totalPages} trang văn bản chuẩn`;

          results.push({
            id: `out-${i}`,
            name: `${cleanStem(stripExt(f.name))}.docx`,
            ext: ".docx",
            kind: "docx",
            blob: docxBlob,
            pages: totalPages,
            detail,
            isVisualOnly,
            preExtractedPages: pagesText,
            previewBlocks: allBlocks,
          });
        } finally {
          await pdf.destroy();
        }
      }
      return deduplicateNames(results);
    } finally {
      if (ocrWorker) {
        state.activeOcrWorker = null;
        try { await ocrWorker.terminate(); } catch (_) {}
      }
    }
  }

  // Engine 3: Scan / Images / Scanned PDF -> A4 PDF (with reusable Tesseract.js OCR worker)
  async function ocrOrImagesToPdfClient(mergeImages, forceNoOcr = false) {
    const { PDFDocument } = await ensurePdfLib();
    const enableOcr = !forceNoOcr && Boolean(els.chkEnableOcr && els.chkEnableOcr.checked);
    const ocrLang = (els.selectOcrLang && els.selectOcrLang.value) || "vie+eng";
    const results = [];

    let fontkitBundle = { fontkit: null, fontBytes: null };
    let ocrWorker = null;
    let ocrPhaseCtx = { base: 12, span: 80, label: "Đang OCR" };
    let unicodeFontWarning = false;

    try {
      if (enableOcr) {
        updateProgress(8, "Đang chuẩn bị bộ OCR tiếng Việt & font Unicode…", "Lần đầu tải ~15–20 MB (lần sau chạy tức thì từ bộ nhớ đệm).");
        fontkitBundle = await ensureFontkitAndRoboto();
        if (!fontkitBundle.fontkit || !fontkitBundle.fontBytes) {
          unicodeFontWarning = true;
        }
        ocrWorker = await createReusableOcrWorker(ocrLang, (status, prog) => {
          const viPhase = mapTesseractPhaseVi(status);
          if (/recognizing/i.test(status)) {
            updateProgress(
              ocrPhaseCtx.base + prog * ocrPhaseCtx.span,
              `${ocrPhaseCtx.label} (${Math.round(prog * 100)}%)…`,
              `Ngôn ngữ OCR: ${ocrLang}`
            );
          } else {
            updateProgress(Math.max(8, ocrPhaseCtx.base * 0.5), viPhase, "Lần sau sẽ chạy ngay từ bộ nhớ đệm trình duyệt.");
          }
        });
      }

      async function embedUnicodeFont(pdfDoc) {
        if (fontkitBundle.fontkit && fontkitBundle.fontBytes) {
          try {
            pdfDoc.registerFontkit(fontkitBundle.fontkit);
            return await pdfDoc.embedFont(fontkitBundle.fontBytes, { subset: true });
          } catch (_) {
            unicodeFontWarning = true;
          }
        }
        return null;
      }

      if (mergeImages) {
        const pdfDoc = await PDFDocument.create();
        const unicodeFont = enableOcr ? await embedUnicodeFont(pdfDoc) : null;
        const pagesText = [];

        for (let i = 0; i < state.files.length; i++) {
          if (state.cancelled) throw new Error("CANCELLED");
          const f = state.files[i];
          const basePct = 14 + (i / state.files.length) * 80;
          const spanPct = 80 / state.files.length;
          updateProgress(basePct, `Đang xử lý ảnh ${i + 1}/${state.files.length}…`, f.name, `Ảnh ${i + 1}/${state.files.length}`);
          const canvas = await imageFileToCanvas(f);
          let ocrText = "";
          if (enableOcr && ocrWorker) {
            ocrPhaseCtx = { base: basePct, span: spanPct, label: `Đang OCR ảnh ${i + 1}/${state.files.length}` };
            const res = await ocrWorker.recognize(canvas);
            ocrText = (res && res.data && res.data.text ? res.data.text : "").trim();
            if (ocrText) pagesText.push({ pageNum: i + 1, text: ocrText });
          }
          await drawCanvasOnA4Page(pdfDoc, canvas, ocrText, unicodeFont);
        }

        const bytes = await pdfDoc.save({ useObjectStreams: true });
        const rawName = cleanStem(stripExt(els.inputMergedName.value || "Anh-gop-A4.pdf"));
        results.push({
          id: "out-0",
          name: `${rawName}.pdf`,
          ext: ".pdf",
          kind: "pdf",
          blob: new Blob([bytes], { type: "application/pdf" }),
          pages: state.files.length,
          detail: enableOcr
            ? `${state.files.length} trang A4 · Có lớp chữ OCR (${ocrLang})`
            : `${state.files.length} ảnh chuẩn khổ A4`,
          preExtractedPages: pagesText,
        });
        if (unicodeFontWarning) showToast("Không tải được font Unicode — vẫn giữ đầy đủ chữ OCR để sao chép và hỏi đáp.");
        return results;
      }

      for (let i = 0; i < state.files.length; i++) {
        if (state.cancelled) throw new Error("CANCELLED");
        const f = state.files[i];
        const kind = fileKind(f);
        const fileBase = 14 + (i / state.files.length) * 80;
        const fileSpan = 80 / state.files.length;
        const pdfDoc = await PDFDocument.create();
        const unicodeFont = enableOcr ? await embedUnicodeFont(pdfDoc) : null;
        const pagesText = [];

        if (kind === "pdf") {
          const pdfjsLib = await ensurePdfJs();
          const srcPdf = await openPdfJsStrict(pdfjsLib, await f.arrayBuffer(), f.name);
          try {
            for (let p = 1; p <= srcPdf.numPages; p++) {
              if (state.cancelled) throw new Error("CANCELLED");
              const pBase = fileBase + ((p - 1) / srcPdf.numPages) * fileSpan;
              const pSpan = fileSpan / srcPdf.numPages;
              const page = await srcPdf.getPage(p);
              try {
                const canvas = await renderPdfPageToCanvas(page, 2.0);
                let ocrText = "";
                if (enableOcr && ocrWorker) {
                  ocrPhaseCtx = { base: pBase, span: pSpan, label: `Đang OCR trang ${p}/${srcPdf.numPages}` };
                  updateProgress(pBase, `${ocrPhaseCtx.label}…`, f.name, `Tệp ${i + 1}/${state.files.length}`);
                  const res = await ocrWorker.recognize(canvas);
                  ocrText = (res && res.data && res.data.text ? res.data.text : "").trim();
                  if (ocrText) pagesText.push({ pageNum: p, text: ocrText });
                }
                await drawCanvasOnA4Page(pdfDoc, canvas, ocrText, unicodeFont);
              } finally {
                try { page.cleanup(); } catch (_) {}
              }
            }
          } finally {
            await srcPdf.destroy();
          }
        } else {
          updateProgress(fileBase, `Đang xử lý ${f.name}…`, enableOcr ? `Chuẩn A4 + OCR (${ocrLang})` : "Chuẩn khổ A4", `Tệp ${i + 1}/${state.files.length}`);
          const canvas = await imageFileToCanvas(f);
          let ocrText = "";
          if (enableOcr && ocrWorker) {
            ocrPhaseCtx = { base: fileBase, span: fileSpan, label: `Đang OCR ${f.name}` };
            const res = await ocrWorker.recognize(canvas);
            ocrText = (res && res.data && res.data.text ? res.data.text : "").trim();
            if (ocrText) pagesText.push({ pageNum: 1, text: ocrText });
          }
          await drawCanvasOnA4Page(pdfDoc, canvas, ocrText, unicodeFont);
        }

        const bytes = await pdfDoc.save({ useObjectStreams: true });
        results.push({
          id: `out-${i}`,
          name: `${cleanStem(stripExt(f.name))}${enableOcr ? "-ocr" : ""}.pdf`,
          ext: ".pdf",
          kind: "pdf",
          blob: new Blob([bytes], { type: "application/pdf" }),
          pages: pdfDoc.getPageCount(),
          detail: enableOcr
            ? `${pdfDoc.getPageCount()} trang A4 · Có OCR (${ocrLang})`
            : `${pdfDoc.getPageCount()} trang chuẩn A4`,
          preExtractedPages: pagesText,
        });
      }
      if (unicodeFontWarning) showToast("Không tải được font Unicode — vẫn giữ đầy đủ chữ OCR để sao chép và hỏi đáp.");
      return deduplicateNames(results);
    } finally {
      if (ocrWorker) {
        state.activeOcrWorker = null;
        try { await ocrWorker.terminate(); } catch (_) {}
      }
    }
  }

  async function runBrowserEngine(route) {
    const { op } = route;
    if (op === "office2pdf") return officeToPdfClient();
    if (op === "pdf2word") return pdfToWordClient();
    if (op === "ocr2pdf") return ocrOrImagesToPdfClient(false, false);
    if (op === "ocr_merge_img") return ocrOrImagesToPdfClient(true, false);
    if (op === "merge_img") return ocrOrImagesToPdfClient(true, true);

    const results = [];

    if (op === "merge_pdf") {
      updateProgress(12, "Đang nạp bộ ghép PDF…", "Xử lý trực tiếp trên trình duyệt.");
      const { PDFDocument } = await ensurePdfLib();
      const merged = await PDFDocument.create();
      let totalPages = 0;
      for (let i = 0; i < state.files.length; i++) {
        if (state.cancelled) throw new Error("CANCELLED");
        const f = state.files[i];
        updateProgress(15 + (i / state.files.length) * 75, `Đang ghép ${f.name}…`, "Giữ nguyên chất lượng gốc", `Tệp ${i + 1}/${state.files.length}`);
        const src = await loadPdfLibStrict(PDFDocument, await f.arrayBuffer(), f.name);
        const copied = await merged.copyPages(src, src.getPageIndices());
        copied.forEach((p) => merged.addPage(p));
        totalPages += copied.length;
      }
      const outBytes = await merged.save({ useObjectStreams: true });
      const rawName = cleanStem(stripExt(els.inputMergedName.value || "Tai-lieu-gop.pdf"));
      results.push({
        id: "out-0",
        name: `${rawName}.pdf`,
        ext: ".pdf",
        kind: "pdf",
        blob: new Blob([outBytes], { type: "application/pdf" }),
        pages: totalPages,
        detail: `Gộp từ ${state.files.length} tệp PDF`,
      });
      return results;
    }

    if (op === "compresspdf") {
      const { PDFDocument } = await ensurePdfLib();
      const strong = state.compressLevel === "strong";
      const pdfjsLib = strong ? await ensurePdfJs() : null;

      for (let i = 0; i < state.files.length; i++) {
        if (state.cancelled) throw new Error("CANCELLED");
        const f = state.files[i];
        const origSize = f.size;
        const fileBase = 12 + (i / state.files.length) * 80;
        const fileSpan = 80 / state.files.length;
        updateProgress(fileBase, `Đang nén ${f.name}…`, strong ? "Chế độ nén mạnh" : "Tối ưu cấu trúc PDF", `Tệp ${i + 1}/${state.files.length}`);
        const buf = await f.arrayBuffer();
        let outBytes;
        let pageCount = 1;

        if (!strong) {
          const doc = await loadPdfLibStrict(PDFDocument, buf, f.name);
          pageCount = doc.getPageCount();
          outBytes = await doc.save({ useObjectStreams: true, objectsPerTick: 50 });
        } else {
          const pdf = await openPdfJsStrict(pdfjsLib, buf, f.name);
          try {
            pageCount = pdf.numPages;
            const outDoc = await PDFDocument.create();
            for (let p = 1; p <= pageCount; p++) {
              if (state.cancelled) throw new Error("CANCELLED");
              updateProgress(fileBase + ((p - 1) / pageCount) * fileSpan, `Đang nén trang ${p}/${pageCount}…`, f.name, `Tệp ${i + 1}/${state.files.length}`);
              const page = await pdf.getPage(p);
              try {
                const canvas = await renderPdfPageToCanvas(page, 1.25);
                const jpgBytes = await canvasToJpegBytes(canvas, 0.68);
                const jpgImg = await outDoc.embedJpg(jpgBytes);
                const origVp = page.getViewport({ scale: 1.0 });
                const newPage = outDoc.addPage([origVp.width, origVp.height]);
                newPage.drawImage(jpgImg, { x: 0, y: 0, width: origVp.width, height: origVp.height });
              } finally {
                try { page.cleanup(); } catch (_) {}
              }
            }
            outBytes = await outDoc.save({ useObjectStreams: true });
          } finally {
            await pdf.destroy();
          }
        }

        const savedPct = origSize > 0 ? Math.round(((origSize - outBytes.length) / origSize) * 100) : 0;
        const detail = savedPct > 0
          ? `Giảm ${savedPct}% (${formatBytes(origSize)} → ${formatBytes(outBytes.length)})`
          : `Đã tối ưu cấu trúc (${formatBytes(outBytes.length)})`;
        results.push({
          id: `out-${i}`,
          name: `${cleanStem(stripExt(f.name))}-nen.pdf`,
          ext: ".pdf",
          kind: "pdf",
          blob: new Blob([outBytes], { type: "application/pdf" }),
          pages: pageCount,
          detail,
        });
      }
      return deduplicateNames(results);
    }

    if (op === "splitpdf") {
      const { PDFDocument, degrees } = await ensurePdfLib();
      const rangeStr = els.inputPageRanges.value;
      const rotDeg = parseInt(els.selectRotation.value || "0", 10) || 0;
      const splitEach = els.chkSplitEach.checked;

      for (let i = 0; i < state.files.length; i++) {
        if (state.cancelled) throw new Error("CANCELLED");
        const f = state.files[i];
        updateProgress(18 + (i / state.files.length) * 74, `Đang tách / xoay ${f.name}…`, "Đang xử lý từng trang", `Tệp ${i + 1}/${state.files.length}`);
        const src = await loadPdfLibStrict(PDFDocument, await f.arrayBuffer(), f.name);
        const picked = parsePageRanges(rangeStr, src.getPageCount());
        const base = cleanStem(stripExt(f.name));

        if (splitEach) {
          for (let k = 0; k < picked.length; k++) {
            const pIdx = picked[k];
            const outDoc = await PDFDocument.create();
            const [pg] = await outDoc.copyPages(src, [pIdx]);
            if (rotDeg) pg.setRotation(degrees((pg.getRotation().angle + rotDeg) % 360));
            outDoc.addPage(pg);
            const bytes = await outDoc.save({ useObjectStreams: true });
            results.push({
              id: `out-${i}-${k}`,
              name: `${base}-trang-${pIdx + 1}.pdf`,
              ext: ".pdf",
              kind: "pdf",
              blob: new Blob([bytes], { type: "application/pdf" }),
              pages: 1,
              detail: rotDeg ? `Trang ${pIdx + 1} · Xoay ${rotDeg}°` : `Trang ${pIdx + 1}`,
            });
          }
        } else {
          const outDoc = await PDFDocument.create();
          const copied = await outDoc.copyPages(src, picked);
          copied.forEach((pg) => {
            if (rotDeg) pg.setRotation(degrees((pg.getRotation().angle + rotDeg) % 360));
            outDoc.addPage(pg);
          });
          const bytes = await outDoc.save({ useObjectStreams: true });
          results.push({
            id: `out-${i}`,
            name: `${base}-tach.pdf`,
            ext: ".pdf",
            kind: "pdf",
            blob: new Blob([bytes], { type: "application/pdf" }),
            pages: copied.length,
            detail: rotDeg ? `${copied.length} trang · Xoay ${rotDeg}°` : `${copied.length} trang đã trích`,
          });
        }
      }
      return deduplicateNames(results);
    }

    if (op === "pdf2img") {
      updateProgress(10, "Đang nạp bộ kết xuất ảnh PDF…", "Độ phân giải cao 2x");
      const pdfjsLib = await ensurePdfJs();
      const isJpg = state.imageFormat === "jpg";
      const mime = isJpg ? "image/jpeg" : "image/png";
      const ext = isJpg ? ".jpg" : ".png";

      let outIdx = 0;
      for (let i = 0; i < state.files.length; i++) {
        const f = state.files[i];
        const base = cleanStem(stripExt(f.name));
        const fileBase = 12 + (i / state.files.length) * 82;
        const fileSpan = 82 / state.files.length;
        const pdf = await openPdfJsStrict(pdfjsLib, await f.arrayBuffer(), f.name);
        try {
          for (let p = 1; p <= pdf.numPages; p++) {
            if (state.cancelled) throw new Error("CANCELLED");
            updateProgress(
              fileBase + ((p - 1) / pdf.numPages) * fileSpan,
              `Đang xuất trang ${p}/${pdf.numPages} → ${state.imageFormat.toUpperCase()}…`,
              f.name,
              `Tệp ${i + 1}/${state.files.length}`
            );
            const page = await pdf.getPage(p);
            try {
              const canvas = await renderPdfPageToCanvas(page, 2.0);
              const blob = await canvasToBlobSafe(canvas, mime, 0.92);
              results.push({
                id: `out-${outIdx++}`,
                name: `${base}-trang-${String(p).padStart(2, "0")}${ext}`,
                ext,
                kind: "img",
                blob,
                pages: 1,
                detail: `${canvas.width}×${canvas.height}px · ${state.imageFormat.toUpperCase()}`,
              });
            } finally {
              try { page.cleanup(); } catch (_) {}
            }
          }
        } finally {
          await pdf.destroy();
        }
      }
      return deduplicateNames(results);
    }

    throw new Error("Chế độ xử lý chưa được hỗ trợ.");
  }

  async function runServerEngine(route) {
    const fd = new FormData();
    state.files.forEach((f) => fd.append("files", f));
    fd.append("target_format", route.op === "pdf2word" ? "docx" : "pdf");
    if (route.op === "pdf2word") fd.append("word_mode", state.wordMode === "ocr_text" ? "ocr_text" : "layout");

    updateProgress(20, "Đang gửi tệp lên máy chủ AutoSuite…", state.serverUrl);
    const res = await fetch(`${state.serverUrl}/api/jobs`, { method: "POST", body: fd });
    const job = await res.json();
    if (!res.ok) throw new Error(job.error || "Máy chủ AutoSuite không thể tạo tác vụ.");
    state.serverJobId = job.job_id;

    while (true) {
      if (state.cancelled) throw new Error("CANCELLED");
      const r = await fetch(`${state.serverUrl}/api/jobs/${job.job_id}`);
      const snap = await r.json();
      const total = Math.max(1, snap.progress_total || 1);
      const done = snap.progress_completed || 0;
      updateProgress(25 + (done / total) * 65, snap.progress_current_file || "Máy chủ đang xử lý…", `${done}/${total} tệp`, `${done}/${total} tệp`);
      if (snap.status === "review") {
        const results = [];
        for (const out of snap.outputs || []) {
          const dlUrl = `${state.serverUrl}/api/jobs/${snap.job_id}/outputs/${out.output_id}/download`;
          const blob = await (await fetch(dlUrl)).blob();
          const ext = getExt(out.final_name) || ".pdf";
          results.push({
            id: out.output_id,
            name: out.final_name,
            ext,
            kind: ext === ".docx" ? "docx" : "pdf",
            blob,
            pages: out.page_count || 1,
            detail: out.detail_label || "Xử lý bởi máy chủ AutoSuite",
          });
        }
        return deduplicateNames(results);
      }
      if (snap.status === "failed" || snap.status === "cancelled") {
        throw new Error(snap.error_message || "Xử lý trên máy chủ thất bại.");
      }
      await new Promise((r2) => setTimeout(r2, 700));
    }
  }

  async function startProcessing() {
    if (state.processing) return;
    const route = computeRoute();
    if (route.error || route.invalidCount > 0 || !state.files.length) {
      showToast(route.error || "Vui lòng chọn tệp hợp lệ trước.");
      return;
    }

    state.lastRunError = "";
    state.cancelled = false;
    state.processing = true;
    state.serverJobId = null;
    revokeOutputUrls();
    showView("converting");
    state.startedAt = performance.now();
    clearInterval(state.elapsedTimer);
    state.elapsedTimer = setInterval(() => {
      els.progressElapsed.textContent = `${((performance.now() - state.startedAt) / 1000).toFixed(1)}s`;
    }, 120);
    updateProgress(5, "Đang khởi động…", route.routeLabel, `0/${state.files.length} tệp`);

    try {
      const results = route.useServer ? await runServerEngine(route) : await runBrowserEngine(route);
      if (state.cancelled) throw new Error("CANCELLED");
      if (!results || !results.length) {
        throw new Error("Không tạo được tệp đầu ra nào hợp lệ.");
      }
      clearInterval(state.elapsedTimer);
      state.processing = false;
      state.elapsedSec = (performance.now() - state.startedAt) / 1000;
      results.forEach((r) => {
        r.blobUrl = URL.createObjectURL(r.blob);
        if (Array.isArray(r.preExtractedPages) && r.preExtractedPages.length) {
          state.outputPagesCache.set(r.id, r.preExtractedPages);
        }
      });
      state.outputs = results;
      renderDownloadView();
      showView("download");
    } catch (err) {
      clearInterval(state.elapsedTimer);
      state.processing = false;
      const msg = err && err.message ? err.message : String(err || "Có lỗi khi xử lý tài liệu.");
      if (msg === "CANCELLED" || state.cancelled) {
        showToast("Đã hủy xử lý.");
      } else {
        state.lastRunError = msg;
        showToast(msg);
      }
      renderStagedPanel();
      showView("upload");
    }
  }

  function getCachedFullText(out) {
    const pages = state.outputPagesCache.get(out.id);
    if (!pages || !pages.length) return "";
    return pages.map((p) => (pages.length > 1 ? `--- Trang ${p.pageNum} ---\n${p.text}` : p.text)).join("\n\n").trim();
  }

  function renderDownloadView() {
    els.downloadIssues.hidden = true;
    els.singleSaveFeedback.hidden = true;
    const outputs = state.outputs;
    const elapsedText = `Hoàn tất trong ${state.elapsedSec.toFixed(1)}s`;
    const isSingle = outputs.length === 1;
    const chatOutputs = outputs.filter((o) => o.kind === "pdf" || o.kind === "docx");

    els.optionalDrawers.hidden = outputs.length === 0;
    els.drawerPreview.open = false;
    els.drawerDocChat.hidden = chatOutputs.length === 0;
    els.drawerDocChat.open = false;

    if (isSingle) {
      const out = outputs[0];
      els.singleCard.hidden = false;
      els.batchCard.hidden = true;
      els.singleElapsed.textContent = elapsedText;

      els.singleExtBadge.textContent = out.ext.slice(1).toUpperCase();
      els.singleExtBadge.className = `ext-icon-badge ${out.kind}`;
      els.singleNameStem.value = stripExt(out.name);
      els.singleExtLocked.textContent = out.ext;

      els.singleMetaChips.textContent = "";
      const c1 = document.createElement("span");
      c1.className = "meta-chip good";
      c1.textContent = out.detail;
      const c2 = document.createElement("span");
      c2.className = "meta-chip";
      c2.textContent = formatBytes(out.blob.size);
      els.singleMetaChips.append(c1, c2);
      if (out.kind === "pdf" || out.kind === "docx") {
        const c3 = document.createElement("span");
        c3.className = "meta-chip";
        c3.textContent = `${out.pages} trang`;
        els.singleMetaChips.appendChild(c3);
      }

      const syncName = () => {
        out.name = `${cleanStem(els.singleNameStem.value)}${out.ext}`;
        els.btnSingleDownload.href = out.blobUrl;
        els.btnSingleDownload.setAttribute("download", out.name);
      };
      syncName();
      els.singleNameStem.oninput = syncName;

      els.btnSingleSaveAs.hidden = typeof window.showSaveFilePicker !== "function";
      els.btnSingleSaveAs.onclick = async () => {
        syncName();
        try {
          const handle = await window.showSaveFilePicker({ suggestedName: out.name });
          const writable = await handle.createWritable();
          await writable.write(out.blob);
          await writable.close();
          els.singleSaveFeedback.textContent = `✓ Đã lưu tệp "${out.name}" vào vị trí bạn chọn.`;
          els.singleSaveFeedback.hidden = false;
        } catch (err) {
          if (err && err.name !== "AbortError") showToast("Không thể mở hộp thoại lưu tệp.");
        }
      };

      els.btnSingleQuickPreview.onclick = () => {
        els.drawerPreview.open = true;
        renderPreview();
        els.drawerPreview.scrollIntoView({ behavior: "smooth", block: "nearest" });
      };

      els.btnSingleQuickChat.hidden = !(out.kind === "pdf" || out.kind === "docx");
      els.btnSingleQuickChat.onclick = () => {
        els.drawerDocChat.open = true;
        els.drawerDocChat.scrollIntoView({ behavior: "smooth", block: "nearest" });
        els.inputDocChat.focus();
      };

      // Quick Copy OCR / Extracted Text & Download .TXT
      const extractedText = getCachedFullText(out);
      els.singleTextTools.hidden = !extractedText;
      if (extractedText) {
        els.btnSingleCopyText.onclick = async () => {
          try {
            await navigator.clipboard.writeText(extractedText);
            showToast("✓ Đã sao chép toàn bộ nội dung chữ vào bộ nhớ tạm!");
          } catch (_) {
            showToast("Không sao chép được tự động — hãy bấm tải tệp .TXT.");
          }
        };
        els.btnSingleDownloadTxt.onclick = () => {
          const txtBlob = new Blob([extractedText], { type: "text/plain;charset=utf-8" });
          const u = URL.createObjectURL(txtBlob);
          const a = document.createElement("a");
          a.href = u;
          a.download = `${cleanStem(stripExt(out.name))}.txt`;
          document.body.appendChild(a);
          a.click();
          a.remove();
          setTimeout(() => URL.revokeObjectURL(u), 8000);
        };
      }
    } else {
      els.singleCard.hidden = true;
      els.batchCard.hidden = false;
      els.batchElapsed.textContent = elapsedText;
      const sumBytes = outputs.reduce((s, o) => s + o.blob.size, 0);
      els.batchTitle.textContent = `${outputs.length} tệp sẵn sàng tải xuống (${formatBytes(sumBytes)})`;

      els.btnBatchZip.onclick = async () => {
        els.btnBatchZip.disabled = true;
        els.btnBatchZip.textContent = "Đang đóng gói .ZIP…";
        try {
          const zipBlob = await buildZipBlob(outputs.map((o) => ({ name: o.name, blob: o.blob })));
          const zipUrl = URL.createObjectURL(zipBlob);
          const a = document.createElement("a");
          a.href = zipUrl;
          a.download = "AutoSuite-KetQua.zip";
          document.body.appendChild(a);
          a.click();
          a.remove();
          setTimeout(() => URL.revokeObjectURL(zipUrl), 10000);
        } finally {
          els.btnBatchZip.disabled = false;
          els.btnBatchZip.textContent = "⬇ Tải tất cả (.ZIP)";
        }
      };

      els.batchList.textContent = "";
      outputs.forEach((out) => {
        const li = document.createElement("li");
        li.className = "batch-item";
        const mainDiv = document.createElement("div");
        mainDiv.className = "batch-item-main";
        const nameEl = document.createElement("div");
        nameEl.style.fontWeight = "700";
        nameEl.textContent = out.name;
        const metaEl = document.createElement("div");
        metaEl.className = "batch-item-meta";
        metaEl.textContent = `${out.detail} · ${formatBytes(out.blob.size)}`;
        mainDiv.append(nameEl, metaEl);

        const dlA = document.createElement("a");
        dlA.className = "btn btn-emerald btn-mini-dl";
        dlA.href = out.blobUrl;
        dlA.setAttribute("download", out.name);
        dlA.textContent = "⬇ Tải";

        li.append(mainDiv, dlA);
        els.batchList.appendChild(li);
      });
    }

    // Preview & Chat selectors
    els.selectPreviewOutput.textContent = "";
    outputs.forEach((o) => {
      const opt = document.createElement("option");
      opt.value = o.id;
      opt.textContent = o.name;
      els.selectPreviewOutput.appendChild(opt);
    });
    els.previewSelectorRow.hidden = outputs.length <= 1;

    els.selectChatOutput.textContent = "";
    chatOutputs.forEach((o) => {
      const opt = document.createElement("option");
      opt.value = o.id;
      opt.textContent = o.name;
      els.selectChatOutput.appendChild(opt);
    });
    els.docChatFileRow.hidden = chatOutputs.length <= 1;
    resetChatMessages();
  }

  async function renderPdfMobileCanvasPreview(out, container) {
    const note = document.createElement("div");
    note.className = "muted-meta";
    note.textContent = "Đang kết xuất xem trước PDF cho màn hình di động…";
    container.appendChild(note);
    try {
      const pdfjsLib = await ensurePdfJs();
      const pdf = await openPdfJsStrict(pdfjsLib, await out.blob.arrayBuffer(), out.name);
      try {
        container.textContent = "";
        const wrap = document.createElement("div");
        wrap.className = "pdf-canvas-preview";
        const maxPreviewPages = Math.min(pdf.numPages, 8);
        for (let p = 1; p <= maxPreviewPages; p++) {
          const page = await pdf.getPage(p);
          try {
            const c = await renderPdfPageToCanvas(page, 1.25);
            wrap.appendChild(c);
          } finally {
            try { page.cleanup(); } catch (_) {}
          }
        }
        if (pdf.numPages > maxPreviewPages) {
          const more = document.createElement("div");
          more.className = "muted-meta";
          more.textContent = `Hiển thị ${maxPreviewPages}/${pdf.numPages} trang đầu. Bấm "Mở trong tab mới" hoặc tải về để xem toàn bộ.`;
          wrap.appendChild(more);
        }
        container.appendChild(wrap);
      } finally {
        await pdf.destroy();
      }
    } catch (_) {
      container.textContent = "";
      const fallback = document.createElement("div");
      fallback.className = "muted-meta";
      fallback.textContent = "Bấm 'Mở trong tab mới' hoặc 'Tải xuống máy' để xem toàn bộ PDF.";
      container.appendChild(fallback);
    }
  }

  function renderPreview() {
    revokePreviewUrls();
    const id = els.selectPreviewOutput.value || (state.outputs[0] && state.outputs[0].id);
    const out = state.outputs.find((o) => o.id === id) || state.outputs[0];
    if (!out) return;
    els.previewContainer.textContent = "";
    els.linkPreviewNewtab.href = out.blobUrl;
    els.linkPreviewNewtab.hidden = out.kind === "docx";

    if (out.kind === "img") {
      const img = document.createElement("img");
      img.className = "preview-slide-img";
      img.src = out.blobUrl;
      img.alt = out.name;
      els.previewContainer.appendChild(img);
    } else if (out.kind === "pdf") {
      if (isMobilePreview()) {
        renderPdfMobileCanvasPreview(out, els.previewContainer);
      } else {
        const iframe = document.createElement("iframe");
        iframe.className = "preview-iframe";
        iframe.src = out.blobUrl;
        iframe.title = out.name;
        els.previewContainer.appendChild(iframe);
      }
    } else if (out.kind === "docx") {
      const blocks = out.previewBlocks || [];
      if (!blocks.length) {
        const note = document.createElement("div");
        note.className = "muted-meta";
        note.textContent = "Tệp Word (.docx) đã sẵn sàng tải xuống.";
        els.previewContainer.appendChild(note);
        return;
      }
      const wrap = document.createElement("div");
      wrap.className = "docx-preview-sheet";

      const modeBadge = document.createElement("div");
      modeBadge.className = `docx-preview-badge${out.isVisualOnly ? " visual" : ""}`;
      modeBadge.textContent = out.isVisualOnly
        ? "Chế độ giữ nguyên ảnh/slide (mỗi trang là hình ảnh sắc nét)"
        : "Chế độ văn bản & bảng biểu (chỉnh sửa trực tiếp trong Word)";
      wrap.appendChild(modeBadge);

      const limit = 120;
      for (const blk of blocks.slice(0, limit)) {
        if (blk.type === "paragraph") {
          const p = document.createElement("p");
          p.textContent = blk.text;
          if (blk.bold) p.style.fontWeight = "700";
          wrap.appendChild(p);
        } else if (blk.type === "table" && blk.rows) {
          const tbl = document.createElement("table");
          tbl.className = "docx-preview-table";
          blk.rows.forEach((row, rIdx) => {
            const tr = document.createElement("tr");
            row.forEach((cell) => {
              const td = document.createElement(rIdx === 0 ? "th" : "td");
              td.textContent = cell ?? "";
              tr.appendChild(td);
            });
            tbl.appendChild(tr);
          });
          wrap.appendChild(tbl);
        } else if (blk.type === "image" && blk.bytes) {
          const url = URL.createObjectURL(new Blob([blk.bytes], { type: "image/jpeg" }));
          state.previewObjectUrls.push(url);
          const img = document.createElement("img");
          img.className = "preview-slide-img";
          img.src = url;
          img.alt = "Trang tài liệu";
          wrap.appendChild(img);
        } else if (blk.type === "pagebreak") {
          wrap.appendChild(document.createElement("hr"));
        }
      }
      if (blocks.length > limit) {
        const more = document.createElement("div");
        more.className = "muted-meta";
        more.textContent = `Đang xem trước ${limit}/${blocks.length} khối đầu tiên — tải tệp .docx để xem toàn bộ.`;
        wrap.appendChild(more);
      }
      els.previewContainer.appendChild(wrap);
    }
  }

  // Client-side Document Q&A & Summarization (PDF & DOCX)
  function foldAscii(str) {
    return (str || "")
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .replace(/đ/g, "d")
      .replace(/Đ/g, "D")
      .toLowerCase();
  }

  const STOPWORDS = new Set([
    "la", "va", "cua", "cho", "trong", "cac", "nhung", "mot", "nhu", "nay", "kia",
    "duoc", "khong", "co", "tu", "den", "voi", "ve", "tai", "theo", "hay", "hoac",
    "thi", "ma", "da", "dang", "se", "khi", "neu", "vi", "nen", "de", "toi", "ban",
    "gi", "nao", "bao", "nhieu", "file", "tep", "pdf", "word", "docx", "the", "and", "for", "with",
  ]);

  function tokenize(text) {
    return (foldAscii(text).match(/[a-z0-9]+/g) || []).filter((w) => w.length >= 2 && !STOPWORDS.has(w));
  }

  async function extractDocPages(out) {
    if (state.outputPagesCache.has(out.id)) return state.outputPagesCache.get(out.id);
    if (out.kind === "pdf") {
      const pdfjsLib = await ensurePdfJs();
      const pdf = await openPdfJsStrict(pdfjsLib, await out.blob.arrayBuffer(), out.name);
      try {
        const maxPages = Math.min(pdf.numPages, 60);
        const pages = [];
        for (let p = 1; p <= maxPages; p++) {
          const page = await pdf.getPage(p);
          try {
            const tc = await page.getTextContent();
            const { plainText } = extractStructuredBlocksFromPdfText(tc.items);
            if (plainText.trim()) pages.push({ pageNum: p, text: plainText.trim() });
          } finally {
            try { page.cleanup(); } catch (_) {}
          }
        }
        state.outputPagesCache.set(out.id, pages);
        return pages;
      } finally {
        await pdf.destroy();
      }
    }
    if (out.kind === "docx") {
      try {
        const mammoth = await ensureMammoth();
        const res = await mammoth.extractRawText({ arrayBuffer: await out.blob.arrayBuffer() });
        const raw = (res && res.value ? res.value : "").trim();
        if (raw) {
          const pages = [];
          const chunk = 2200;
          for (let i = 0; i < raw.length; i += chunk) {
            pages.push({ pageNum: Math.floor(i / chunk) + 1, text: raw.slice(i, i + chunk) });
          }
          state.outputPagesCache.set(out.id, pages);
          return pages;
        }
      } catch (_) {}
    }
    return [];
  }

  function answerQuestionClient(docName, pages, question) {
    if (!pages.length) {
      return `Tệp **${docName}** chưa có lớp chữ (dạng ảnh/slide). Hãy chuyển tệp sang tab **Scan / Ảnh → PDF OCR** (bật nhận diện chữ OCR tiếng Việt) để trích chữ trước khi hỏi đáp.`;
    }
    const allLines = [];
    for (const pg of pages) {
      for (const raw of pg.text.split(/\r?\n/)) {
        const ln = raw.replace(/\s+/g, " ").trim();
        if (ln.length >= 8) allLines.push({ p: pg.pageNum, ln });
      }
    }

    const qFold = foldAscii(question);
    const numRe = /(?:\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\d{1,3}(?:[.,]\d{3})+(?:\s*(?:vnd|đ|usd|%))?|\d+(?:[.,]\d+)?\s*(?:%|trieu|ty|nghin|dong|vnd|usd|thang|nam|ngay))/i;

    if (/(so lieu|so tien|ngay|han|chi phi|gia|tong|number|date|total)/.test(qFold)) {
      const hits = allLines.filter((x) => numRe.test(foldAscii(x.ln))).slice(0, 8);
      if (hits.length) {
        return `Các số liệu & ngày tháng nổi bật trong **${docName}**:\n\n` +
          hits.map((h) => `- ${h.ln.slice(0, 220)} [Trang ${h.p}]`).join("\n");
      }
    }

    if (/(bang|dieu khoan|muc|danh sach|table|clause|list)/.test(qFold)) {
      const hits = allLines.filter((x) => /^(?:dieu|muc|chuong|\d+[.)]|[-•*])\s+/i.test(foldAscii(x.ln)) || x.ln.includes("|")).slice(0, 8);
      if (hits.length) {
        return `Các mục & bảng biểu tìm thấy trong **${docName}**:\n\n` +
          hits.map((h) => `- ${h.ln.slice(0, 220)} [Trang ${h.p}]`).join("\n");
      }
    }

    if (/(tom tat|tong hop|noi dung chinh|y chinh|summary|overview)/.test(qFold)) {
      const seen = new Set();
      const picked = [];
      for (const x of allLines) {
        const key = foldAscii(x.ln).slice(0, 50);
        if (seen.has(key) || x.ln.length < 18) continue;
        seen.add(key);
        picked.push(x);
        if (picked.length >= 6) break;
      }
      if (picked.length) {
        return `Tóm tắt nhanh **${docName}** (${pages.length} trang có chữ):\n\n` +
          picked.map((h) => `- ${h.ln.slice(0, 220)} [Trang ${h.p}]`).join("\n");
      }
    }

    const qTokens = new Set(tokenize(question));
    const scored = [];
    for (const x of allLines) {
      const lt = new Set(tokenize(x.ln));
      let overlap = 0;
      for (const t of qTokens) if (lt.has(t)) overlap++;
      if (overlap > 0) scored.push({ overlap, p: x.p, ln: x.ln });
    }
    scored.sort((a, b) => b.overlap - a.overlap || a.p - b.p);
    if (scored.length) {
      return `Các đoạn liên quan nhất trong **${docName}**:\n\n` +
        scored.slice(0, 6).map((h) => `- ${h.ln.slice(0, 240)} [Trang ${h.p}]`).join("\n");
    }

    return `Chưa tìm thấy từ khóa trùng khớp trực tiếp trong **${docName}**. Một số ý mở đầu của tài liệu:\n\n` +
      allLines.slice(0, 5).map((h) => `- ${h.ln.slice(0, 200)} [Trang ${h.p}]`).join("\n");
  }

  function appendFormattedInline(parent, text) {
    const tokenRe = /(\*\*[^*]+\*\*|\[Trang\s+\d+\])/g;
    let last = 0;
    let m;
    while ((m = tokenRe.exec(text)) !== null) {
      if (m.index > last) parent.appendChild(document.createTextNode(text.slice(last, m.index)));
      const tok = m[0];
      if (tok.startsWith("**")) {
        const s = document.createElement("strong");
        s.textContent = tok.slice(2, -2);
        parent.appendChild(s);
      } else {
        const b = document.createElement("span");
        b.className = "chat-cite-badge";
        b.textContent = tok;
        parent.appendChild(b);
      }
      last = m.index + tok.length;
    }
    if (last < text.length) parent.appendChild(document.createTextNode(text.slice(last)));
  }

  function renderSafeChat(container, text) {
    container.textContent = "";
    for (const raw of String(text || "").split(/\r?\n/)) {
      const ln = raw.trim();
      if (!ln) continue;
      const div = document.createElement("div");
      if (/^[-•*]\s+/.test(ln)) {
        div.className = "chat-bullet";
        appendFormattedInline(div, ln.replace(/^[-•*]\s+/, ""));
      } else {
        div.className = "chat-line";
        appendFormattedInline(div, ln);
      }
      container.appendChild(div);
    }
  }

  function resetChatMessages() {
    els.docChatMessages.textContent = "";
    const hint = document.createElement("div");
    hint.className = "chat-empty-hint";
    hint.textContent = "Chọn 1 gợi ý nhanh phía trên hoặc nhập câu hỏi / từ khóa — trích dẫn đúng số trang ngay trên trình duyệt.";
    els.docChatMessages.appendChild(hint);
  }

  function addChatBubble(role, text, meta) {
    const hint = els.docChatMessages.querySelector(".chat-empty-hint");
    if (hint) hint.remove();
    const b = document.createElement("div");
    b.className = `chat-bubble ${role}`;
    let copyBtn = null;
    if (role === "assistant") {
      const topRow = document.createElement("div");
      topRow.className = "chat-bubble-meta-row";
      const m = document.createElement("div");
      m.className = "chat-bubble-meta";
      m.style.marginBottom = "0";
      m.textContent = meta || "Trích xuất nhanh trực tiếp";
      copyBtn = document.createElement("button");
      copyBtn.type = "button";
      copyBtn.className = "chat-copy-btn";
      copyBtn.textContent = "Sao chép";
      copyBtn.hidden = true;
      topRow.append(m, copyBtn);
      b.appendChild(topRow);
    }
    const body = document.createElement("div");
    if (role === "user") body.textContent = text;
    else renderSafeChat(body, text);
    b.appendChild(body);
    els.docChatMessages.appendChild(b);
    els.docChatMessages.scrollTop = els.docChatMessages.scrollHeight;
    return { body, copyBtn };
  }

  async function handleChatAsk(rawQuestion) {
    const q = String(rawQuestion || "").trim();
    if (!q) return;
    const id = els.selectChatOutput.value;
    const out = state.outputs.find((o) => o.id === id) || state.outputs.find((o) => o.kind === "pdf" || o.kind === "docx");
    if (!out) return;

    els.inputDocChat.value = "";
    addChatBubble("user", q);
    const { body, copyBtn } = addChatBubble("assistant", "Đang đọc nội dung tài liệu…", "Trích xuất nhanh trên trình duyệt");
    try {
      const pages = await extractDocPages(out);
      const reply = answerQuestionClient(out.name, pages, q);
      renderSafeChat(body, reply);
      if (copyBtn) {
        copyBtn.hidden = false;
        copyBtn.onclick = async () => {
          try {
            await navigator.clipboard.writeText(reply.replace(/\*\*/g, ""));
            copyBtn.textContent = "Đã chép ✓";
            setTimeout(() => { copyBtn.textContent = "Sao chép"; }, 1800);
          } catch (_) {}
        };
      }
      els.docChatMessages.scrollTop = els.docChatMessages.scrollHeight;
    } catch (_) {
      body.textContent = "Không thể trích xuất chữ từ tài liệu này.";
    }
  }

  // Optional Server Connection Modal
  function openServerModal() {
    els.inputServerUrl.value = state.serverUrl || "http://127.0.0.1:8501";
    els.serverModalStatus.hidden = true;
    els.btnDisconnectServer.hidden = !state.serverHealthy;
    els.serverModal.hidden = false;
    setTimeout(() => els.inputServerUrl.focus(), 20);
  }

  function closeServerModal() {
    els.serverModal.hidden = true;
    els.btnOpenServerModal.focus();
  }

  async function testAndSaveServerUrl(urlRaw, silent = false) {
    const clean = (urlRaw || "").trim().replace(/\/+$/, "");
    if (!clean || !/^https?:\/\//i.test(clean)) {
      if (!silent) {
        els.serverModalStatus.className = "modal-status err";
        els.serverModalStatus.textContent = "Vui lòng nhập URL bắt đầu bằng http:// hoặc https://";
        els.serverModalStatus.hidden = false;
      }
      return false;
    }
    try {
      const res = await fetch(`${clean}/api/health`, { mode: "cors" });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      state.serverUrl = clean;
      state.serverHealthy = true;
      localStorage.setItem("autosuite_server_url", clean);
      updateRuntimeBadge();
      renderStagedPanel();
      if (!silent) {
        els.serverModalStatus.className = "modal-status ok";
        els.serverModalStatus.textContent = `✓ Kết nối thành công tới ${clean}!`;
        els.serverModalStatus.hidden = false;
        els.btnDisconnectServer.hidden = false;
      }
      return true;
    } catch (_) {
      state.serverHealthy = false;
      updateRuntimeBadge();
      if (!silent) {
        els.serverModalStatus.className = "modal-status err";
        els.serverModalStatus.textContent =
          "Không kết nối được. Máy chủ cần chạy kèm OFFICEFLOW_CORS_ORIGINS=https://danghuu102.github.io";
        els.serverModalStatus.hidden = false;
      }
      return false;
    }
  }

  // Event Wiring + Keyboard Accessibility
  const toolTabs = Array.from(document.querySelectorAll(".tool-tab"));
  toolTabs.forEach((btn, idx) => {
    btn.addEventListener("click", () => setMode(btn.dataset.mode));
    btn.addEventListener("keydown", (ev) => {
      if (ev.key === "ArrowRight") {
        ev.preventDefault();
        const next = toolTabs[(idx + 1) % toolTabs.length];
        next.focus();
        setMode(next.dataset.mode);
      } else if (ev.key === "ArrowLeft") {
        ev.preventDefault();
        const prev = toolTabs[(idx - 1 + toolTabs.length) % toolTabs.length];
        prev.focus();
        setMode(prev.dataset.mode);
      }
    });
  });

  document.querySelectorAll("[data-pdf-route]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.pdfRouteChoice = btn.dataset.pdfRoute;
      document.querySelectorAll("[data-pdf-route]").forEach((b) => b.classList.toggle("active", b === btn));
      renderStagedPanel();
    });
  });

  document.querySelectorAll("[data-word-mode]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.wordMode = btn.dataset.wordMode;
      document.querySelectorAll("[data-word-mode]").forEach((b) => b.classList.toggle("active", b === btn));
      renderStagedPanel();
    });
  });

  document.querySelectorAll("[data-compress-level]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.compressLevel = btn.dataset.compressLevel;
      document.querySelectorAll("[data-compress-level]").forEach((b) => b.classList.toggle("active", b === btn));
    });
  });

  document.querySelectorAll("[data-img-format]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.imageFormat = btn.dataset.imgFormat;
      document.querySelectorAll("[data-img-format]").forEach((b) => b.classList.toggle("active", b === btn));
      renderStagedPanel();
    });
  });

  document.querySelectorAll("[data-img-merge]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.imgMergeChoice = btn.dataset.imgMerge === "true";
      document.querySelectorAll("[data-img-merge]").forEach((b) => b.classList.toggle("active", b === btn));
      renderStagedPanel();
    });
  });

  try {
    els.chkAutostart.checked = localStorage.getItem("autosuite_pages_autostart") === "1";
    els.chkAutostart.addEventListener("change", () => {
      localStorage.setItem("autosuite_pages_autostart", els.chkAutostart.checked ? "1" : "0");
    });
  } catch (_) {}

  els.chkEnableOcr.addEventListener("change", renderStagedPanel);
  els.selectOcrLang.addEventListener("change", renderStagedPanel);

  els.btnPickFiles.addEventListener("click", (ev) => {
    ev.stopPropagation();
    els.fileInput.value = "";
    els.fileInput.click();
  });
  els.dropzone.addEventListener("click", () => {
    els.fileInput.value = "";
    els.fileInput.click();
  });
  els.dropzone.addEventListener("keydown", (ev) => {
    if (ev.key === "Enter" || ev.key === " ") {
      ev.preventDefault();
      els.fileInput.value = "";
      els.fileInput.click();
    }
  });
  els.fileInput.addEventListener("change", () => addFiles(els.fileInput.files));
  els.btnAddMore.addEventListener("click", () => {
    els.fileInput.value = "";
    els.fileInput.click();
  });
  els.btnRemoveInvalid.addEventListener("click", () => {
    const route = computeRoute();
    state.files = route.inspected.filter((x) => x.eligible).map((x) => x.file);
    state.lastRunError = "";
    renderStagedPanel();
  });
  els.btnClearFiles.addEventListener("click", () => {
    state.files = [];
    state.lastRunError = "";
    renderStagedPanel();
  });
  els.btnStartConvert.addEventListener("click", startProcessing);
  els.btnCancelJob.addEventListener("click", async () => {
    await terminateActiveJob();
    showToast("Đã hủy tác vụ.");
    showView("upload");
  });
  els.btnConvertAnother.addEventListener("click", () => {
    revokeOutputUrls();
    state.files = [];
    state.lastRunError = "";
    renderStagedPanel();
    showView("upload");
  });
  els.brandHome.addEventListener("click", async (ev) => {
    ev.preventDefault();
    await terminateActiveJob();
    revokeOutputUrls();
    state.files = [];
    state.lastRunError = "";
    setMode("auto");
    showView("upload");
  });

  els.drawerPreview.addEventListener("toggle", () => {
    if (els.drawerPreview.open) renderPreview();
  });
  els.selectPreviewOutput.addEventListener("change", renderPreview);

  els.btnChatClear.addEventListener("click", resetChatMessages);
  els.selectChatOutput.addEventListener("change", resetChatMessages);
  els.docChatChips.querySelectorAll(".doc-chat-chip").forEach((c) => {
    c.addEventListener("click", () => handleChatAsk(c.getAttribute("data-prompt")));
  });
  els.formDocChat.addEventListener("submit", (ev) => {
    ev.preventDefault();
    handleChatAsk(els.inputDocChat.value);
  });

  // Server Modal Events + Escape key
  els.btnOpenServerModal.addEventListener("click", openServerModal);
  els.btnCloseServerModal.addEventListener("click", closeServerModal);
  els.serverModal.addEventListener("click", (ev) => {
    if (ev.target === els.serverModal) closeServerModal();
  });
  window.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape" && !els.serverModal.hidden) {
      closeServerModal();
    }
  });
  els.btnTestConnectServer.addEventListener("click", () => testAndSaveServerUrl(els.inputServerUrl.value, false));
  els.btnDisconnectServer.addEventListener("click", () => {
    state.serverUrl = "";
    state.serverHealthy = false;
    localStorage.removeItem("autosuite_server_url");
    updateRuntimeBadge();
    renderStagedPanel();
    closeServerModal();
    showToast("Đã chuyển về chế độ 100% trình duyệt.");
  });

  // Full-page Drag & Drop + Paste screenshot
  let dragDepth = 0;
  window.addEventListener("dragenter", (ev) => {
    if (!ev.dataTransfer || !Array.from(ev.dataTransfer.types || []).includes("Files")) return;
    ev.preventDefault();
    dragDepth++;
    if (!els.viewUpload.hidden) els.dragOverlay.hidden = false;
  });
  window.addEventListener("dragover", (ev) => {
    if (ev.dataTransfer && Array.from(ev.dataTransfer.types || []).includes("Files")) ev.preventDefault();
  });
  window.addEventListener("dragleave", () => {
    dragDepth = Math.max(0, dragDepth - 1);
    if (dragDepth === 0) els.dragOverlay.hidden = true;
  });
  window.addEventListener("drop", async (ev) => {
    ev.preventDefault();
    dragDepth = 0;
    els.dragOverlay.hidden = true;
    if (ev.dataTransfer && ev.dataTransfer.files && ev.dataTransfer.files.length) {
      if (state.processing) await terminateActiveJob();
      if (els.viewUpload.hidden) {
        revokeOutputUrls();
        showView("upload");
      }
      addFiles(ev.dataTransfer.files);
    }
  });
  window.addEventListener("paste", (ev) => {
    if (els.viewUpload.hidden) return;
    const tag = (document.activeElement && document.activeElement.tagName) || "";
    if (tag === "INPUT" || tag === "TEXTAREA") return;
    const items = ev.clipboardData && ev.clipboardData.items;
    if (!items) return;
    const pasted = [];
    let pasteSeq = 0;
    for (const item of items) {
      if (item.kind === "file") {
        const f = item.getAsFile();
        if (f) {
          pasteSeq += 1;
          const fallbackName = `anh-dan-${Date.now()}-${pasteSeq}.png`;
          pasted.push(new File([f], f.name || fallbackName, { type: f.type || "image/png" }));
        }
      }
    }
    if (pasted.length) {
      ev.preventDefault();
      addFiles(pasted);
      showToast(`Đã dán ${pasted.length} ảnh từ bộ nhớ tạm!`);
    }
  });

  try {
    const saved = localStorage.getItem("autosuite_server_url");
    if (saved) testAndSaveServerUrl(saved, true);
  } catch (_) {}

  updateRuntimeBadge();
  setMode("auto");
})();
