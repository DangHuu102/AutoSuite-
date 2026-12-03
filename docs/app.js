(() => {
  "use strict";

  const PDFLIB_CDN = "https://cdn.jsdelivr.net/npm/pdf-lib@1.17.1/dist/pdf-lib.min.js";
  const PDFJS_CDN = "https://cdn.jsdelivr.net/npm/pdfjs-dist@3.11.174/build/pdf.min.js";
  const PDFJS_WORKER_CDN = "https://cdn.jsdelivr.net/npm/pdfjs-dist@3.11.174/build/pdf.worker.min.js";

  const IMAGE_EXTS = new Set([".png", ".jpg", ".jpeg", ".jfif", ".webp", ".bmp"]);
  const OFFICE_EXTS = new Set([".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".odt", ".ods", ".odp", ".rtf"]);
  const A4_W = 595.28;
  const A4_H = 841.89;

  const state = {
    mode: "auto",
    compressLevel: "balanced",
    imageFormat: "png",
    imgMergeChoice: true,
    serverUrl: "",
    serverHealthy: false,
    files: [],
    objectUrls: [],
    dragSrcIndex: -1,
    cancelled: false,
    outputs: [],
    outputPagesCache: new Map(),
    elapsedSec: 0,
    startedAt: 0,
    elapsedTimer: null,
    chatKey: "",
    serverJobId: null,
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
    serverNeededCard: $("server-needed-card"),
    serverNeededTitle: $("server-needed-title"),
    serverNeededDesc: $("server-needed-desc"),
    btnConnectFromCard: $("btn-connect-from-card"),
    btnSwitchBrowserTool: $("btn-switch-browser-tool"),
    dropzone: $("dropzone"),
    dropzoneHeadline: $("dropzone-headline"),
    dropzoneHint: $("dropzone-hint"),
    fileInput: $("file-input"),
    btnPickFiles: $("btn-pick-files"),
    chkAutostart: $("chk-autostart"),
    stagedPanel: $("staged-panel"),
    autoRouteChip: $("auto-route-chip"),
    stagedTotalSize: $("staged-total-size"),
    btnAddMore: $("btn-add-more"),
    btnClearFiles: $("btn-clear-files"),
    validationBanner: $("validation-banner"),
    routeOptionsBar: $("route-options-bar"),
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

  let pdfLibPromise = null;
  let pdfJsPromise = null;

  function loadScriptOnce(src) {
    return new Promise((resolve, reject) => {
      const existing = document.querySelector(`script[src="${src}"]`);
      if (existing) {
        if (existing.dataset.loaded === "1") return resolve();
        existing.addEventListener("load", () => resolve(), { once: true });
        existing.addEventListener("error", () => reject(new Error("Không tải được thư viện xử lý.")), { once: true });
        return;
      }
      const s = document.createElement("script");
      s.src = src;
      s.async = true;
      s.onload = () => {
        s.dataset.loaded = "1";
        resolve();
      };
      s.onerror = () => reject(new Error("Không tải được thư viện xử lý từ CDN."));
      document.head.appendChild(s);
    });
  }

  async function ensurePdfLib() {
    if (window.PDFLib) return window.PDFLib;
    if (!pdfLibPromise) {
      pdfLibPromise = loadScriptOnce(PDFLIB_CDN).then(() => {
        if (!window.PDFLib) throw new Error("PDFLib chưa sẵn sàng.");
        return window.PDFLib;
      });
    }
    return pdfLibPromise;
  }

  async function ensurePdfJs() {
    if (window.pdfjsLib) return window.pdfjsLib;
    if (!pdfJsPromise) {
      pdfJsPromise = loadScriptOnce(PDFJS_CDN).then(() => {
        if (!window.pdfjsLib) throw new Error("PDF.js chưa sẵn sàng.");
        window.pdfjsLib.GlobalWorkerOptions.workerSrc = PDFJS_WORKER_CDN;
        return window.pdfjsLib;
      });
    }
    return pdfJsPromise;
  }

  function showToast(msg) {
    els.toast.textContent = msg;
    els.toast.hidden = false;
    clearTimeout(showToast._t);
    showToast._t = setTimeout(() => {
      els.toast.hidden = true;
    }, 3200);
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

  function fileKind(file) {
    const ext = getExt(file.name);
    if (ext === ".pdf" || file.type === "application/pdf") return "pdf";
    if (IMAGE_EXTS.has(ext) || (file.type && file.type.startsWith("image/"))) return "image";
    if (OFFICE_EXTS.has(ext)) return "office";
    return "other";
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

  function revokeOutputUrls() {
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

  // Zero-dependency uncompressed ZIP creator with CRC32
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

  async function buildZipBlob(entries) {
    const encoder = new TextEncoder();
    const localParts = [];
    const centralParts = [];
    let offset = 0;

    for (const entry of entries) {
      const data = new Uint8Array(await entry.blob.arrayBuffer());
      const nameBytes = encoder.encode(entry.name);
      const crc = crc32(data);
      const size = data.length;

      const localHeader = new Uint8Array(30 + nameBytes.length);
      const lv = new DataView(localHeader.buffer);
      lv.setUint32(0, 0x04034b50, true);
      lv.setUint16(4, 20, true);
      lv.setUint16(6, 0x0800, true); // UTF-8
      lv.setUint16(8, 0, true); // STORE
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
    ev.setUint16(8, entries.length, true);
    ev.setUint16(10, entries.length, true);
    ev.setUint32(12, centralSize, true);
    ev.setUint32(16, offset, true);

    return new Blob([...localParts, ...centralParts, eocd], { type: "application/zip" });
  }

  // Tool Mode Metadata
  const MODE_META = {
    auto: {
      title: "Xử lý PDF & Ảnh chuẩn A4 ngay trên trình duyệt",
      sub: "Ghép PDF, chuyển ảnh thành PDF A4, nén nhẹ, tách/xoay trang, xuất ảnh PNG/JPG và tóm tắt tài liệu — 100% miễn phí, không gửi tệp lên mạng.",
      dropHeadline: "Kéo thả tệp PDF hoặc Ảnh vào đây",
      dropHint: "Hỗ trợ PDF, PNG, JPG, WebP, BMP · Hoặc dán ảnh chụp màn hình bằng Ctrl+V",
      serverOnly: false,
    },
    merge: {
      title: "Ghép nhiều PDF hoặc nhiều Ảnh thành 1 PDF chuẩn A4",
      sub: "Kéo thả để sắp xếp đúng thứ tự trang rồi gộp tức thì ngay trong trình duyệt.",
      dropHeadline: "Chọn từ 2 tệp PDF hoặc nhiều tệp Ảnh",
      dropHint: "Gộp 100% cục bộ · Giữ nguyên độ nét gốc",
      serverOnly: false,
    },
    ocr2pdf: {
      title: "Chuyển Ảnh thành PDF chuẩn khổ A4",
      sub: "Tự động xoay dọc/ngang theo ảnh, căn lề chuẩn A4 sẵn sàng in ấn.",
      dropHeadline: "Kéo thả ảnh JPG, PNG, WebP hoặc dán bằng Ctrl+V",
      dropHint: "Chuyển ngay trong trình duyệt (kết nối máy chủ AutoSuite nếu cần thêm lớp chữ OCR tiếng Việt)",
      serverOnly: false,
    },
    compresspdf: {
      title: "Nén giảm dung lượng tệp PDF",
      sub: "Tối ưu cấu trúc PDF sắc nét hoặc nén mạnh để gửi Email / Zalo nhanh hơn.",
      dropHeadline: "Kéo thả tệp PDF cần nén nhẹ",
      dropHint: "Xử lý ngay trong trình duyệt — không tải tệp lên máy chủ bên ngoài",
      serverOnly: false,
    },
    splitpdf: {
      title: "Tách trang & Xoay chiều PDF linh hoạt",
      sub: "Trích xuất đúng trang cần gửi (VD: 1-3, 5), tách từng trang hoặc xoay 90°/180°/270°.",
      dropHeadline: "Kéo thả tệp PDF cần tách hoặc xoay",
      dropHint: "Hỗ trợ nhiều khoảng trang và xuất thành tệp lẻ hoặc ZIP",
      serverOnly: false,
    },
    pdf2img: {
      title: "Xuất từng trang PDF thành ảnh PNG / JPG sắc nét",
      sub: "Chuyển slide, chứng từ, báo cáo PDF thành hình ảnh chất lượng cao sẵn sàng chia sẻ.",
      dropHeadline: "Kéo thả tệp PDF cần xuất thành ảnh",
      dropHint: "Độ phân giải cao 2x · Tải từng ảnh hoặc tải 1 tệp .ZIP",
      serverOnly: false,
    },
    office2pdf: {
      title: "Chuyển Word, Excel, PowerPoint sang PDF",
      sub: "Giữ chuẩn font tiếng Việt và bố cục bằng LibreOffice trên máy chủ AutoSuite của bạn.",
      dropHeadline: "Kéo thả tệp Word (.docx, .doc), Excel (.xlsx), PowerPoint (.pptx)",
      dropHint: "Cần kết nối máy chủ AutoSuite (Local / VPS Docker)",
      serverOnly: true,
    },
    pdf2word: {
      title: "Chuyển PDF sang Word (.docx) giữ bảng biểu",
      sub: "Khôi phục bảng, cột và định dạng văn bản bằng máy chủ AutoSuite của bạn.",
      dropHeadline: "Kéo thả tệp PDF cần đổi sang Word (.docx)",
      dropHint: "Cần kết nối máy chủ AutoSuite (Local / VPS Docker)",
      serverOnly: true,
    },
  };

  function updateServerBadges() {
    document.querySelectorAll("[data-server-badge]").forEach((el) => {
      el.hidden = state.serverHealthy;
    });
    if (state.serverHealthy) {
      els.btnOpenServerModal.classList.add("connected");
      els.runtimePillLabel.textContent = "Đã kết nối máy chủ AutoSuite";
    } else {
      els.btnOpenServerModal.classList.remove("connected");
      els.runtimePillLabel.textContent = "Trình duyệt · 100% riêng tư";
    }
    const meta = MODE_META[state.mode] || MODE_META.auto;
    els.serverNeededCard.hidden = !(meta.serverOnly && !state.serverHealthy);
  }

  function setMode(mode) {
    if (!MODE_META[mode]) mode = "auto";
    state.mode = mode;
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
    updateServerBadges();
    renderStagedPanel();
  }

  function computeRoute() {
    const pdfs = state.files.filter((f) => fileKind(f) === "pdf");
    const imgs = state.files.filter((f) => fileKind(f) === "image");
    const offices = state.files.filter((f) => fileKind(f) === "office");

    let op = state.mode;
    let routeLabel = "";
    let error = "";
    let useServer = false;

    if (op === "auto") {
      if (offices.length > 0 && pdfs.length === 0 && imgs.length === 0) {
        op = "office2pdf";
      } else if (imgs.length > 0 && pdfs.length === 0) {
        op = imgs.length > 1 ? "merge_img" : "img2pdf";
      } else if (pdfs.length > 1 && imgs.length === 0) {
        op = "merge_pdf";
      } else if (pdfs.length === 1 && imgs.length === 0) {
        op = "compresspdf";
      } else if (pdfs.length > 0 && imgs.length > 0) {
        error = "Vui lòng chọn riêng tệp PDF hoặc riêng tệp Ảnh trong cùng một lượt xử lý.";
      }
    } else if (op === "merge") {
      if (pdfs.length > 0 && imgs.length === 0) {
        op = "merge_pdf";
        if (pdfs.length < 2) error = "Cần chọn ít nhất 2 tệp PDF để gộp.";
      } else if (imgs.length > 0 && pdfs.length === 0) {
        op = "merge_img";
      } else if (pdfs.length > 0 && imgs.length > 0) {
        error = "Chế độ Ghép chỉ gộp PDF với PDF, hoặc Ảnh với Ảnh.";
      }
    } else if (op === "ocr2pdf") {
      if (imgs.length > 0 && pdfs.length === 0) {
        op = state.imgMergeChoice && imgs.length > 1 ? "merge_img" : "img2pdf";
      } else if (state.serverHealthy && pdfs.length > 0) {
        op = "server_ocr";
        useServer = true;
      } else {
        error = "Chế độ trình duyệt chuyển Ảnh (PNG/JPG/WebP) thành PDF A4. Để OCR PDF scan, hãy kết nối máy chủ AutoSuite.";
      }
    }

    if (op === "office2pdf" || op === "pdf2word") {
      useServer = true;
      if (!state.serverHealthy) {
        error = "Cần kết nối máy chủ AutoSuite (bấm nút 'Trình duyệt · 100% riêng tư' trên thanh tiêu đề) để dùng tính năng này.";
      } else if (op === "office2pdf" && offices.length === 0) {
        error = "Vui lòng chọn tệp Word / Excel / PowerPoint.";
      } else if (op === "pdf2word" && pdfs.length === 0) {
        error = "Vui lòng chọn tệp PDF để chuyển sang Word (.docx).";
      }
    }

    if (op === "compresspdf" || op === "splitpdf" || op === "pdf2img") {
      if (pdfs.length === 0 && state.files.length > 0) {
        error = "Chế độ này chỉ nhận tệp PDF (.pdf).";
      }
    }

    const labelMap = {
      merge_pdf: `Ghép ${pdfs.length} tệp PDF → 1 PDF`,
      merge_img: `Ghép ${imgs.length} ảnh → 1 PDF chuẩn A4`,
      img2pdf: `Chuyển ${imgs.length} ảnh → PDF chuẩn A4`,
      compresspdf: `Nén tối ưu ${pdfs.length} tệp PDF`,
      splitpdf: `Tách / Xoay trang PDF`,
      pdf2img: `Xuất PDF → Ảnh (${state.imageFormat.toUpperCase()})`,
      office2pdf: `Word / Office → PDF (Máy chủ AutoSuite)`,
      pdf2word: `PDF → Word giữ bảng (Máy chủ AutoSuite)`,
      server_ocr: `OCR tiếng Việt (Máy chủ AutoSuite)`,
    };
    routeLabel = labelMap[op] || "Sẵn sàng xử lý";

    return {
      op,
      useServer,
      routeLabel,
      error,
      allowReorder: op === "merge_pdf" || op === "merge_img",
      showCompress: op === "compresspdf",
      showSplit: op === "splitpdf",
      showImgFmt: op === "pdf2img",
      showImgMerge: state.mode === "ocr2pdf" && imgs.length > 1,
      showMergedName: op === "merge_pdf" || op === "merge_img",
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
    els.stagedTotalSize.textContent = `${state.files.length} tệp · ${formatBytes(totalBytes)}`;

    if (route.error) {
      els.validationBanner.textContent = route.error;
      els.validationBanner.hidden = false;
    } else {
      els.validationBanner.hidden = true;
    }

    els.optCompressLevel.hidden = !route.showCompress;
    els.optSplitControls.hidden = !route.showSplit;
    els.optImgFormat.hidden = !route.showImgFmt;
    els.optImageMerge.hidden = !route.showImgMerge;
    els.optMergedNameWrap.hidden = !route.showMergedName;
    els.routeOptionsBar.hidden = !(
      route.showCompress || route.showSplit || route.showImgFmt || route.showImgMerge || route.showMergedName
    );
    els.reorderHint.hidden = !route.allowReorder || state.files.length < 2;

    els.stagedFileList.textContent = "";
    state.files.forEach((file, idx) => {
      const li = document.createElement("li");
      li.className = "staged-item";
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

      const kind = fileKind(file);
      if (kind === "image") {
        const url = URL.createObjectURL(file);
        state.objectUrls.push(url);
        const img = document.createElement("img");
        img.className = "staged-thumb";
        img.src = url;
        img.alt = file.name;
        li.appendChild(img);
      } else {
        const badge = document.createElement("span");
        badge.className = `staged-ext-badge ${kind === "pdf" ? "pdf" : "office"}`;
        badge.textContent = (getExt(file.name).slice(1) || "FILE").toUpperCase();
        li.appendChild(badge);
      }

      const info = document.createElement("div");
      info.className = "staged-info";
      const nameEl = document.createElement("div");
      nameEl.className = "staged-name";
      nameEl.textContent = file.name;
      const metaEl = document.createElement("div");
      metaEl.className = "staged-meta";
      metaEl.textContent = formatBytes(file.size);
      info.append(nameEl, metaEl);
      li.appendChild(info);

      const actions = document.createElement("div");
      actions.className = "staged-item-actions";
      if (route.allowReorder && state.files.length > 1) {
        const up = document.createElement("button");
        up.type = "button";
        up.className = "btn-icon";
        up.textContent = "↑";
        up.title = "Di chuyển lên";
        up.disabled = idx === 0;
        up.onclick = () => moveFile(idx, idx - 1);
        const down = document.createElement("button");
        down.type = "button";
        down.className = "btn-icon";
        down.textContent = "↓";
        down.title = "Di chuyển xuống";
        down.disabled = idx === state.files.length - 1;
        down.onclick = () => moveFile(idx, idx + 1);
        actions.append(up, down);
      }
      const rm = document.createElement("button");
      rm.type = "button";
      rm.className = "btn-icon";
      rm.textContent = "✕";
      rm.title = "Bỏ tệp này";
      rm.onclick = () => {
        state.files.splice(idx, 1);
        renderStagedPanel();
      };
      actions.appendChild(rm);
      li.appendChild(actions);
      els.stagedFileList.appendChild(li);
    });

    els.btnStartConvert.disabled = Boolean(route.error) || state.files.length === 0;
  }

  function addFiles(fileList) {
    const incoming = Array.from(fileList || []);
    if (!incoming.length) return;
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

  function updateProgress(pct, headline, subtext) {
    const clamped = Math.max(4, Math.min(100, Math.round(pct)));
    els.progressPct.textContent = `${clamped}%`;
    els.progressFill.style.width = `${clamped}%`;
    els.progressOuter.setAttribute("aria-valuenow", String(clamped));
    if (headline) els.progressHeadline.textContent = headline;
    if (subtext) els.progressSub.textContent = subtext;
  }

  function parsePageRanges(spec, totalPages) {
    const clean = (spec || "").trim();
    if (!clean) {
      return Array.from({ length: totalPages }, (_, i) => i);
    }
    const indices = [];
    for (const rawPart of clean.split(",")) {
      const part = rawPart.trim();
      if (!part) continue;
      if (part.includes("-")) {
        const [aRaw, bRaw] = part.split("-").map((x) => parseInt(x.trim(), 10));
        if (Number.isNaN(aRaw) || Number.isNaN(bRaw)) continue;
        const step = aRaw <= bRaw ? 1 : -1;
        for (let p = aRaw; step > 0 ? p <= bRaw : p >= bRaw; p += step) {
          if (p >= 1 && p <= totalPages) indices.push(p - 1);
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

  async function imageFileToJpegBytes(file) {
    const url = URL.createObjectURL(file);
    try {
      const img = await new Promise((resolve, reject) => {
        const i = new Image();
        i.onload = () => resolve(i);
        i.onerror = () => reject(new Error(`Không đọc được ảnh ${file.name}`));
        i.src = url;
      });
      const w = img.naturalWidth || img.width;
      const h = img.naturalHeight || img.height;
      const maxDim = 2400;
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
      const blob = await new Promise((res) => canvas.toBlob(res, "image/jpeg", 0.9));
      const bytes = new Uint8Array(await blob.arrayBuffer());
      return { bytes, width: cw, height: ch };
    } finally {
      URL.revokeObjectURL(url);
    }
  }

  async function addImagePageA4(pdfDoc, file) {
    const { bytes, width, height } = await imageFileToJpegBytes(file);
    const embedded = await pdfDoc.embedJpg(bytes);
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
  }

  async function runBrowserEngine(route) {
    const results = [];
    const { op } = route;

    if (op === "merge_pdf") {
      updateProgress(12, "Đang nạp bộ ghép PDF…", "Xử lý trực tiếp trên trình duyệt.");
      const { PDFDocument } = await ensurePdfLib();
      const merged = await PDFDocument.create();
      let totalPages = 0;
      for (let i = 0; i < state.files.length; i++) {
        if (state.cancelled) throw new Error("CANCELLED");
        const f = state.files[i];
        updateProgress(15 + (i / state.files.length) * 75, `Đang ghép ${f.name}…`, `Tệp ${i + 1}/${state.files.length}`);
        const src = await PDFDocument.load(await f.arrayBuffer(), { ignoreEncryption: true });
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

    if (op === "merge_img" || op === "img2pdf") {
      updateProgress(12, "Đang chuẩn bị trang A4…", "Tự căn chỉnh chiều dọc / ngang theo ảnh.");
      const { PDFDocument } = await ensurePdfLib();
      if (op === "merge_img") {
        const doc = await PDFDocument.create();
        for (let i = 0; i < state.files.length; i++) {
          if (state.cancelled) throw new Error("CANCELLED");
          updateProgress(15 + (i / state.files.length) * 75, `Đang thêm ảnh ${i + 1}/${state.files.length}…`, state.files[i].name);
          await addImagePageA4(doc, state.files[i]);
        }
        const outBytes = await doc.save({ useObjectStreams: true });
        const rawName = cleanStem(stripExt(els.inputMergedName.value || "Anh-gop-A4.pdf"));
        results.push({
          id: "out-0",
          name: `${rawName}.pdf`,
          ext: ".pdf",
          kind: "pdf",
          blob: new Blob([outBytes], { type: "application/pdf" }),
          pages: state.files.length,
          detail: `${state.files.length} ảnh chuẩn khổ A4`,
        });
      } else {
        for (let i = 0; i < state.files.length; i++) {
          if (state.cancelled) throw new Error("CANCELLED");
          const f = state.files[i];
          updateProgress(15 + (i / state.files.length) * 80, `Đang chuyển ${f.name} → PDF A4…`, `Tệp ${i + 1}/${state.files.length}`);
          const doc = await PDFDocument.create();
          await addImagePageA4(doc, f);
          const outBytes = await doc.save({ useObjectStreams: true });
          results.push({
            id: `out-${i}`,
            name: `${cleanStem(stripExt(f.name))}.pdf`,
            ext: ".pdf",
            kind: "pdf",
            blob: new Blob([outBytes], { type: "application/pdf" }),
            pages: 1,
            detail: "Chuẩn khổ A4",
          });
        }
      }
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
        updateProgress(15 + (i / state.files.length) * 78, `Đang nén ${f.name}…`, strong ? "Chế độ nén mạnh" : "Tối ưu cấu trúc PDF");
        const buf = await f.arrayBuffer();
        let outBytes;
        let pageCount = 1;

        if (!strong) {
          const doc = await PDFDocument.load(buf, { ignoreEncryption: true });
          pageCount = doc.getPageCount();
          outBytes = await doc.save({ useObjectStreams: true, objectsPerTick: 50 });
        } else {
          const pdf = await pdfjsLib.getDocument({ data: new Uint8Array(buf) }).promise;
          pageCount = pdf.numPages;
          const outDoc = await PDFDocument.create();
          for (let p = 1; p <= pageCount; p++) {
            if (state.cancelled) throw new Error("CANCELLED");
            updateProgress(15 + ((p - 1) / pageCount) * 78, `Đang nén trang ${p}/${pageCount}…`, f.name);
            const page = await pdf.getPage(p);
            const viewport = page.getViewport({ scale: 1.25 });
            const canvas = document.createElement("canvas");
            canvas.width = Math.round(viewport.width);
            canvas.height = Math.round(viewport.height);
            await page.render({ canvasContext: canvas.getContext("2d"), viewport }).promise;
            const jpgBlob = await new Promise((res) => canvas.toBlob(res, "image/jpeg", 0.68));
            const jpgImg = await outDoc.embedJpg(new Uint8Array(await jpgBlob.arrayBuffer()));
            const origVp = page.getViewport({ scale: 1.0 });
            const newPage = outDoc.addPage([origVp.width, origVp.height]);
            newPage.drawImage(jpgImg, { x: 0, y: 0, width: origVp.width, height: origVp.height });
          }
          outBytes = await outDoc.save({ useObjectStreams: true });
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
      return results;
    }

    if (op === "splitpdf") {
      const { PDFDocument, degrees } = await ensurePdfLib();
      const rangeStr = els.inputPageRanges.value;
      const rotDeg = parseInt(els.selectRotation.value || "0", 10) || 0;
      const splitEach = els.chkSplitEach.checked;

      for (let i = 0; i < state.files.length; i++) {
        if (state.cancelled) throw new Error("CANCELLED");
        const f = state.files[i];
        updateProgress(20 + (i / state.files.length) * 70, `Đang tách / xoay ${f.name}…`, "Đang xử lý từng trang");
        const src = await PDFDocument.load(await f.arrayBuffer(), { ignoreEncryption: true });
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
      return results;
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
        const pdf = await pdfjsLib.getDocument({ data: new Uint8Array(await f.arrayBuffer()) }).promise;
        for (let p = 1; p <= pdf.numPages; p++) {
          if (state.cancelled) throw new Error("CANCELLED");
          updateProgress(15 + ((p - 1) / pdf.numPages) * 80, `Đang xuất trang ${p}/${pdf.numPages} → ${state.imageFormat.toUpperCase()}…`, f.name);
          const page = await pdf.getPage(p);
          const vp = page.getViewport({ scale: 2.0 });
          const canvas = document.createElement("canvas");
          canvas.width = Math.round(vp.width);
          canvas.height = Math.round(vp.height);
          const ctx = canvas.getContext("2d");
          ctx.fillStyle = "#ffffff";
          ctx.fillRect(0, 0, canvas.width, canvas.height);
          await page.render({ canvasContext: ctx, viewport: vp }).promise;
          const blob = await new Promise((res) => canvas.toBlob(res, mime, 0.92));
          results.push({
            id: `out-${outIdx++}`,
            name: `${base}-trang-${String(p).padStart(2, "0")}${ext}`,
            ext,
            kind: "img",
            blob,
            pages: 1,
            detail: `${canvas.width}×${canvas.height}px · ${state.imageFormat.toUpperCase()}`,
          });
        }
      }
      return results;
    }

    throw new Error("Chế độ xử lý không hỗ trợ trên trình duyệt.");
  }

  async function runServerEngine(route) {
    const fd = new FormData();
    state.files.forEach((f) => fd.append("files", f));
    if (route.op === "pdf2word") {
      fd.append("target_format", "docx");
      fd.append("word_mode", "layout");
    } else if (route.op === "office2pdf") {
      fd.append("target_format", "pdf");
    } else {
      fd.append("target_format", "pdf");
      fd.append("ocr_language", "vie+eng");
    }

    updateProgress(20, "Đang gửi tệp lên máy chủ AutoSuite…", state.serverUrl);
    const res = await fetch(`${state.serverUrl}/api/jobs`, {
      method: "POST",
      body: fd,
    });
    const job = await res.json();
    if (!res.ok) throw new Error(job.error || "Máy chủ AutoSuite không thể tạo tác vụ.");
    state.serverJobId = job.job_id;

    // Poll until complete
    while (true) {
      if (state.cancelled) {
        try { await fetch(`${state.serverUrl}/api/jobs/${job.job_id}`, { method: "DELETE" }); } catch (_) {}
        throw new Error("CANCELLED");
      }
      const r = await fetch(`${state.serverUrl}/api/jobs/${job.job_id}`);
      const snap = await r.json();
      const total = Math.max(1, snap.progress_total || 1);
      const done = snap.progress_completed || 0;
      updateProgress(25 + (done / total) * 65, snap.progress_current_file || "Máy chủ AutoSuite đang xử lý…", `${done}/${total} tệp`);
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
        return results;
      }
      if (snap.status === "failed" || snap.status === "cancelled") {
        throw new Error(snap.error_message || "Xử lý trên máy chủ thất bại.");
      }
      await new Promise((r2) => setTimeout(r2, 700));
    }
  }

  async function startProcessing() {
    const route = computeRoute();
    if (route.error || !state.files.length) {
      showToast(route.error || "Vui lòng chọn tệp trước.");
      return;
    }

    state.cancelled = false;
    state.serverJobId = null;
    revokeOutputUrls();
    showView("converting");
    state.startedAt = performance.now();
    clearInterval(state.elapsedTimer);
    state.elapsedTimer = setInterval(() => {
      els.progressElapsed.textContent = `${((performance.now() - state.startedAt) / 1000).toFixed(1)}s`;
    }, 120);
    updateProgress(6, "Đang khởi động…", route.routeLabel);

    try {
      const results = route.useServer ? await runServerEngine(route) : await runBrowserEngine(route);
      clearInterval(state.elapsedTimer);
      state.elapsedSec = (performance.now() - state.startedAt) / 1000;
      results.forEach((r) => {
        r.blobUrl = URL.createObjectURL(r.blob);
      });
      state.outputs = results;
      renderDownloadView();
      showView("download");
    } catch (err) {
      clearInterval(state.elapsedTimer);
      if (err && err.message === "CANCELLED") {
        showToast("Đã hủy xử lý.");
      } else {
        showToast((err && err.message) || "Có lỗi khi xử lý tài liệu.");
      }
      showView("upload");
    }
  }

  function renderDownloadView() {
    els.downloadIssues.hidden = true;
    els.singleSaveFeedback.hidden = true;
    const outputs = state.outputs;
    const elapsedText = `Hoàn tất trong ${state.elapsedSec.toFixed(1)}s`;
    const isSingle = outputs.length === 1;
    const hasChatPdf = outputs.some((o) => o.kind === "pdf");

    els.optionalDrawers.hidden = outputs.length === 0;
    els.drawerPreview.open = false;
    els.drawerDocChat.hidden = !hasChatPdf;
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
      if (out.kind === "pdf") {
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

      els.btnSingleQuickChat.hidden = out.kind !== "pdf";
      els.btnSingleQuickChat.onclick = () => {
        els.drawerDocChat.open = true;
        els.drawerDocChat.scrollIntoView({ behavior: "smooth", block: "nearest" });
        els.inputDocChat.focus();
      };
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

    const pdfOutputs = outputs.filter((o) => o.kind === "pdf");
    els.selectChatOutput.textContent = "";
    pdfOutputs.forEach((o) => {
      const opt = document.createElement("option");
      opt.value = o.id;
      opt.textContent = o.name;
      els.selectChatOutput.appendChild(opt);
    });
    els.docChatFileRow.hidden = pdfOutputs.length <= 1;
    resetChatMessages();
  }

  function renderPreview() {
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
      const iframe = document.createElement("iframe");
      iframe.className = "preview-iframe";
      iframe.src = out.blobUrl;
      iframe.title = out.name;
      els.previewContainer.appendChild(iframe);
    } else {
      const note = document.createElement("div");
      note.className = "muted-meta";
      note.textContent = "Tệp Word (.docx) đã sẵn sàng tải xuống.";
      els.previewContainer.appendChild(note);
    }
  }

  // Client-side PDF Document Q&A & Summarization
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
    "gi", "nao", "bao", "nhieu", "file", "tep", "pdf", "the", "and", "for", "with",
  ]);

  function tokenize(text) {
    return (foldAscii(text).match(/[a-z0-9]+/g) || []).filter((w) => w.length >= 2 && !STOPWORDS.has(w));
  }

  async function extractPdfPages(out) {
    if (state.outputPagesCache.has(out.id)) return state.outputPagesCache.get(out.id);
    const pdfjsLib = await ensurePdfJs();
    const pdf = await pdfjsLib.getDocument({ data: new Uint8Array(await out.blob.arrayBuffer()) }).promise;
    const maxPages = Math.min(pdf.numPages, 60);
    const pages = [];
    for (let p = 1; p <= maxPages; p++) {
      const page = await pdf.getPage(p);
      const tc = await page.getTextContent();
      const lines = [];
      let curY = null;
      let buf = [];
      for (const item of tc.items) {
        const txt = (item.str || "").trim();
        if (!txt) continue;
        const y = item.transform ? Math.round(item.transform[5]) : curY;
        if (curY !== null && Math.abs(y - curY) > 6 && buf.length) {
          lines.push(buf.join(" "));
          buf = [];
        }
        curY = y;
        buf.push(txt);
      }
      if (buf.length) lines.push(buf.join(" "));
      const text = lines.join("\n").trim();
      if (text) pages.push({ pageNum: p, text });
    }
    state.outputPagesCache.set(out.id, pages);
    return pages;
  }

  function answerQuestionClient(docName, pages, question) {
    if (!pages.length) {
      return `Tệp **${docName}** chưa có lớp chữ (PDF dạng ảnh). Hãy kết nối máy chủ AutoSuite để chạy OCR tiếng Việt trước khi hỏi đáp nội dung.`;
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
        return `Các mục & điều khoản tìm thấy trong **${docName}**:\n\n` +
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
    hint.textContent = "Chọn 1 gợi ý nhanh phía trên hoặc nhập từ khóa/câu hỏi — trích dẫn trực tiếp số trang ngay trên trình duyệt.";
    els.docChatMessages.appendChild(hint);
  }

  function addChatBubble(role, text, meta) {
    const hint = els.docChatMessages.querySelector(".chat-empty-hint");
    if (hint) hint.remove();
    const b = document.createElement("div");
    b.className = `chat-bubble ${role}`;
    if (role === "assistant") {
      const m = document.createElement("div");
      m.className = "chat-bubble-meta";
      m.textContent = meta || "Trích xuất nhanh trực tiếp";
      b.appendChild(m);
    }
    const body = document.createElement("div");
    if (role === "user") body.textContent = text;
    else renderSafeChat(body, text);
    b.appendChild(body);
    els.docChatMessages.appendChild(b);
    els.docChatMessages.scrollTop = els.docChatMessages.scrollHeight;
    return body;
  }

  async function handleChatAsk(rawQuestion) {
    const q = String(rawQuestion || "").trim();
    if (!q) return;
    const id = els.selectChatOutput.value;
    const out = state.outputs.find((o) => o.id === id) || state.outputs.find((o) => o.kind === "pdf");
    if (!out) return;

    els.inputDocChat.value = "";
    addChatBubble("user", q);
    const body = addChatBubble("assistant", "Đang đọc các trang PDF…", "Trích xuất nhanh trên trình duyệt");
    try {
      const pages = await extractPdfPages(out);
      const reply = answerQuestionClient(out.name, pages, q);
      renderSafeChat(body, reply);
      els.docChatMessages.scrollTop = els.docChatMessages.scrollHeight;
    } catch (err) {
      body.textContent = "Không thể trích xuất chữ từ PDF này (có thể PDF được mã hóa).";
    }
  }

  // Server Connection Modal
  function openServerModal() {
    els.inputServerUrl.value = state.serverUrl || "http://127.0.0.1:8501";
    els.serverModalStatus.hidden = true;
    els.btnDisconnectServer.hidden = !state.serverHealthy;
    els.serverModal.hidden = false;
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
      updateServerBadges();
      renderStagedPanel();
      if (!silent) {
        els.serverModalStatus.className = "modal-status ok";
        els.serverModalStatus.textContent = `✓ Kết nối thành công tới ${clean}! Word ↔ PDF & OCR đã được mở khóa.`;
        els.serverModalStatus.hidden = false;
        els.btnDisconnectServer.hidden = false;
      }
      return true;
    } catch (_) {
      state.serverHealthy = false;
      updateServerBadges();
      if (!silent) {
        els.serverModalStatus.className = "modal-status err";
        els.serverModalStatus.textContent =
          "Không kết nối được. Hãy chắc chắn máy chủ đang chạy và đã bật OFFICEFLOW_CORS_ORIGINS=https://danghuu102.github.io";
        els.serverModalStatus.hidden = false;
      }
      return false;
    }
  }

  // Event Wiring
  document.querySelectorAll(".tool-tab").forEach((btn) => {
    btn.addEventListener("click", () => setMode(btn.dataset.mode));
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
  els.btnClearFiles.addEventListener("click", () => {
    state.files = [];
    renderStagedPanel();
  });
  els.btnStartConvert.addEventListener("click", startProcessing);
  els.btnCancelJob.addEventListener("click", () => {
    state.cancelled = true;
  });
  els.btnConvertAnother.addEventListener("click", () => {
    revokeOutputUrls();
    state.files = [];
    renderStagedPanel();
    showView("upload");
  });
  els.brandHome.addEventListener("click", (ev) => {
    ev.preventDefault();
    revokeOutputUrls();
    state.files = [];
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

  // Server Modal Events
  els.btnOpenServerModal.addEventListener("click", openServerModal);
  els.btnConnectFromCard.addEventListener("click", openServerModal);
  els.btnSwitchBrowserTool.addEventListener("click", () => setMode("merge"));
  els.btnCloseServerModal.addEventListener("click", () => { els.serverModal.hidden = true; });
  els.serverModal.addEventListener("click", (ev) => {
    if (ev.target === els.serverModal) els.serverModal.hidden = true;
  });
  els.btnTestConnectServer.addEventListener("click", () => testAndSaveServerUrl(els.inputServerUrl.value, false));
  els.btnDisconnectServer.addEventListener("click", () => {
    state.serverUrl = "";
    state.serverHealthy = false;
    localStorage.removeItem("autosuite_server_url");
    updateServerBadges();
    renderStagedPanel();
    els.serverModal.hidden = true;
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
  window.addEventListener("drop", (ev) => {
    ev.preventDefault();
    dragDepth = 0;
    els.dragOverlay.hidden = true;
    if (ev.dataTransfer && ev.dataTransfer.files && ev.dataTransfer.files.length) {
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
    for (const item of items) {
      if (item.kind === "file") {
        const f = item.getAsFile();
        if (f) pasted.push(new File([f], f.name || `anh-dan-${Date.now()}.png`, { type: f.type || "image/png" }));
      }
    }
    if (pasted.length) {
      ev.preventDefault();
      addFiles(pasted);
      showToast(`Đã dán ${pasted.length} ảnh từ bộ nhớ tạm!`);
    }
  });

  // Init saved server URL silently
  try {
    const saved = localStorage.getItem("autosuite_server_url");
    if (saved) testAndSaveServerUrl(saved, true);
  } catch (_) {}

  setMode("auto");
})();
