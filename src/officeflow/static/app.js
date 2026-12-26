(() => {
  "use strict";

  let MAX_FILES = 20;
  let MAX_SINGLE_BYTES = 100 * 1024 * 1024;
  let MAX_BATCH_BYTES = 500 * 1024 * 1024;

  let OFFICE_EXTS = new Set([
    ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".odt", ".ods", ".odp", ".rtf",
  ]);
  let IMAGE_EXTS = new Set([
    ".png", ".jpg", ".jpeg", ".jfif", ".webp", ".heic", ".heif", ".tif", ".tiff", ".bmp",
  ]);
  const REJECTED_MACRO = new Set([".docm", ".xlsm", ".pptm"]);
  const REJECTED_IMAGES = new Set([".gif"]);

  const MIME_PDF = "application/pdf";
  const MIME_DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document";
  const MIME_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
  const MIME_PNG = "image/png";
  const MIME_JPEG = "image/jpeg";

  const state = {
    mode: "auto", // auto | office2pdf | pdf2word | ocr2pdf | merge | compresspdf | splitpdf | pdf2img
    pdfRouteChoice: "docx", // docx | pdf
    wordMode: "layout", // layout | ocr_text
    compressLevel: "balanced", // balanced | strong
    imageFormat: "png", // png | jpg
    securityAction: "protect_pdf", // protect_pdf | unlock_pdf
    imgMergeChoice: false,
    ocrLanguage: "vie",
    mergedPdfName: "Anh-gop.pdf",
    capabilities: { libreoffice_ready: true, ocr_ready: true, heic_ready: true, require_auth: true },
    files: [],
    lastSubmittedFiles: [],
    objectUrls: [],
    dragSrcIndex: -1,
    activeXhr: null,
    activeSse: null,
    pollTimer: null,
    finishTimer: null,
    elapsedTimer: null,
    autostartTimer: null,
    isSubmitting: false,
    convertStartedAt: 0,
    currentJob: null,
    parentJobId: "",
    previewLoadedFor: "",
    aiModelsLoaded: false,
    aiCloudConfigured: false,
    patchDebounce: null,
    pendingPatchArgs: null,
    user: null,
    authChecked: false,
    chatStatus: null,
    chatJobKey: "",
    chatHistory: [],
    chatAbort: null,
    chatStreaming: false,
  };

  const $ = (id) => document.getElementById(id);

  const els = {
    dragOverlay: $("drag-overlay"),
    chkAutostart: $("chk-autostart"),
    stepperBar: $("stepper-bar"),
    step1: $("step-pill-1"),
    step2: $("step-pill-2"),
    step3: $("step-pill-3"),
    toolBarWrap: $("tool-bar-wrap"),
    capabilityBanner: $("capability-banner"),
    authRequiredBanner: $("auth-required-banner"),
    btnThemeToggle: $("btn-theme-toggle"),
    toast: $("global-toast"),
    viewHome: $("view-home"),
    topbarNav: $("topbar-nav"),
    navLinkHome: $("nav-link-home"),
    navLinkTools: $("nav-link-tools"),
    navLinkAi: $("nav-link-ai"),
    btnHomeStart: $("btn-home-start"),
    btnHomePickFile: $("btn-home-pick-file"),
    btnHomeOpenAi: $("btn-home-open-ai"),
    btnHomeOpenAiLabel: $("btn-home-open-ai-label"),
    btnHomeSignup: $("btn-home-signup"),
    btnHomeAiCta: $("btn-home-ai-cta"),
    btnHomeAiCtaLabel: $("btn-home-ai-cta-label"),
    btnHomeBandStart: $("btn-home-band-start"),
    homeGuestCtaBand: $("home-guest-cta-band"),
    homeHubTitle: $("home-hub-title"),
    homeHubSub: $("home-hub-sub"),
    homeToolSearch: $("home-tool-search"),
    homeCatBar: $("home-cat-bar"),
    homeToolsGrid: $("home-tools-grid"),
    homeToolsEmpty: $("home-tools-empty"),
    authContextNotice: $("auth-context-notice"),
    floatingChatRoot: $("floating-chat-root"),
    viewUpload: $("view-upload"),
    viewConverting: $("view-converting"),
    viewDownload: $("view-download"),
    viewAuth: $("view-auth"),
    viewAccount: $("view-account"),
    viewAdmin: $("view-admin"),
    authGuestControls: $("auth-guest-controls"),
    authUserControls: $("auth-user-controls"),
    navUserAvatar: $("nav-user-avatar"),
    navUserName: $("nav-user-name"),
    navUserRole: $("nav-user-role"),
    navBtnAdmin: $("nav-btn-admin"),
    navBtnLogout: $("nav-btn-logout"),
    guestHistoryNudge: $("guest-history-nudge"),
    tabAuthLogin: $("tab-auth-login"),
    tabAuthSignup: $("tab-auth-signup"),
    authErrorBox: $("auth-error-box"),
    authSuccessBox: $("auth-success-box"),
    formLogin: $("form-login"),
    loginIdentifier: $("login-identifier"),
    loginPassword: $("login-password"),
    loginRemember: $("login-remember"),
    btnSubmitLogin: $("btn-submit-login"),
    errLoginIdentifier: $("err-login-identifier"),
    errLoginPassword: $("err-login-password"),
    formSignup: $("form-signup"),
    signupSmtpWarning: $("signup-smtp-warning"),
    signupUsername: $("signup-username"),
    signupEmail: $("signup-email"),
    btnSendSignupOtp: $("btn-send-signup-otp"),
    signupOtpField: $("signup-otp-field"),
    signupOtpCode: $("signup-otp-code"),
    errSignupOtp: $("err-signup-otp"),
    signupPassword: $("signup-password"),
    signupConfirm: $("signup-confirm"),
    btnSubmitSignup: $("btn-submit-signup"),
    errSignupUsername: $("err-signup-username"),
    errSignupEmail: $("err-signup-email"),
    errSignupPassword: $("err-signup-password"),
    errSignupConfirm: $("err-signup-confirm"),
    formForgot: $("form-forgot"),
    forgotSmtpWarning: $("forgot-smtp-warning"),
    forgotEmail: $("forgot-email"),
    btnSendForgotOtp: $("btn-send-forgot-otp"),
    forgotOtpCode: $("forgot-otp-code"),
    forgotNewPw: $("forgot-new-password"),
    forgotConfirmPw: $("forgot-confirm-password"),
    btnSubmitForgot: $("btn-submit-forgot"),
    errForgotEmail: $("err-forgot-email"),
    errForgotOtp: $("err-forgot-otp"),
    errForgotNewPw: $("err-forgot-new-pw"),
    errForgotConfirmPw: $("err-forgot-confirm-pw"),
    accountAvatarLg: $("account-avatar-lg"),
    accountUsername: $("account-username"),
    accountRoleBadge: $("account-role-badge"),
    accountEmail: $("account-email"),
    accountCreated: $("account-created"),
    btnAccountLogout: $("btn-account-logout"),
    btnRefreshHistory: $("btn-refresh-history"),
    btnClearHistory: $("btn-clear-history"),
    accountStatsStrip: $("account-stats-strip"),
    accStatRuns: $("acc-stat-runs"),
    accStatFiles: $("acc-stat-files"),
    accStatBytes: $("acc-stat-bytes"),
    accountHistorySearchWrap: $("account-history-search-wrap"),
    accountHistorySearch: $("account-history-search"),
    adminUserSearch: $("admin-user-search"),
    historyLoading: $("history-loading"),
    historyEmpty: $("history-empty"),
    historySearchEmpty: $("history-search-empty"),
    historyList: $("history-list"),
    adminSearchEmpty: $("admin-search-empty"),
    formChangePw: $("form-change-pw"),
    pwCurrent: $("pw-current"),
    pwNew: $("pw-new"),
    pwConfirm: $("pw-confirm"),
    pwChangeMsg: $("pw-change-msg"),
    btnSavePw: $("btn-save-pw"),
    adminForbiddenCard: $("admin-forbidden-card"),
    adminPanelCard: $("admin-panel-card"),
    adminDefaultPwAlert: $("admin-default-pw-alert"),
    adminStatsGrid: $("admin-stats-grid"),
    statUsers: $("stat-users"),
    statUsersSub: $("stat-users-sub"),
    statJobs: $("stat-jobs"),
    statBytesSub: $("stat-bytes-sub"),
    statRam: $("stat-ram"),
    statActiveSub: $("stat-active-sub"),
    statEngines: $("stat-engines"),
    statAiSub: $("stat-ai-sub"),
    chkAdminRequireAuth: $("chk-admin-require-auth"),
    chkAdminAllowReg: $("chk-admin-allow-reg"),
    chkAdminRequireOtp: $("chk-admin-require-otp"),
    adminSmtpStatus: $("admin-smtp-status"),
    formAdminSmtp: $("form-admin-smtp"),
    smtpUser: $("smtp-user"),
    smtpPass: $("smtp-pass"),
    smtpFromName: $("smtp-from-name"),
    smtpHost: $("smtp-host"),
    smtpPort: $("smtp-port"),
    smtpTestTo: $("smtp-test-to"),
    btnSaveSmtp: $("btn-save-smtp"),
    btnTestSmtp: $("btn-test-smtp"),
    adminSmtpMsg: $("admin-smtp-msg"),
    adminAiStatus: $("admin-ai-status"),
    formAdminAi: $("form-admin-ai"),
    aiCfgBaseUrl: $("ai-cfg-base-url"),
    aiCfgModel: $("ai-cfg-model"),
    aiCfgApiKey: $("ai-cfg-api-key"),
    btnSaveAiCfg: $("btn-save-ai-cfg"),
    btnTestAiCfg: $("btn-test-ai-cfg"),
    btnClearAiCfg: $("btn-clear-ai-cfg"),
    adminAiMsg: $("admin-ai-msg"),
    btnRefreshAdmin: $("btn-refresh-admin"),
    formAdminCreateUser: $("form-admin-create-user"),
    adminNewUsername: $("admin-new-username"),
    adminNewEmail: $("admin-new-email"),
    adminNewPassword: $("admin-new-password"),
    adminNewRole: $("admin-new-role"),
    btnAdminCreateUser: $("btn-admin-create-user"),
    adminCreateMsg: $("admin-create-msg"),
    adminAuditEmpty: $("admin-audit-empty"),
    adminAuditList: $("admin-audit-list"),
    btnMoreTools: $("btn-more-tools"),
    moreToolsLabel: $("more-tools-label"),
    moreToolsMenu: $("more-tools-menu"),
    fabAiChat: $("fab-ai-chat"),
    fchatPanel: $("floating-chat-panel"),
    fchatSubtitle: $("fchat-subtitle"),
    btnFchatClear: $("btn-fchat-clear"),
    btnFchatClose: $("btn-fchat-close"),
    fchatDocPill: $("fchat-doc-pill"),
    fchatDocName: $("fchat-doc-name"),
    btnFchatDetach: $("btn-fchat-detach"),
    fchatCloudWrap: $("fchat-cloud-wrap"),
    chkFchatCloudConsent: $("chk-fchat-cloud-consent"),
    fchatChips: $("fchat-chips"),
    fchatMessages: $("fchat-messages"),
    formFchat: $("form-fchat"),
    fchatFileInput: $("fchat-file-input"),
    btnFchatAttach: $("btn-fchat-attach"),
    inputFchat: $("input-fchat"),
    btnFchatSend: $("btn-fchat-send"),
    btnFchatStop: $("btn-fchat-stop"),
    adminUsersTbody: $("admin-users-tbody"),
    heroTitle: $("hero-title"),
    heroSub: $("hero-subtitle"),
    dropzone: $("dropzone"),
    dropzoneHeadline: $("dropzone-headline"),
    dropzoneHint: $("dropzone-hint"),
    fileInput: $("file-input"),
    btnPickFiles: $("btn-pick-files"),
    privacyChipText: $("privacy-chip-text"),
    stagedPanel: $("staged-panel"),
    stagedTotalSize: $("staged-total-size"),
    autoRouteChip: $("auto-route-chip"),
    btnRemoveInvalid: $("btn-remove-invalid"),
    btnAddMore: $("btn-add-more"),
    btnClearFiles: $("btn-clear-files"),
    validationBanner: $("validation-banner"),
    smartSwitchBanner: $("smart-switch-banner"),
    routeOptionsBar: $("route-options-bar"),
    optPdfRoute: $("opt-pdf-route"),
    optWordMode: $("opt-word-mode"),
    wordModeNote: $("word-mode-note"),
    optCompressLevel: $("opt-compress-level"),
    optSplitControls: $("opt-split-controls"),
    inputPageRanges: $("input-page-ranges"),
    selectRotation: $("select-rotation"),
    chkSplitEach: $("chk-split-each"),
    optImgFormat: $("opt-img-format"),
    optImageMerge: $("opt-image-merge"),
    optMergedNameWrap: $("opt-merged-name-wrap"),
    inputMergedName: $("input-merged-name"),
    optOcrLang: $("opt-ocr-lang"),
    selectOcrLang: $("select-ocr-lang"),
    optSecurityControls: $("opt-security-controls"),
    inputPdfPassword: $("input-pdf-password"),
    optWatermarkControls: $("opt-watermark-controls"),
    inputWatermarkText: $("input-watermark-text"),
    chkAddPageNumbers: $("chk-add-page-numbers"),
    visualOrganizerBox: $("visual-organizer-box"),
    vpageOverrideNote: $("vpage-override-note"),
    vpageStatus: $("vpage-status"),
    vpageLoading: $("vpage-loading"),
    vpageGrid: $("vpage-grid"),
    btnVpageSelectAll: $("btn-vpage-select-all"),
    btnVpageReset: $("btn-vpage-reset"),
    optSignControls: $("opt-sign-controls"),
    signInkGroup: $("sign-ink-group"),
    btnSignUndo: $("btn-sign-undo"),
    btnSignClear: $("btn-sign-clear"),
    signPanelDraw: $("sign-panel-draw"),
    signPanelType: $("sign-panel-type"),
    signPanelUpload: $("sign-panel-upload"),
    signCanvas: $("sign-canvas"),
    inputSignTyped: $("input-sign-typed"),
    inputSignFile: $("input-sign-file"),
    signUploadPreview: $("sign-upload-preview"),
    signPreviewPage: $("sign-preview-page"),
    signPreviewSlot: $("sign-preview-slot"),
    signPreviewImg: $("sign-preview-img"),
    signPreviewPlaceholder: $("sign-preview-placeholder"),
    selectSignPage: $("select-sign-page"),
    signCustomPageWrap: $("sign-custom-page-wrap"),
    inputSignCustomPage: $("input-sign-custom-page"),
    selectSignPos: $("select-sign-pos"),
    selectSignScale: $("select-sign-scale"),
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
    progressFileList: $("progress-file-list"),
    progressCounter: $("progress-counter"),
    btnCancelJob: $("btn-cancel-job"),
    downloadIssues: $("download-issues-box"),
    batchOutcomeStrip: $("batch-outcome-strip"),
    outStatTotal: $("out-stat-total"),
    outStatOk: $("out-stat-ok"),
    outStatFailWrap: $("out-stat-fail-wrap"),
    outStatFail: $("out-stat-fail"),
    outStatSkipWrap: $("out-stat-skip-wrap"),
    outStatSkip: $("out-stat-skip"),
    emptyCard: $("download-empty-card"),
    btnRetryKeepFiles: $("btn-retry-keep-files"),
    btnRetryEmpty: $("btn-retry-from-empty"),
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
    singleChainStrip: $("single-chain-strip"),
    singleSaveFeedback: $("single-save-feedback"),
    batchCard: $("batch-download-card"),
    batchElapsed: $("batch-elapsed"),
    batchTitle: $("batch-summary-title"),
    batchSub: $("batch-summary-sub"),
    btnBatchZip: $("btn-batch-zip"),
    btnBatchMergePdfs: $("btn-batch-merge-pdfs"),
    btnBatchFolder: $("btn-batch-folder-picker"),
    batchSaveFeedback: $("batch-save-feedback"),
    chkBatchSelectAll: $("chk-batch-select-all"),
    batchSelectAllLabel: $("batch-select-all-label"),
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
    docChatCloudWrap: $("doc-chat-cloud-wrap"),
    chkChatCloudConsent: $("chk-chat-cloud-consent"),
    docChatChips: $("doc-chat-chips"),
    docChatMessages: $("doc-chat-messages"),
    formDocChat: $("form-doc-chat"),
    inputDocChat: $("input-doc-chat"),
    btnChatSend: $("btn-chat-send"),
    btnChatStop: $("btn-chat-stop"),
    drawerAi: $("drawer-ai"),
    aiProvider: $("ai-provider"),
    aiOllamaWrap: $("ai-ollama-model-wrap"),
    aiOllamaModel: $("ai-ollama-model"),
    btnRefreshOllama: $("btn-refresh-ollama"),
    aiOpenaiWrap: $("ai-openai-model-wrap"),
    aiOpenaiModel: $("ai-openai-model"),
    aiConsentWrap: $("ai-cloud-consent-wrap"),
    aiConsent: $("ai-cloud-consent"),
    aiPrompt: $("ai-filter-prompt"),
    aiReviewConfirmWrap: $("ai-review-confirm-wrap"),
    chkAiReviewed: $("chk-ai-reviewed"),
    btnRunAi: $("btn-run-ai"),
    btnApplyAiNames: $("btn-apply-ai-names"),
    aiResultsList: $("ai-results-list"),
    footerBar: $("download-footer-bar"),
    downloadReportLinks: $("download-report-links"),
    chkAdminAdvancedTools: $("chk-admin-advanced-tools"),
    btnConvertAnother: $("btn-convert-another"),
    btnDiscardTemp: $("btn-discard-temp"),
    linkReportCsv: $("link-report-csv"),
    linkReportJson: $("link-report-json"),
    brandHome: $("brand-home"),
    appModal: $("app-modal"),
    appModalForm: $("app-modal-form"),
    appModalTitle: $("app-modal-title"),
    appModalDesc: $("app-modal-desc"),
    appModalBody: $("app-modal-body"),
    appModalErr: $("app-modal-err"),
    appModalCancel: $("app-modal-cancel"),
    appModalConfirm: $("app-modal-confirm"),
  };

  // Accessible In-Page Modal Engine (Replaces window.confirm / window.prompt / window.alert)
  let _activeModalResolve = null;

  function closeAppModal(result = null) {
    const dlg = els.appModal;
    const resFn = _activeModalResolve;
    _activeModalResolve = null;
    if (dlg && dlg.open) {
      try { dlg.close(); } catch (_) {}
    }
    if (resFn) resFn(result);
  }

  if (els.appModal) {
    els.appModal.addEventListener("cancel", (ev) => {
      ev.preventDefault();
      closeAppModal(null);
    });
    els.appModal.addEventListener("click", (ev) => {
      if (ev.target === els.appModal) closeAppModal(null);
    });
  }
  if (els.appModalCancel) {
    els.appModalCancel.addEventListener("click", () => closeAppModal(null));
  }

  function showCustomModal({
    title = "Xác nhận",
    description = "",
    confirmLabel = "Xác nhận",
    cancelLabel = "Hủy",
    hideCancel = false,
    danger = false,
    buildBody = null,
    onSubmit = null,
  }) {
    const dlg = els.appModal;
    if (!dlg || typeof dlg.showModal !== "function") {
      return Promise.resolve(hideCancel ? true : false);
    }
    if (_activeModalResolve) closeAppModal(null);

    els.appModalTitle.textContent = title;
    els.appModalDesc.textContent = description;
    els.appModalDesc.hidden = !description;
    els.appModalBody.innerHTML = "";
    els.appModalErr.textContent = "";
    els.appModalErr.hidden = true;
    els.appModalCancel.textContent = cancelLabel;
    els.appModalCancel.hidden = Boolean(hideCancel);
    els.appModalConfirm.textContent = confirmLabel;
    els.appModalConfirm.className = danger ? "btn btn-danger-solid" : "btn btn-cobalt";

    if (typeof buildBody === "function") {
      buildBody(els.appModalBody);
    }

    return new Promise((resolve) => {
      _activeModalResolve = resolve;
      els.appModalForm.onsubmit = (ev) => {
        ev.preventDefault();
        els.appModalErr.hidden = true;
        if (typeof onSubmit === "function") {
          const out = onSubmit((errText) => {
            els.appModalErr.textContent = errText;
            els.appModalErr.hidden = false;
          });
          if (out === undefined) return;
          closeAppModal(out);
        } else {
          closeAppModal(true);
        }
      };
      dlg.showModal();
      const firstInput = els.appModalBody.querySelector("input, select, textarea");
      setTimeout(() => {
        if (firstInput) firstInput.focus();
        else els.appModalConfirm.focus();
      }, 20);
    });
  }

  function openConfirmModal({ title, message, confirmLabel = "Xác nhận", danger = false }) {
    return showCustomModal({
      title,
      description: message,
      confirmLabel,
      danger,
      onSubmit: () => true,
    }).then((res) => res === true);
  }

  function openChainProtectModal() {
    let pwInput = null;
    return showCustomModal({
      title: "🔒 Đặt mật khẩu bảo vệ PDF (AES-256)",
      description: "Mật khẩu chỉ dùng một lần để mã hóa tệp và không bao giờ lưu trên máy chủ.",
      confirmLabel: "Mã hóa PDF",
      buildBody: (body) => {
        const field = document.createElement("div");
        field.className = "form-field";
        const lbl = document.createElement("label");
        lbl.setAttribute("for", "modal-chain-pdf-pw");
        lbl.textContent = "Mật khẩu bảo vệ (tối thiểu 3 ký tự)";
        const wrap = document.createElement("div");
        wrap.className = "pw-input-wrap";
        pwInput = document.createElement("input");
        pwInput.type = "password";
        pwInput.id = "modal-chain-pdf-pw";
        pwInput.maxLength = 100;
        pwInput.autocomplete = "new-password";
        pwInput.placeholder = "Nhập mật khẩu PDF…";
        const toggleBtn = document.createElement("button");
        toggleBtn.type = "button";
        toggleBtn.className = "btn-pw-toggle";
        toggleBtn.setAttribute("aria-label", "Hiện mật khẩu");
        toggleBtn.setAttribute("aria-pressed", "false");
        toggleBtn.innerHTML = '<svg class="ico-sm" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7-10-7-10-7Z"/><circle cx="12" cy="12" r="3"/></svg>';
        toggleBtn.addEventListener("click", () => {
          const showing = pwInput.type === "password";
          pwInput.type = showing ? "text" : "password";
          toggleBtn.setAttribute("aria-pressed", showing ? "true" : "false");
          toggleBtn.setAttribute("aria-label", showing ? "Ẩn mật khẩu" : "Hiện mật khẩu");
        });
        wrap.append(pwInput, toggleBtn);
        field.append(lbl, wrap);
        body.appendChild(field);
      },
      onSubmit: (showErr) => {
        const val = pwInput ? pwInput.value : "";
        if (!val.trim() || val.trim().length < 3) {
          showErr("Mật khẩu bảo vệ PDF cần có ít nhất 3 ký tự.");
          if (pwInput) pwInput.focus();
          return undefined;
        }
        return val;
      },
    });
  }

  function openChainWatermarkModal() {
    let wmInput = null;
    let numChk = null;
    return showCustomModal({
      title: "✍ Đóng dấu chìm & Đánh số trang",
      description: "Chèn chữ mờ tiếng Việt có dấu lên các trang PDF và tùy chọn đánh số chân trang.",
      confirmLabel: "Áp dụng lên PDF",
      buildBody: (body) => {
        const field = document.createElement("div");
        field.className = "form-field";
        const lbl = document.createElement("label");
        lbl.setAttribute("for", "modal-chain-wm-text");
        lbl.textContent = "Nội dung chữ chìm (để trống nếu chỉ đánh số trang)";
        wmInput = document.createElement("input");
        wmInput.type = "text";
        wmInput.id = "modal-chain-wm-text";
        wmInput.maxLength = 80;
        wmInput.value = "BẢN NHÁP";
        wmInput.placeholder = "VD: BẢN NHÁP · NỘI BỘ";
        field.append(lbl, wmInput);

        const chkLbl = document.createElement("label");
        chkLbl.className = "checkbox-row";
        numChk = document.createElement("input");
        numChk.type = "checkbox";
        numChk.checked = true;
        const span = document.createElement("span");
        span.textContent = "Đánh số trang chân trang (Trang 1 / N)";
        chkLbl.append(numChk, span);

        body.append(field, chkLbl);
      },
      onSubmit: (showErr) => {
        const wm = wmInput ? wmInput.value.trim() : "";
        const addNums = Boolean(numChk && numChk.checked);
        if (!wm && !addNums) {
          showErr("Vui lòng nhập chữ đóng dấu chìm hoặc bật Đánh số trang.");
          if (wmInput) wmInput.focus();
          return undefined;
        }
        return { watermarkText: wm, addPageNumbers: addNums };
      },
    });
  }

  function openTempPasswordModal(username, tempPassword) {
    return showCustomModal({
      title: `🔑 Mật khẩu tạm cho "${username}"`,
      description: "Mật khẩu tạm chỉ hiển thị duy nhất một lần. Hãy sao chép và gửi cho người dùng để đăng nhập và đổi lại.",
      confirmLabel: "Đã lưu, đóng",
      hideCancel: true,
      buildBody: (body) => {
        const box = document.createElement("div");
        box.className = "temp-pw-box";
        const code = document.createElement("code");
        code.className = "temp-pw-code";
        code.textContent = tempPassword;
        const copyBtn = document.createElement("button");
        copyBtn.type = "button";
        copyBtn.className = "btn-mini";
        copyBtn.textContent = "📋 Sao chép";
        copyBtn.addEventListener("click", async () => {
          try {
            await navigator.clipboard.writeText(tempPassword);
            copyBtn.textContent = "✓ Đã chép";
            showToast("✓ Đã sao chép mật khẩu tạm vào bộ nhớ tạm!");
          } catch (_) {
            showToast("Hãy bôi đen mật khẩu ở trên để sao chép.", true);
          }
        });
        box.append(code, copyBtn);
        body.appendChild(box);
      },
      onSubmit: () => true,
    });
  }

  function getExt(name) {
    const idx = (name || "").lastIndexOf(".");
    return idx >= 0 ? name.slice(idx).toLowerCase() : "";
  }

  function stripExt(name, ext) {
    if ((name || "").toLowerCase().endsWith(ext.toLowerCase())) {
      return name.slice(0, -ext.length);
    }
    const idx = (name || "").lastIndexOf(".");
    return idx > 0 ? name.slice(0, idx) : name || "tai-lieu";
  }

  function cleanStemClient(stem) {
    const cleaned = (stem || "")
      .replace(/[<>:"/\\|?*\x00-\x1f]/g, "_")
      .trim()
      .replace(/[. ]+$/g, "");
    return cleaned || "tai-lieu";
  }

  function formatBytes(bytes) {
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  }

  function formatTimer(seconds) {
    const s = Math.max(0, Math.floor(seconds));
    const mm = String(Math.floor(s / 60)).padStart(2, "0");
    const ss = String(s % 60).padStart(2, "0");
    return `${mm}:${ss}`;
  }

  function extBadgeClass(ext) {
    if (ext === ".pdf") return "ext-pdf";
    if ([".doc", ".docx", ".odt", ".rtf"].includes(ext)) return "ext-word";
    if ([".xls", ".xlsx", ".ods"].includes(ext)) return "ext-excel";
    if ([".ppt", ".pptx", ".odp"].includes(ext)) return "ext-ppt";
    if (IMAGE_EXTS.has(ext)) return "ext-img";
    return "";
  }

  function fileKindLabel(kind, ext) {
    if (kind === "pdf") return "PDF";
    if (kind === "image") return `Ảnh ${(ext || "").replace(".", "").toUpperCase() || "IMG"}`;
    if ([".doc", ".docx", ".odt", ".rtf"].includes(ext)) return "Word";
    if ([".xls", ".xlsx", ".ods"].includes(ext)) return "Excel";
    if ([".ppt", ".pptx", ".odp"].includes(ext)) return "PowerPoint";
    return (ext || "Tệp").replace(".", "").toUpperCase();
  }

  function ocrLangLabel(code) {
    const c = String(code || "vie").toLowerCase();
    if (c === "vie") return "Tiếng Việt";
    if (c === "eng") return "Tiếng Anh";
    if (c === "vie+eng") return "Tiếng Việt + Anh";
    return c;
  }

  function updatePrivacyChipCopy() {
    if (!els.privacyChipText) return;
    const h = (location.hostname || "").toLowerCase();
    const isLocal = h === "localhost" || h === "127.0.0.1" || h === "::1" || h.endsWith(".localhost");
    els.privacyChipText.textContent = isLocal
      ? "Xử lý cục bộ tại máy · Không gửi tệp lên mạng"
      : "Xử lý bảo mật tại máy chủ riêng HTTPS · Tự xóa tệp tạm";
  }

  function revokeAllThumbnails() {
    while (state.objectUrls.length) {
      const url = state.objectUrls.pop();
      try { URL.revokeObjectURL(url); } catch (_) {}
    }
  }

  function showToast(msg, isError = false) {
    if (!msg) {
      els.toast.hidden = true;
      return;
    }
    els.toast.textContent = msg;
    els.toast.className = isError ? "toast error" : "toast";
    els.toast.hidden = false;
    clearTimeout(showToast._t);
    showToast._t = setTimeout(() => {
      els.toast.hidden = true;
    }, 5200);
  }

  function setStepIndicator(step) {
    [els.step1, els.step2, els.step3].forEach((el, idx) => {
      const n = idx + 1;
      el.classList.remove("active", "done");
      if (n < step) el.classList.add("done");
      else if (n === step) el.classList.add("active");
    });
  }

  function navigateView(viewName, pushHash = true, jobId = "") {
    if (els.viewHome) els.viewHome.hidden = viewName !== "home";
    els.viewUpload.hidden = viewName !== "upload";
    els.viewConverting.hidden = viewName !== "converting";
    els.viewDownload.hidden = viewName !== "download";
    els.viewAuth.hidden = viewName !== "login" && viewName !== "signup" && viewName !== "forgot";
    els.viewAccount.hidden = viewName !== "account";
    els.viewAdmin.hidden = viewName !== "admin";
    els.toolBarWrap.hidden = viewName !== "upload";

    const isConversionFlow =
      viewName === "upload" || viewName === "converting" || viewName === "download";
    if (els.stepperBar) {
      els.stepperBar.hidden = !isConversionFlow;
    }
    if (els.navLinkHome) {
      els.navLinkHome.classList.toggle("active", viewName === "home");
    }
    if (els.navLinkTools) {
      els.navLinkTools.classList.toggle("active", isConversionFlow);
    }

    if (viewName === "home") {
      if (els.authContextNotice) {
        els.authContextNotice.textContent = "";
        els.authContextNotice.hidden = true;
      }
      if (pushHash && location.hash !== "" && location.hash !== "#home") {
        history.pushState({ view: "home" }, "", "#home");
      }
      window.scrollTo({ top: 0, behavior: "smooth" });
    } else if (viewName === "upload") {
      setStepIndicator(1);
      if (pushHash && location.hash !== "#upload") {
        history.pushState({ view: "upload" }, "", "#upload");
      }
    } else if (viewName === "converting") {
      setStepIndicator(2);
      if (pushHash) {
        history.pushState({ view: "converting" }, "", "#converting");
      }
      window.scrollTo({ top: 0, behavior: "smooth" });
    } else if (viewName === "download") {
      setStepIndicator(3);
      const hashTarget = jobId ? `#download/${jobId}` : "#download";
      if (pushHash && location.hash !== hashTarget) {
        history.replaceState({ view: "download", jobId }, "", hashTarget);
      }
      window.scrollTo({ top: 0, behavior: "smooth" });
    } else if (viewName === "login" || viewName === "signup" || viewName === "forgot") {
      switchAuthTab(viewName);
      const target = `#${viewName}`;
      if (pushHash && location.hash !== target) {
        history.pushState({ view: viewName }, "", target);
      }
      window.scrollTo({ top: 0, behavior: "smooth" });
    } else if (viewName === "account" || viewName === "admin") {
      const target = `#${viewName}`;
      if (pushHash && location.hash !== target) {
        history.pushState({ view: viewName }, "", target);
      }
      window.scrollTo({ top: 0, behavior: "smooth" });
    }
  }

  function getModeMeta(modeName) {
    const allOffice = Array.from(OFFICE_EXTS).join(",");
    const allImages = Array.from(IMAGE_EXTS).join(",");
    const allAccept = `.pdf,${allOffice},${allImages}`;
    const map = {
      auto: {
        title: "Chuyển đổi PDF, Word & Ảnh Scan thông minh",
        sub: "Thả bất kỳ tệp Word (.doc/.docx), Excel, PowerPoint, PDF hoặc Ảnh scan — hệ thống tự nhận diện công cụ chuẩn xác và tải thẳng về máy bạn.",
        accept: allAccept,
        headline: "Kéo & thả mọi tệp vào đây hoặc bấm để chọn tệp",
        hint: "Hỗ trợ .doc, .docx, .xls, .xlsx, .ppt, .pptx, .pdf, .rtf, .odt, .png, .jpg, .webp, .jfif · Hoặc Ctrl+V dán ảnh",
      },
      office2pdf: {
        title: "Chuyển Word, Excel, PowerPoint sang PDF chuẩn",
        sub: "Hỗ trợ đầy đủ .doc, .docx, .xls, .xlsx, .ppt, .pptx, .odt, .rtf — giữ nguyên dàn trang in và xuất PDF tức thì.",
        accept: allOffice,
        headline: "Kéo & thả tệp Word (.doc/.docx), Excel hoặc PowerPoint vào đây",
        hint: "Chấp nhận Word (.doc, .docx, .odt, .rtf), Excel (.xls, .xlsx, .ods), PowerPoint (.ppt, .pptx, .odp)",
      },
      pdf2word: {
        title: "Chuyển PDF sang Word (.docx) — Giữ nguyên bố cục & bảng biểu",
        sub: "Tự động bảo toàn thiết kế slide/ảnh, cấu trúc bảng số liệu và văn bản tiếng Việt từ PDF thường hoặc PDF scan.",
        accept: ".pdf",
        headline: "Kéo & thả tệp PDF cần chuyển sang Word (.docx)",
        hint: "Chấp nhận mọi tệp .pdf — tự động chọn chế độ giữ nguyên bố cục hoặc trích chữ OCR",
      },
      ocr2pdf: {
        title: "Scan / Ảnh → PDF chuẩn A4 có lớp chữ OCR",
        sub: "Tự căn khổ giấy A4 (dọc/ngang), làm thẳng trang nghiêng và tạo lớp chữ tiếng Việt + Anh tìm kiếm, sao chép được.",
        accept: `.pdf,${allImages}`,
        headline: "Kéo & thả ảnh chụp điện thoại, ảnh Zalo hoặc PDF scan vào đây",
        hint: "Hỗ trợ .png, .jpg, .jpeg, .webp, .jfif, .tif, .bmp và .pdf · Dán ảnh trực tiếp bằng Ctrl+V",
      },
      merge: {
        title: "Ghép nhiều PDF hoặc nhiều Ảnh Scan thành 1 PDF",
        sub: "Kéo thả để sắp xếp đúng thứ tự — ghép nhiều tệp PDF tức thì hoặc ghép nhiều ảnh scan thành 1 PDF chuẩn A4 có OCR.",
        accept: `.pdf,${allImages}`,
        headline: "Kéo & thả các tệp PDF hoặc Ảnh cần ghép thành 1 PDF",
        hint: "Hỗ trợ ghép nhiều .pdf hoặc nhiều ảnh (.png, .jpg, .webp, .heic, .tif) · Sắp xếp thứ tự bằng kéo thả",
      },
      compresspdf: {
        title: "Nén PDF giảm dung lượng nhanh gọn",
        sub: "Thu nhỏ dung lượng PDF để nộp hồ sơ trực tuyến (2–5 MB) với tùy chọn Cân bằng giữ nét hoặc Nén mạnh tối đa.",
        accept: ".pdf",
        headline: "Kéo & thả tệp PDF cần nén giảm dung lượng",
        hint: "Chấp nhận tệp .pdf — hiển thị ngay % dung lượng đã giảm sau khi nén",
      },
      splitpdf: {
        title: "Tách trang & Xoay chiều PDF theo ý muốn",
        sub: "Trích xuất đúng khoảng trang cần dùng (vd: 1-3, 5), tách rời từng trang hoặc xoay ngang/dọc 90°/180°/270°.",
        accept: ".pdf",
        headline: "Kéo & thả tệp PDF cần tách trang hoặc xoay chiều",
        hint: "Nhập khoảng trang ví dụ 1-3, 5 hoặc để trống để xoay toàn bộ tài liệu",
      },
      pdf2img: {
        title: "Chuyển PDF sang Ảnh PNG / JPG sắc nét",
        sub: "Xuất từng trang PDF thành ảnh chất lượng cao (200 DPI), tải từng ảnh hoặc tải trọn bộ dạng .ZIP.",
        accept: ".pdf",
        headline: "Kéo & thả tệp PDF cần xuất sang ảnh PNG hoặc JPG",
        hint: "Hỗ trợ xuất PNG sắc nét hoặc JPG nhẹ dung lượng · Xem trước ảnh ngay trên trình duyệt",
      },
      securitypdf: {
        title: "Đặt mật khẩu (AES-256) & Mở khóa tệp PDF",
        sub: "Mã hóa hợp đồng, bảng lương bằng mật khẩu chuẩn AES-256 hoặc gỡ mật khẩu cho tệp PDF hiện có.",
        accept: ".pdf",
        headline: "Kéo & thả tệp PDF cần đặt hoặc mở mật khẩu vào đây",
        hint: "Chỉ nhận tệp .pdf · Mật khẩu chỉ dùng trong lúc xử lý, không bao giờ lưu lại",
      },
      watermarkpdf: {
        title: "Đóng dấu chìm (Watermark) & Đánh số trang PDF",
        sub: "Thêm chữ mờ chéo tiếng Việt (VD: BẢN NHÁP, NỘI BỘ) và/hoặc đánh số trang chân trang Trang 1 / N.",
        accept: ".pdf",
        headline: "Kéo & thả tệp PDF cần đóng dấu chìm hoặc đánh số trang",
        hint: "Hỗ trợ đầy đủ tiếng Việt có dấu · Giữ nguyên độ sắc nét của tài liệu gốc",
      },
      signpdf: {
        title: "Ký điện tử PDF — Vẽ chữ ký, gõ tên hoặc chèn con dấu",
        sub: "Vẽ chữ ký trực tiếp bằng chuột/cảm ứng, gõ chữ ký đẹp hoặc tải ảnh PNG con dấu chèn lên trang PDF bạn chọn.",
        accept: ".pdf",
        headline: "Kéo & thả tệp PDF hợp đồng, đơn từ cần ký điện tử",
        hint: "Chỉ nhận tệp .pdf · Hỗ trợ đặt chữ ký ở trang cuối, trang đầu hoặc bất kỳ trang nào",
      },
      pdf2xlsx: {
        title: "Chuyển PDF sang Excel (.xlsx) — Trích xuất bảng số liệu",
        sub: "Tự động nhận diện bảng biểu, hóa đơn và cột dữ liệu từ PDF rồi xuất ra tệp Excel (.xlsx) sẵn sàng tính toán.",
        accept: ".pdf",
        headline: "Kéo & thả tệp PDF chứa bảng biểu cần xuất sang Excel (.xlsx)",
        hint: "Chỉ nhận tệp .pdf · Giữ nguyên tiếng Việt có dấu và tự định dạng số liệu Excel",
      },
    };
    return map[modeName] || map.auto;
  }

  function updateCapabilityBanner(route = null) {
    if (!els.capabilityBanner) return;
    const cap = state.capabilities || {};
    const stagedExts = state.files.map((f) => getExt(f.name));
    const hasOffice = stagedExts.some((e) => OFFICE_EXTS.has(e));
    const hasHeic = stagedExts.some((e) => e === ".heic" || e === ".heif");
    const needsOcr =
      state.mode === "ocr2pdf" ||
      (route && route.showOcrLang && (route.targetFormat !== "docx" || state.wordMode === "ocr_text"));
    const needsOffice = state.mode === "office2pdf" || (state.mode === "auto" && hasOffice);

    if (needsOffice && cap.libreoffice_ready === false) {
      els.capabilityBanner.textContent =
        "⚠ Máy chủ chưa cài LibreOffice — chức năng chuyển Word/Excel/PowerPoint sang PDF tạm thời chưa sẵn sàng.";
      els.capabilityBanner.hidden = false;
    } else if (needsOcr && cap.ocr_ready === false) {
      els.capabilityBanner.textContent =
        "⚠ Máy chủ chưa cài đủ OCRmyPDF/Tesseract — chức năng nhận diện chữ OCR tạm thời chưa sẵn sàng.";
      els.capabilityBanner.hidden = false;
    } else if (hasHeic && cap.heic_ready === false) {
      els.capabilityBanner.textContent =
        "⚠ Máy chủ chưa cài bộ giải mã HEIC/HEIF — hãy chuyển ảnh iPhone sang JPG/PNG hoặc kiểm tra cài đặt.";
      els.capabilityBanner.hidden = false;
    } else {
      els.capabilityBanner.hidden = true;
    }
  }

  const MORE_TOOL_LABELS = {
    compresspdf: "Nén PDF",
    splitpdf: "Tách / Xoay PDF",
    pdf2img: "PDF → Ảnh",
    securitypdf: "Khóa / Mở PDF",
    watermarkpdf: "Đóng dấu / Số trang",
    signpdf: "Ký điện tử PDF",
    pdf2xlsx: "PDF → Excel (.xlsx)",
  };

  function closeMoreToolsMenu(restoreFocus = false) {
    const wasOpen = els.moreToolsMenu && !els.moreToolsMenu.hidden;
    if (els.moreToolsMenu) els.moreToolsMenu.hidden = true;
    if (els.btnMoreTools) {
      els.btnMoreTools.setAttribute("aria-expanded", "false");
      if (restoreFocus && wasOpen) els.btnMoreTools.focus();
    }
  }

  function setMode(newMode) {
    state.mode = newMode;
    document.documentElement.dataset.mode = newMode;
    document.querySelectorAll(".tool-tab[data-mode]").forEach((btn) => {
      const active = btn.dataset.mode === newMode;
      btn.classList.toggle("active", active);
      if (btn.getAttribute("role") === "tab") {
        btn.setAttribute("aria-selected", active ? "true" : "false");
      }
    });
    if (els.btnMoreTools && els.moreToolsLabel) {
      const isMore = Boolean(MORE_TOOL_LABELS[newMode]);
      els.btnMoreTools.classList.toggle("active", isMore);
      els.moreToolsLabel.textContent = isMore ? MORE_TOOL_LABELS[newMode] : "Công cụ PDF";
    }
    closeMoreToolsMenu();
    const meta = getModeMeta(newMode);
    els.heroTitle.textContent = meta.title;
    els.heroSub.textContent = meta.sub;
    els.fileInput.setAttribute("accept", meta.accept);
    els.dropzoneHeadline.textContent = meta.headline;
    els.dropzoneHint.textContent = meta.hint;
    updateCapabilityBanner();
    inspectAndRenderStaging();
  }

  async function syncCapabilities() {
    try {
      const res = await fetch("/api/capabilities", { cache: "no-store" });
      if (!res.ok) return;
      const cap = await res.json();
      state.capabilities = cap;
      if (typeof cap.max_files_per_batch === "number") MAX_FILES = cap.max_files_per_batch;
      if (typeof cap.max_single_file_bytes === "number") MAX_SINGLE_BYTES = cap.max_single_file_bytes;
      if (typeof cap.max_batch_bytes === "number") MAX_BATCH_BYTES = cap.max_batch_bytes;
      if (Array.isArray(cap.office_extensions) && cap.office_extensions.length) {
        OFFICE_EXTS = new Set(cap.office_extensions.map((e) => e.toLowerCase()));
      }
      if (Array.isArray(cap.image_extensions) && cap.image_extensions.length) {
        IMAGE_EXTS = new Set(cap.image_extensions.map((e) => e.toLowerCase()));
      }
      const meta = getModeMeta(state.mode);
      els.fileInput.setAttribute("accept", meta.accept);
      updateCapabilityBanner();
      updateAuthOtpVisibility();
      updateAuthGateBanner();
    } catch (_) {}
  }

  function updateAuthGateBanner() {
    if (els.authRequiredBanner) {
      // Guest users already see the dedicated Intro Landing Page and are routed to #login on action.
      els.authRequiredBanner.hidden = true;
    }
    const loggedIn = Boolean(state.user);
    const canUseTools = loggedIn || !isAuthRequired();
    if (els.topbarNav) {
      els.topbarNav.hidden = !canUseTools;
    }
    if (els.floatingChatRoot) {
      els.floatingChatRoot.hidden = !canUseTools;
      if (!canUseTools && els.fchatPanel) {
        els.fchatPanel.hidden = true;
        els.floatingChatRoot.classList.remove("is-open");
        if (els.fabAiChat) els.fabAiChat.setAttribute("aria-expanded", "false");
      }
    }
    if (els.btnHomePickFile) els.btnHomePickFile.hidden = !canUseTools;
    if (els.btnHomeSignup) els.btnHomeSignup.hidden = loggedIn;
    if (els.homeGuestCtaBand) els.homeGuestCtaBand.hidden = loggedIn;
    if (els.btnHomeOpenAiLabel) {
      els.btnHomeOpenAiLabel.textContent = canUseTools
        ? "Mở Trợ lý AI"
        : "Trải nghiệm Trợ lý AI";
    }
    if (els.btnHomeAiCtaLabel) {
      els.btnHomeAiCtaLabel.textContent = canUseTools
        ? "Mở Trợ lý AI ngay →"
        : "Đăng nhập để dùng Trợ lý AI →";
    }
    if (els.homeHubTitle) {
      els.homeHubTitle.textContent = loggedIn
        ? "Chọn công cụ bạn cần"
        : "Khám phá toàn bộ 13 công cụ trên AutoSuite";
    }
    if (els.homeHubSub) {
      els.homeHubSub.textContent = loggedIn
        ? "Bấm vào bất kỳ công cụ nào bên dưới hoặc kéo thả tệp trực tiếp vào trang để tự động nhận diện."
        : "Chọn công cụ bạn muốn dùng — đăng nhập một lần để chuyển đổi không giới hạn và lưu lịch sử cá nhân.";
    }
  }

  function updateAuthOtpVisibility() {
    const cap = state.capabilities || {};
    const needOtp = Boolean(cap.email_otp_required);
    const smtpOk = Boolean(cap.smtp_configured);
    if (els.btnSendSignupOtp) {
      els.btnSendSignupOtp.hidden = !needOtp;
      els.btnSendSignupOtp.disabled = needOtp && !smtpOk;
    }
    if (els.signupOtpField) els.signupOtpField.hidden = !needOtp;
    if (els.signupSmtpWarning) els.signupSmtpWarning.hidden = !(needOtp && !smtpOk);
    if (els.forgotSmtpWarning) {
      els.forgotSmtpWarning.hidden = smtpOk;
    }
    if (els.btnSendForgotOtp) {
      els.btnSendForgotOtp.disabled = !smtpOk;
    }
  }

  /**
   * Per-file preflight check returning detailed reason for inline badge.
   */
  function inspectSingleFile(file) {
    const ext = getExt(file.name);
    if (!file || file.size === 0) {
      return { ok: false, kind: "bad", reason: "Tệp rỗng (0 B)" };
    }
    if (file.size > MAX_SINGLE_BYTES) {
      return {
        ok: false,
        kind: "bad",
        reason: `Vượt quá giới hạn ${Math.round(MAX_SINGLE_BYTES / (1024 * 1024))} MB/tệp`,
      };
    }
    if (REJECTED_MACRO.has(ext)) {
      return {
        ok: false,
        kind: "bad",
        reason: `Tệp chứa macro (${ext}) bị chặn để bảo mật — hãy lưu sang .docx/.xlsx/.pptx`,
      };
    }
    if (REJECTED_IMAGES.has(ext)) {
      return {
        ok: false,
        kind: "bad",
        reason: `Định dạng ${ext} chưa hỗ trợ — hãy dùng .png, .jpg, .webp hoặc .bmp`,
      };
    }
    if (ext === ".pdf") return { ok: true, kind: "pdf", reason: "" };
    if (OFFICE_EXTS.has(ext)) return { ok: true, kind: "office", reason: "" };
    if (IMAGE_EXTS.has(ext)) return { ok: true, kind: "image", reason: "" };
    return { ok: false, kind: "bad", reason: `Định dạng "${ext || "không rõ"}" chưa hỗ trợ` };
  }

  /**
   * 0ms Client-Side Auto-Routing & Preflight Inspection
   */
  function computeEffectiveRoute() {
    const inspectedItems = state.files.map((file) => ({
      file,
      ...inspectSingleFile(file),
    }));

    const validItems = inspectedItems.filter((it) => it.ok);
    const errors = inspectedItems
      .filter((it) => !it.ok)
      .map((it) => `"${it.file.name}": ${it.reason}`);

    let pdfCount = 0;
    let officeCount = 0;
    let imageCount = 0;
    for (const it of validItems) {
      if (it.kind === "pdf") pdfCount++;
      else if (it.kind === "office") officeCount++;
      else if (it.kind === "image") imageCount++;
    }

    let targetFormat = "pdf";
    let pdfOperation = "auto";
    let mergeImages = false;
    let routeLabel = "";
    let showPdfToggle = false;
    let showImgMergeToggle = false;
    let showOcrLang = false;
    let showCompressOpts = false;
    let showSplitOpts = false;
    let showImgFmtOpts = false;
    let showSecurityOpts = false;
    let showWatermarkOpts = false;
    let showSignOpts = false;
    let allowReorder = false;
    let switchSuggestion = null;

    if (state.mode === "auto") {
      if (pdfCount > 0 && officeCount === 0 && imageCount === 0) {
        showPdfToggle = true;
        targetFormat = state.pdfRouteChoice;
        showOcrLang = true;
        routeLabel =
          targetFormat === "docx"
            ? "Tự động: PDF → Word (.docx) giữ bảng"
            : "Tự động: OCR PDF Scan → PDF tìm kiếm";
      } else if (officeCount > 0 && pdfCount === 0 && imageCount === 0) {
        targetFormat = "pdf";
        routeLabel = "Tự động: Word / Office → PDF chuẩn";
      } else if (imageCount > 0 && pdfCount === 0 && officeCount === 0) {
        targetFormat = "pdf";
        showOcrLang = true;
        if (imageCount >= 2) {
          showImgMergeToggle = true;
          mergeImages = state.imgMergeChoice;
          routeLabel = mergeImages
            ? `Tự động: Ghép ${imageCount} ảnh → 1 PDF chuẩn A4 (OCR)`
            : `Tự động: ${imageCount} ảnh → ${imageCount} PDF chuẩn A4 riêng`;
        } else {
          routeLabel = "Tự động: Ảnh Scan → PDF chuẩn A4 (OCR)";
        }
      } else if (validItems.length > 0) {
        targetFormat = "pdf";
        showOcrLang = pdfCount > 0 || imageCount > 0;
        if (imageCount >= 2) {
          showImgMergeToggle = true;
          mergeImages = state.imgMergeChoice;
        }
        routeLabel = "Tự động: Lô hỗn hợp → Xuất sang PDF";
      }
    } else if (state.mode === "pdf2word") {
      targetFormat = "docx";
      showOcrLang = pdfCount > 0;
      routeLabel = "Chế độ: PDF → Word (.docx) giữ bảng";
      if (pdfCount === 0 && officeCount > 0 && imageCount === 0) {
        switchSuggestion = {
          text: "Bạn vừa chọn tệp Word / Office. Chuyển ngay sang chế độ Word / Office → PDF?",
          targetMode: "office2pdf",
          btnLabel: "Đổi sang Word / Office → PDF",
        };
      } else if (pdfCount === 0 && (officeCount > 0 || imageCount > 0)) {
        switchSuggestion = {
          text: "Tệp vừa chọn không phải .pdf. Tự động chuyển sang chế độ Xuất PDF?",
          targetMode: "auto",
          btnLabel: "Chuyển sang Tự động nhận diện",
        };
      }
    } else if (state.mode === "office2pdf") {
      targetFormat = "pdf";
      routeLabel = "Chế độ: Word / Office → PDF";
      if (officeCount === 0 && pdfCount > 0) {
        switchSuggestion = {
          text: "Bạn vừa thả tệp PDF. Muốn chuyển PDF sang Word (.docx) giữ bảng không?",
          targetMode: "pdf2word",
          btnLabel: "Đổi sang PDF → Word",
        };
      } else if (officeCount === 0 && imageCount > 0) {
        switchSuggestion = {
          text: "Bạn vừa thả ảnh. Đổi sang chế độ Scan / Ảnh → PDF chuẩn A4 (OCR)?",
          targetMode: "ocr2pdf",
          btnLabel: "Đổi sang Scan / Ảnh → PDF",
        };
      }
    } else if (state.mode === "ocr2pdf") {
      targetFormat = "pdf";
      showOcrLang = true;
      if (imageCount >= 2) {
        showImgMergeToggle = true;
        mergeImages = state.imgMergeChoice;
      }
      routeLabel = "Chế độ: Scan / Ảnh → PDF chuẩn A4 (OCR)";
      if (imageCount === 0 && pdfCount === 0 && officeCount > 0) {
        switchSuggestion = {
          text: "Bạn vừa thả tài liệu Word / Office. Đổi sang chế độ Word / Office → PDF?",
          targetMode: "office2pdf",
          btnLabel: "Đổi sang Word / Office → PDF",
        };
      }
    } else if (state.mode === "merge") {
      targetFormat = "pdf";
      if (pdfCount > 0 && imageCount === 0) {
        pdfOperation = "merge_pdf";
        mergeImages = false;
        allowReorder = pdfCount >= 2;
        routeLabel = `Chế độ: Ghép ${pdfCount} tệp PDF → 1 PDF`;
      } else if (imageCount > 0 && pdfCount === 0) {
        mergeImages = true;
        showOcrLang = true;
        allowReorder = imageCount >= 2;
        routeLabel = `Chế độ: Ghép ${imageCount} Ảnh → 1 PDF chuẩn A4`;
      } else if (pdfCount > 0 && imageCount > 0) {
        pdfOperation = "merge_pdf";
        allowReorder = pdfCount >= 2;
        routeLabel = "Chế độ: Ghép tệp PDF (bỏ chọn ảnh nếu ghép PDF)";
      } else {
        routeLabel = "Chế độ: Ghép nhiều PDF hoặc Ảnh → 1 PDF";
        if (officeCount > 0) {
          switchSuggestion = {
            text: "Tài liệu Word / Office cần chuyển sang PDF trước khi ghép. Đổi sang Word / Office → PDF?",
            targetMode: "office2pdf",
            btnLabel: "Đổi sang Word / Office → PDF",
          };
        }
      }
    } else if (state.mode === "compresspdf") {
      targetFormat = "pdf";
      pdfOperation = "compress_pdf";
      showCompressOpts = true;
      routeLabel = "Chế độ: Nén giảm dung lượng PDF";
      if (pdfCount === 0 && (officeCount > 0 || imageCount > 0)) {
        switchSuggestion = {
          text: "Chế độ Nén PDF chỉ nhận tệp .pdf. Đổi sang Tự động nhận diện?",
          targetMode: "auto",
          btnLabel: "Đổi sang Tự động",
        };
      }
    } else if (state.mode === "splitpdf") {
      targetFormat = "pdf";
      pdfOperation = "split_pdf";
      showSplitOpts = true;
      routeLabel = "Chế độ: Tách trang & Xoay chiều PDF";
      if (pdfCount === 0 && (officeCount > 0 || imageCount > 0)) {
        switchSuggestion = {
          text: "Chế độ Tách / Xoay chỉ nhận tệp .pdf. Đổi sang Tự động nhận diện?",
          targetMode: "auto",
          btnLabel: "Đổi sang Tự động",
        };
      }
    } else if (state.mode === "pdf2img") {
      targetFormat = "img";
      pdfOperation = "pdf_to_img";
      showImgFmtOpts = true;
      routeLabel = `Chế độ: Xuất PDF → Ảnh ${state.imageFormat.toUpperCase()}`;
      if (pdfCount === 0 && (officeCount > 0 || imageCount > 0)) {
        switchSuggestion = {
          text: "Chế độ PDF → Ảnh chỉ nhận tệp .pdf. Đổi sang Tự động nhận diện?",
          targetMode: "auto",
          btnLabel: "Đổi sang Tự động",
        };
      }
    } else if (state.mode === "securitypdf") {
      targetFormat = "pdf";
      pdfOperation = state.securityAction === "unlock_pdf" ? "unlock_pdf" : "protect_pdf";
      showSecurityOpts = true;
      routeLabel =
        pdfOperation === "unlock_pdf"
          ? "Chế độ: Mở khóa mật khẩu PDF"
          : "Chế độ: Đặt mật khẩu bảo vệ PDF (AES-256)";
      if (pdfCount === 0 && (officeCount > 0 || imageCount > 0)) {
        switchSuggestion = {
          text: "Chế độ Khóa / Mở mật khẩu chỉ nhận tệp .pdf. Đổi sang Tự động nhận diện?",
          targetMode: "auto",
          btnLabel: "Đổi sang Tự động",
        };
      }
    } else if (state.mode === "watermarkpdf") {
      targetFormat = "pdf";
      pdfOperation = "watermark_pdf";
      showWatermarkOpts = true;
      routeLabel = "Chế độ: Đóng dấu chìm & Đánh số trang PDF";
      if (pdfCount === 0 && (officeCount > 0 || imageCount > 0)) {
        switchSuggestion = {
          text: "Chế độ Đóng dấu / Số trang chỉ nhận tệp .pdf. Đổi sang Tự động nhận diện?",
          targetMode: "auto",
          btnLabel: "Đổi sang Tự động",
        };
      }
    } else if (state.mode === "signpdf") {
      targetFormat = "pdf";
      pdfOperation = "sign_pdf";
      showSignOpts = true;
      routeLabel = "Chế độ: Ký điện tử PDF";
      if (pdfCount === 0 && (officeCount > 0 || imageCount > 0)) {
        switchSuggestion = {
          text: "Chế độ Ký điện tử chỉ nhận tệp .pdf. Đổi sang Tự động nhận diện?",
          targetMode: "auto",
          btnLabel: "Đổi sang Tự động",
        };
      }
    } else if (state.mode === "pdf2xlsx") {
      targetFormat = "xlsx";
      pdfOperation = "pdf_to_xlsx";
      routeLabel = "Chế độ: Trích xuất PDF → Excel (.xlsx)";
      if (pdfCount === 0 && (officeCount > 0 || imageCount > 0)) {
        switchSuggestion = {
          text: "Chế độ PDF → Excel chỉ nhận tệp .pdf. Đổi sang Tự động nhận diện?",
          targetMode: "auto",
          btnLabel: "Đổi sang Tự động",
        };
      }
    }

    if (mergeImages && imageCount >= 2) {
      allowReorder = true;
    }

    // Mark mode-incompatible files cleanly so startConversion() only sends eligible files
    const eligibleFiles = [];
    for (const it of inspectedItems) {
      if (!it.ok) {
        it.eligible = false;
        continue;
      }
      let compatible = true;
      let mismatchReason = "";
      if (targetFormat === "docx" && it.kind !== "pdf") {
        compatible = false;
        mismatchReason = "Chế độ PDF → Word chỉ nhận tệp .pdf";
      } else if (
        ["compress_pdf", "split_pdf", "pdf_to_img", "protect_pdf", "unlock_pdf", "watermark_pdf", "sign_pdf", "pdf_to_xlsx"].includes(pdfOperation) &&
        it.kind !== "pdf"
      ) {
        compatible = false;
        mismatchReason = "Chế độ này chỉ nhận tệp .pdf";
      } else if (state.mode === "merge") {
        if (pdfOperation === "merge_pdf" && it.kind !== "pdf") {
          compatible = false;
          mismatchReason = "Đang ở chế độ ghép PDF — chỉ nhận tệp .pdf";
        } else if (pdfOperation !== "merge_pdf" && it.kind !== "image") {
          compatible = false;
          mismatchReason = "Đang ở chế độ ghép ảnh — chỉ nhận tệp hình ảnh";
        }
      } else if (state.mode === "office2pdf" && it.kind !== "office") {
        compatible = false;
        mismatchReason = "Không phải tệp Office — đổi tab Tự động hoặc OCR để xử lý";
      } else if (state.mode === "ocr2pdf" && it.kind === "office") {
        compatible = false;
        mismatchReason = "Tệp Office không cần OCR — đổi tab Word / Office → PDF";
      }
      it.eligible = compatible;
      if (!compatible) {
        it.reason = mismatchReason;
      } else {
        eligibleFiles.push(it.file);
      }
    }

    return {
      inspectedItems,
      eligibleFiles,
      errors,
      pdfCount,
      officeCount,
      imageCount,
      targetFormat,
      pdfOperation,
      mergeImages,
      allowReorder,
      routeLabel,
      showPdfToggle,
      showImgMergeToggle,
      showOcrLang,
      showCompressOpts,
      showSplitOpts,
      showImgFmtOpts,
      showSecurityOpts,
      showWatermarkOpts,
      showSignOpts,
      switchSuggestion,
    };
  }

  function moveStagedFile(fromIdx, toIdx) {
    if (
      fromIdx < 0 ||
      toIdx < 0 ||
      fromIdx >= state.files.length ||
      toIdx >= state.files.length ||
      fromIdx === toIdx
    ) {
      return;
    }
    const [moved] = state.files.splice(fromIdx, 1);
    state.files.splice(toIdx, 0, moved);
    inspectAndRenderStaging();
  }

  function inspectAndRenderStaging() {
    revokeAllThumbnails();
    if (state.files.length === 0) {
      els.stagedPanel.hidden = true;
      return null;
    }
    els.stagedPanel.hidden = false;

    const totalBytes = state.files.reduce((acc, f) => acc + (f.size || 0), 0);
    els.stagedTotalSize.textContent = `Tổng dung lượng: ${formatBytes(totalBytes)}`;

    const route = computeEffectiveRoute();
    updateCapabilityBanner(route);
    els.autoRouteChip.textContent = route.routeLabel;
    els.autoRouteChip.hidden = !route.routeLabel;

    const invalidCount = route.inspectedItems.filter((it) => !it.eligible).length;
    els.btnRemoveInvalid.hidden = invalidCount === 0;
    if (invalidCount > 0) {
      els.btnRemoveInvalid.textContent = `Loại bỏ ${invalidCount} tệp không hợp lệ`;
    }

    const tooManyFiles = state.files.length > MAX_FILES;
    const tooLargeBatch = totalBytes > MAX_BATCH_BYTES;
    const batchErrors = [...route.errors];
    if (tooManyFiles) {
      batchErrors.unshift(
        `Mỗi lô chỉ nhận tối đa ${MAX_FILES} tệp (đang chọn ${state.files.length} tệp). Hãy xóa bớt ${state.files.length - MAX_FILES} tệp hoặc chia thành nhiều lô nhỏ để tiếp tục.`
      );
    }
    if (tooLargeBatch) {
      batchErrors.unshift(
        `Tổng dung lượng (${formatBytes(totalBytes)}) vượt quá giới hạn ${Math.round(MAX_BATCH_BYTES / (1024 * 1024))} MB/lô. Hãy chia nhỏ thành nhiều lô.`
      );
    }

    if (batchErrors.length > 0) {
      const extraCount = batchErrors.length - 1;
      els.validationBanner.textContent =
        extraCount > 0
          ? `${batchErrors[0]} (+${extraCount} cảnh báo khác — xem chi tiết từng tệp bên dưới)`
          : batchErrors[0];
      els.validationBanner.hidden = false;
    } else {
      els.validationBanner.hidden = true;
    }

    if (route.switchSuggestion) {
      els.smartSwitchBanner.innerHTML = "";
      const span = document.createElement("span");
      span.textContent = route.switchSuggestion.text;
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "choice-pill active";
      btn.textContent = `${route.switchSuggestion.btnLabel} & Chạy ngay →`;
      btn.addEventListener("click", () => {
        setMode(route.switchSuggestion.targetMode);
        const rechecked = inspectAndRenderStaging();
        if (rechecked && !rechecked.fatalInvalid) {
          startConversion();
        }
      });
      els.smartSwitchBanner.append(span, btn);
      els.smartSwitchBanner.hidden = false;
    } else {
      els.smartSwitchBanner.hidden = true;
    }

    const showWordMode = route.targetFormat === "docx" && route.pdfCount > 0;
    const showOcrSelector =
      route.showOcrLang && (route.targetFormat !== "docx" || state.wordMode === "ocr_text");
    const showMergedName = route.mergeImages || route.pdfOperation === "merge_pdf";
    const anyOptions =
      route.showPdfToggle ||
      showWordMode ||
      route.showImgMergeToggle ||
      showOcrSelector ||
      showMergedName ||
      route.showCompressOpts ||
      route.showSplitOpts ||
      route.showImgFmtOpts ||
      route.showSecurityOpts ||
      route.showWatermarkOpts ||
      route.showSignOpts;
    els.routeOptionsBar.hidden = !anyOptions;
    els.optPdfRoute.hidden = !route.showPdfToggle;
    els.optWordMode.hidden = !showWordMode;
    if (els.wordModeNote) els.wordModeNote.hidden = !showWordMode;
    if (els.optCompressLevel) els.optCompressLevel.hidden = !route.showCompressOpts;
    if (els.optSplitControls) els.optSplitControls.hidden = !route.showSplitOpts;
    if (els.optImgFormat) els.optImgFormat.hidden = !route.showImgFmtOpts;
    if (els.optSecurityControls) els.optSecurityControls.hidden = !route.showSecurityOpts;
    if (els.optWatermarkControls) els.optWatermarkControls.hidden = !route.showWatermarkOpts;
    if (els.optSignControls) els.optSignControls.hidden = !route.showSignOpts;
    syncVisualPageOrganizer(route);
    els.optImageMerge.hidden = !route.showImgMergeToggle;
    els.optMergedNameWrap.hidden = !showMergedName;
    if (route.pdfOperation === "merge_pdf" && els.inputMergedName.value === "Anh-gop.pdf") {
      els.inputMergedName.value = "PDF-gop.pdf";
    } else if (route.mergeImages && els.inputMergedName.value === "PDF-gop.pdf") {
      els.inputMergedName.value = "Anh-gop.pdf";
    }
    els.optOcrLang.hidden = !showOcrSelector;

    document.querySelectorAll("[data-sec-action]").forEach((b) => {
      b.classList.toggle("active", b.dataset.secAction === state.securityAction);
    });

    document.querySelectorAll("[data-pdf-route]").forEach((b) => {
      b.classList.toggle("active", b.dataset.pdfRoute === state.pdfRouteChoice);
    });
    document.querySelectorAll("[data-word-mode]").forEach((b) => {
      b.classList.toggle("active", b.dataset.wordMode === state.wordMode);
    });
    document.querySelectorAll("[data-compress-level]").forEach((b) => {
      b.classList.toggle("active", b.dataset.compressLevel === state.compressLevel);
    });
    document.querySelectorAll("[data-img-format]").forEach((b) => {
      b.classList.toggle("active", b.dataset.imgFormat === state.imageFormat);
    });
    document.querySelectorAll("[data-img-merge]").forEach((b) => {
      b.classList.toggle("active", (b.dataset.imgMerge === "true") === state.imgMergeChoice);
    });

    const canReorder = Boolean(route.allowReorder);
    els.reorderHint.hidden = !canReorder;
    if (canReorder) {
      els.reorderHint.textContent =
        route.pdfOperation === "merge_pdf"
          ? "Mẹo: Kéo thả hoặc bấm nút ↑ ↓ để sắp xếp đúng thứ tự các tệp PDF trước khi ghép."
          : "Mẹo: Kéo thả hoặc bấm nút ↑ ↓ để sắp xếp đúng thứ tự trang trước khi ghép thành PDF chuẩn A4.";
    }

    els.stagedFileList.innerHTML = "";
    let pageSerial = 0;

    // FR-004 / FR-005: Preview collision-safe proposed output filenames before converting
    const reservedOutNames = new Set();
    let mergedImgReserved = false;
    let mergedPdfReserved = false;
    const computeProposedOut = (fileName, kind) => {
      const ext0 = getExt(fileName);
      const rawStem = cleanStemClient(stripExt(fileName, ext0) || "tai-lieu");
      if (route.mergeImages && kind === "image") {
        const merged = cleanStemClient(stripExt(els.inputMergedName.value || "Anh-gop.pdf", ".pdf"));
        const cand = `${merged}.pdf`;
        if (!mergedImgReserved) {
          reservedOutNames.add(cand.toLowerCase());
          mergedImgReserved = true;
        }
        return { name: cand, isDup: false };
      }
      if (route.pdfOperation === "merge_pdf") {
        const merged = cleanStemClient(stripExt(els.inputMergedName.value || "PDF-gop.pdf", ".pdf"));
        const cand = `${merged}.pdf`;
        if (!mergedPdfReserved) {
          reservedOutNames.add(cand.toLowerCase());
          mergedPdfReserved = true;
        }
        return { name: cand, isDup: false };
      }
      let baseOut = `${rawStem}.pdf`;
      if (route.targetFormat === "docx") baseOut = `${rawStem}.docx`;
      else if (route.targetFormat === "xlsx" || route.pdfOperation === "pdf_to_xlsx") baseOut = `${rawStem}.xlsx`;
      else if (route.targetFormat === "img" || route.pdfOperation === "pdf_to_img") {
        baseOut = `${rawStem}-trang-1.${state.imageFormat === "jpg" ? "jpg" : "png"}`;
      } else if (route.pdfOperation === "split_pdf") {
        baseOut = els.chkSplitEach && els.chkSplitEach.checked
          ? `${rawStem}-trang-1.pdf`
          : `${rawStem}-tach.pdf`;
      } else if (route.pdfOperation === "compress_pdf") baseOut = `${rawStem}-nen.pdf`;
      else if (route.pdfOperation === "protect_pdf") baseOut = `${rawStem}-khoa.pdf`;
      else if (route.pdfOperation === "unlock_pdf") baseOut = `${rawStem}-mo-khoa.pdf`;
      else if (route.pdfOperation === "watermark_pdf") baseOut = `${rawStem}-dong-dau.pdf`;
      else if (route.pdfOperation === "sign_pdf") baseOut = `${rawStem}-da-ky.pdf`;

      const outExt = getExt(baseOut) || ".pdf";
      const outStem = stripExt(baseOut, outExt);
      let cand = baseOut;
      let serial = 1;
      let isDup = false;
      while (reservedOutNames.has(cand.toLowerCase())) {
        cand = `${outStem} (${serial})${outExt}`;
        serial++;
        isDup = true;
      }
      reservedOutNames.add(cand.toLowerCase());
      return { name: cand, isDup };
    };

    route.inspectedItems.forEach((item, index) => {
      const { file, kind, eligible, reason } = item;
      const ext = getExt(file.name);
      const rowReorderable =
        canReorder &&
        eligible &&
        (route.pdfOperation === "merge_pdf" ? kind === "pdf" : kind === "image");

      const li = document.createElement("li");
      li.className = eligible ? "file-row" : "file-row invalid";

      if (rowReorderable) {
        li.classList.add("draggable");
        li.draggable = true;
        li.addEventListener("dragstart", (ev) => {
          state.dragSrcIndex = index;
          li.classList.add("dragging");
          if (ev.dataTransfer) {
            ev.dataTransfer.effectAllowed = "move";
            ev.dataTransfer.setData("text/plain", String(index));
          }
        });
        li.addEventListener("dragend", () => {
          state.dragSrcIndex = -1;
          li.classList.remove("dragging");
          els.stagedFileList
            .querySelectorAll(".drag-over-target")
            .forEach((n) => n.classList.remove("drag-over-target"));
        });
        li.addEventListener("dragover", (ev) => {
          if (state.dragSrcIndex === -1 || state.dragSrcIndex === index) return;
          ev.preventDefault();
          li.classList.add("drag-over-target");
        });
        li.addEventListener("dragleave", () => {
          li.classList.remove("drag-over-target");
        });
        li.addEventListener("drop", (ev) => {
          if (state.dragSrcIndex === -1) return;
          ev.preventDefault();
          ev.stopPropagation();
          const from = state.dragSrcIndex;
          state.dragSrcIndex = -1;
          moveStagedFile(from, index);
        });
      }

      const left = document.createElement("div");
      left.className = "file-row-left";

      if (rowReorderable) {
        pageSerial++;
        const pgPill = document.createElement("span");
        pgPill.className = "file-page-pill";
        pgPill.textContent = route.pdfOperation === "merge_pdf" ? `Tệp ${pageSerial}` : `Trang ${pageSerial}`;
        left.appendChild(pgPill);
      }

      if (kind === "image" && file.size > 0 && window.URL && URL.createObjectURL) {
        const thumbUrl = URL.createObjectURL(file);
        state.objectUrls.push(thumbUrl);
        const img = document.createElement("img");
        img.className = "file-thumb";
        img.src = thumbUrl;
        img.alt = "";
        left.appendChild(img);
      } else {
        const badge = document.createElement("span");
        badge.className = `file-ext-mini ${extBadgeClass(ext)}`.trim();
        badge.textContent = (ext.replace(".", "") || "FILE").slice(0, 5);
        left.appendChild(badge);
      }

      const nameCol = document.createElement("div");
      nameCol.className = "file-name-col";
      const nameSpan = document.createElement("span");
      nameSpan.className = "file-name-trunc";
      nameSpan.textContent = file.name;
      nameSpan.title = file.name;
      nameCol.appendChild(nameSpan);

      if (!eligible && reason) {
        const errSpan = document.createElement("span");
        errSpan.className = "file-error-pill";
        errSpan.textContent = reason;
        nameCol.appendChild(errSpan);
      } else if (eligible) {
        const prop = computeProposedOut(file.name, kind);
        const propDiv = document.createElement("div");
        propDiv.className = "file-proposed-line";
        const typePill = document.createElement("span");
        typePill.className = "file-type-pill";
        typePill.textContent = fileKindLabel(kind, ext);
        const arrowSpan = document.createElement("span");
        arrowSpan.textContent = `→ Dự kiến: ${prop.name}`;
        propDiv.append(typePill, arrowSpan);
        if (prop.isDup) {
          const dupBadge = document.createElement("span");
          dupBadge.className = "file-dup-badge";
          dupBadge.textContent = "Trùng tên — tự đổi hậu tố";
          propDiv.appendChild(dupBadge);
        }
        nameCol.appendChild(propDiv);
      }
      left.appendChild(nameCol);

      const right = document.createElement("div");
      right.className = "file-row-right";

      if (rowReorderable) {
        const reorderWrap = document.createElement("div");
        reorderWrap.className = "reorder-btns";
        const upBtn = document.createElement("button");
        upBtn.type = "button";
        upBtn.className = "btn-reorder";
        upBtn.textContent = "↑";
        upBtn.title = "Đưa lên trước";
        upBtn.setAttribute("aria-label", `Đưa ${file.name} lên trước`);
        upBtn.disabled = index === 0;
        upBtn.addEventListener("click", () => moveStagedFile(index, index - 1));

        const dnBtn = document.createElement("button");
        dnBtn.type = "button";
        dnBtn.className = "btn-reorder";
        dnBtn.textContent = "↓";
        dnBtn.title = "Đưa xuống sau";
        dnBtn.setAttribute("aria-label", `Đưa ${file.name} xuống sau`);
        dnBtn.disabled = index === state.files.length - 1;
        dnBtn.addEventListener("click", () => moveStagedFile(index, index + 1));

        reorderWrap.append(upBtn, dnBtn);
        right.appendChild(reorderWrap);
      }

      const sizeSpan = document.createElement("span");
      sizeSpan.textContent = formatBytes(file.size || 0);
      const rmBtn = document.createElement("button");
      rmBtn.type = "button";
      rmBtn.className = "btn-remove-file";
      rmBtn.title = "Bỏ tệp này";
      rmBtn.setAttribute("aria-label", `Bỏ ${file.name}`);
      rmBtn.textContent = "×";
      rmBtn.addEventListener("click", () => {
        state.files.splice(index, 1);
        if (state.files.length === 0) {
          clearSensitiveUploadInputs();
        }
        inspectAndRenderStaging();
      });
      right.append(sizeSpan, rmBtn);

      li.append(left, right);
      els.stagedFileList.appendChild(li);
    });

    const fatalInvalid =
      route.eligibleFiles.length === 0 || tooManyFiles || tooLargeBatch;

    els.btnStartConvert.disabled = fatalInvalid;
    const countLabel =
      route.eligibleFiles.length > 1 ? ` (${route.eligibleFiles.length} tệp)` : "";
    if (route.targetFormat === "docx") {
      els.btnStartConvert.textContent = `Chuyển sang Word (.docx)${countLabel}`;
    } else if (route.pdfOperation === "merge_pdf") {
      els.btnStartConvert.textContent = `Ghép ${route.pdfCount} tệp PDF thành 1 PDF`;
    } else if (route.pdfOperation === "compress_pdf") {
      els.btnStartConvert.textContent = `Nén giảm dung lượng PDF${countLabel}`;
    } else if (route.pdfOperation === "split_pdf") {
      els.btnStartConvert.textContent = `Tách / Xoay PDF ngay${countLabel}`;
    } else if (route.pdfOperation === "pdf_to_img") {
      els.btnStartConvert.textContent = `Xuất PDF sang ảnh ${state.imageFormat.toUpperCase()}${countLabel}`;
    } else if (route.pdfOperation === "protect_pdf") {
      els.btnStartConvert.textContent = `Đặt mật khẩu bảo vệ PDF${countLabel}`;
    } else if (route.pdfOperation === "unlock_pdf") {
      els.btnStartConvert.textContent = `Mở khóa mật khẩu PDF${countLabel}`;
    } else if (route.pdfOperation === "watermark_pdf") {
      els.btnStartConvert.textContent = `Đóng dấu / Đánh số trang PDF${countLabel}`;
    } else if (route.pdfOperation === "sign_pdf") {
      els.btnStartConvert.textContent = `Ký điện tử PDF ngay${countLabel}`;
    } else if (route.pdfOperation === "pdf_to_xlsx") {
      els.btnStartConvert.textContent = `Xuất PDF sang Excel (.xlsx)${countLabel}`;
    } else if (route.mergeImages) {
      els.btnStartConvert.textContent = `Ghép ${route.imageCount} ảnh thành 1 PDF chuẩn A4`;
    } else {
      els.btnStartConvert.textContent = `Chuyển sang PDF ngay${countLabel}`;
    }

    return { route, fatalInvalid };
  }

  function addFiles(fileList) {
    const incoming = Array.from(fileList || []);
    if (!incoming.length) return;
    if (state.autostartTimer) {
      clearTimeout(state.autostartTimer);
      state.autostartTimer = null;
    }
    // SC-007: Keep over-limit files visible so the blocking guidance banner tells the user to trim/split
    const uiCap = MAX_FILES + 50;
    for (const f of incoming) {
      if (state.files.length >= uiCap) break;
      state.files.push(f);
    }
    if (state.files.length > MAX_FILES) {
      showToast(
        `Đã chọn ${state.files.length}/${MAX_FILES} tệp tối đa mỗi lô — hãy xóa bớt hoặc chia nhỏ thành nhiều lô.`,
        true
      );
    }
    if (els.viewUpload.hidden) {
      cleanupActiveTransport();
      state.currentJob = null;
      navigateView("upload", true);
    }
    const inspected = inspectAndRenderStaging();
    const invalidCount = inspected
      ? inspected.route.inspectedItems.filter((it) => !it.eligible).length
      : 0;
    const shouldAutostart =
      els.chkAutostart.checked &&
      inspected &&
      !inspected.fatalInvalid &&
      invalidCount === 0 &&
      !inspected.route.showPdfToggle &&
      !inspected.route.switchSuggestion &&
      !inspected.route.allowReorder &&
      !["split_pdf", "protect_pdf", "unlock_pdf", "watermark_pdf", "sign_pdf"].includes(
        inspected.route.pdfOperation
      );
    if (shouldAutostart) {
      state.autostartTimer = setTimeout(() => {
        state.autostartTimer = null;
        if (!els.viewUpload.hidden && state.files.length > 0 && !state.isSubmitting) {
          startConversion();
        }
      }, 220);
    } else if (els.stagedPanel && !els.stagedPanel.hidden) {
      try {
        els.stagedPanel.scrollIntoView({ behavior: "smooth", block: "nearest" });
      } catch (_) {}
    }
  }

  function updateProgressUI(pct, phaseLabel, headline, counterText) {
    const clamped = Math.max(2, Math.min(100, Math.round(pct)));
    els.progressFill.style.transform = `scaleX(${(clamped / 100).toFixed(3)})`;
    els.progressOuter.setAttribute("aria-valuenow", String(clamped));
    els.progressPct.textContent = `${clamped}%`;
    if (phaseLabel) els.progressPhase.textContent = phaseLabel;
    if (headline) els.progressHeadline.textContent = headline;
    if (counterText !== undefined) els.progressCounter.textContent = counterText;
  }

  function renderProgressChecklist(sources) {
    if (!Array.isArray(sources) || !sources.length) {
      els.progressFileList.hidden = true;
      return;
    }
    els.progressFileList.hidden = false;
    els.progressFileList.innerHTML = "";
    const statusMap = {
      selected: { label: "Đang chờ", cls: "pending" },
      valid: { label: "Sẵn sàng", cls: "pending" },
      converting: { label: "Đang xử lý…", cls: "running" },
      converted: { label: "✓ Xong", cls: "done" },
      failed: { label: "⚠ Lỗi", cls: "error" },
      skipped: { label: "Bỏ qua", cls: "error" },
    };
    for (const s of sources) {
      const li = document.createElement("li");
      li.className = "progress-file-item";
      const nm = document.createElement("span");
      nm.className = "progress-file-name";
      nm.textContent = s.original_name || s.name || "Tệp";
      const meta = statusMap[s.status] || statusMap.valid;
      const pill = document.createElement("span");
      pill.className = `progress-status-pill ${meta.cls}`;
      pill.textContent = meta.label;
      li.append(nm, pill);
      els.progressFileList.appendChild(li);
    }
  }

  function startElapsedClock() {
    if (state.elapsedTimer) clearInterval(state.elapsedTimer);
    state.convertStartedAt = Date.now();
    els.progressElapsed.textContent = "00:00";
    state.elapsedTimer = setInterval(() => {
      const sec = (Date.now() - state.convertStartedAt) / 1000;
      els.progressElapsed.textContent = formatTimer(sec);
      if (sec >= 6 && els.progressSub && !els.viewConverting.hidden) {
        els.progressSub.textContent =
          "Hệ thống vẫn đang xử lý từng trang tài liệu (PDF scan / tệp dày thường mất 15–45 giây). Vui lòng không tải lại trang…";
      }
    }, 500);
  }

  function cleanupActiveTransport() {
    state.isSubmitting = false;
    if (state.autostartTimer) {
      clearTimeout(state.autostartTimer);
      state.autostartTimer = null;
    }
    if (state.activeXhr) {
      try { state.activeXhr.abort(); } catch (_) {}
      state.activeXhr = null;
    }
    if (state.activeSse) {
      try { state.activeSse.close(); } catch (_) {}
      state.activeSse = null;
    }
    if (state.pollTimer) {
      clearTimeout(state.pollTimer);
      clearInterval(state.pollTimer);
      state.pollTimer = null;
    }
    if (state.finishTimer) {
      clearTimeout(state.finishTimer);
      state.finishTimer = null;
    }
    if (state.elapsedTimer) {
      clearInterval(state.elapsedTimer);
      state.elapsedTimer = null;
    }
  }

  function validatePageRangeSpec(raw) {
    const cleaned = (raw || "").trim();
    if (!cleaned) return true;
    const parts = cleaned.split(",");
    for (const part of parts) {
      const token = part.trim();
      if (!token) return false;
      const m = /^(\d+)(?:\s*-\s*(\d+))?$/.exec(token);
      if (!m) return false;
      const start = parseInt(m[1], 10);
      const end = m[2] ? parseInt(m[2], 10) : start;
      if (start < 1 || end < start) return false;
    }
    return true;
  }

  function startConversion() {
    if (state.isSubmitting) return;
    if (state.autostartTimer) {
      clearTimeout(state.autostartTimer);
      state.autostartTimer = null;
    }
    if (
      !requireLoginForAction(
        { type: "upload", mode: state.mode || "auto" },
        "Vui lòng đăng nhập trước khi tải tệp lên xử lý."
      )
    ) {
      return;
    }
    const inspected = inspectAndRenderStaging();
    if (!inspected || inspected.fatalInvalid) return;
    const { route } = inspected;
    const eligibleFiles = [...route.eligibleFiles];
    if (!eligibleFiles.length) return;

    // FR-002 / FR-011: In mixed auto batches, include small unsupported files so server logs SKIPPED in Outcome Strip & reports
    const filesToUpload = [...eligibleFiles];
    if (state.mode === "auto") {
      for (const it of route.inspectedItems) {
        if (!it.ok && it.file && it.file.size > 0 && it.file.size <= MAX_SINGLE_BYTES) {
          if (filesToUpload.length < MAX_FILES) {
            filesToUpload.push(it.file);
          }
        }
      }
    }

    // 0ms pre-upload client validation so users don't upload huge PDFs only to fail with 400
    if (route.pdfOperation === "protect_pdf" || route.pdfOperation === "unlock_pdf") {
      const pw = (els.inputPdfPassword && els.inputPdfPassword.value) || "";
      if (!pw.trim()) {
        showToast("Vui lòng nhập mật khẩu PDF trước khi bắt đầu xử lý.", true);
        if (els.inputPdfPassword) els.inputPdfPassword.focus();
        return;
      }
      if (route.pdfOperation === "protect_pdf" && pw.trim().length < 3) {
        showToast("Mật khẩu khóa PDF nên có tối thiểu 3 ký tự.", true);
        if (els.inputPdfPassword) els.inputPdfPassword.focus();
        return;
      }
    } else if (route.pdfOperation === "split_pdf") {
      if (vpageState.dirty && vpageState.items.length > 0) {
        const keptInView = vpageState.items.filter((x) => x.included).length;
        const trailingCount = Math.max(0, vpageState.totalPages - vpageState.items.length);
        if (keptInView === 0 && trailingCount === 0) {
          showToast("Hãy giữ lại ít nhất 1 trang trong lưới sắp xếp trang trước khi xuất PDF.", true);
          return;
        }
      } else {
        const rangeVal = (els.inputPageRanges && els.inputPageRanges.value) || "";
        if (!validatePageRangeSpec(rangeVal)) {
          showToast("Khoảng trang không hợp lệ (ví dụ đúng: 1-3, 5, 8-10).", true);
          if (els.inputPageRanges) els.inputPageRanges.focus();
          return;
        }
      }
    } else if (route.pdfOperation === "watermark_pdf") {
      const wmText = ((els.inputWatermarkText && els.inputWatermarkText.value) || "").trim();
      const addNum = Boolean(els.chkAddPageNumbers && els.chkAddPageNumbers.checked);
      if (!wmText && !addNum) {
        showToast("Vui lòng nhập chữ đóng dấu chìm hoặc bật Đánh số trang.", true);
        if (els.inputWatermarkText) els.inputWatermarkText.focus();
        return;
      }
    } else if (route.pdfOperation === "sign_pdf") {
      const sigData = exportCurrentSignatureDataUrl();
      if (!sigData) {
        showToast("Vui lòng vẽ chữ ký, gõ tên hoặc tải ảnh chữ ký lên trước khi ký PDF.", true);
        return;
      }
      if (els.selectSignPage && els.selectSignPage.value === "custom") {
        const customPg = (els.inputSignCustomPage && els.inputSignCustomPage.value) || "";
        if (!customPg.trim() || !validatePageRangeSpec(customPg)) {
          showToast("Số trang ký không hợp lệ (ví dụ: 2 hoặc 1, 3).", true);
          if (els.inputSignCustomPage) els.inputSignCustomPage.focus();
          return;
        }
      }
    }

    cleanupActiveTransport();
    state.parentJobId = "";
    state.isSubmitting = true;
    state.lastSubmittedFiles = [...eligibleFiles];
    navigateView("converting", true);
    startElapsedClock();
    els.progressFill.classList.add("active-shimmer");

    const totalBytes = filesToUpload.reduce((acc, f) => acc + (f.size || 0), 0);
    renderProgressChecklist(
      filesToUpload.map((f) => ({ original_name: f.name, status: "valid" }))
    );

    updateProgressUI(
      4,
      "Đang tải tệp lên…",
      route.targetFormat === "docx"
        ? "Đang chuyển PDF sang Word (.docx) giữ nguyên bảng biểu…"
        : route.mergeImages
          ? `Đang căn trang A4 & ghép ${route.imageCount} ảnh sang PDF OCR…`
          : "Đang xử lý và chuyển đổi sang PDF chuẩn…",
      `0 / ${formatBytes(totalBytes)}`
    );

    const formData = new FormData();
    for (const f of filesToUpload) {
      formData.append("files", f, f.name);
    }
    formData.append("target_format", route.targetFormat);
    formData.append("pdf_operation", route.pdfOperation || "auto");
    formData.append("word_mode", state.wordMode || "layout");
    formData.append("compress_level", state.compressLevel || "balanced");
    formData.append("page_ranges", (els.inputPageRanges && els.inputPageRanges.value) || "");
    formData.append("rotation", (els.selectRotation && els.selectRotation.value) || "0");
    formData.append(
      "split_each_page",
      els.chkSplitEach && els.chkSplitEach.checked ? "true" : "false"
    );
    formData.append("image_format", state.imageFormat || "png");
    formData.append("ocr_language", els.selectOcrLang.value || "vie");
    formData.append("merge_images", route.mergeImages ? "true" : "false");
    formData.append("merged_pdf_name", els.inputMergedName.value || "Anh-gop.pdf");
    formData.append("pdf_password", (els.inputPdfPassword && els.inputPdfPassword.value) || "");
    formData.append("watermark_text", (els.inputWatermarkText && els.inputWatermarkText.value) || "");
    formData.append(
      "add_page_numbers",
      els.chkAddPageNumbers && els.chkAddPageNumbers.checked ? "true" : "false"
    );
    if (route.pdfOperation === "split_pdf") {
      const planJson = getVisualPagePlanJson();
      if (planJson) formData.append("page_plan", planJson);
    }
    if (route.pdfOperation === "sign_pdf") {
      const sigData = exportCurrentSignatureDataUrl();
      formData.append("signature_data", sigData || "");
      const pgMode = (els.selectSignPage && els.selectSignPage.value) || "last";
      const pgVal =
        pgMode === "custom"
          ? ((els.inputSignCustomPage && els.inputSignCustomPage.value) || "last").trim()
          : pgMode;
      formData.append("sign_page", pgVal);
      formData.append("sign_position", (els.selectSignPos && els.selectSignPos.value) || "bottom_right");
      formData.append("sign_scale", (els.selectSignScale && els.selectSignScale.value) || "24");
    }

    const xhr = new XMLHttpRequest();
    state.activeXhr = xhr;
    xhr.open("POST", "/api/jobs", true);

    xhr.upload.onprogress = (ev) => {
      if (ev.lengthComputable && ev.total > 0) {
        const uploadRatio = ev.loaded / ev.total;
        const weighted = Math.round(uploadRatio * 26);
        updateProgressUI(
          weighted,
          uploadRatio < 1 ? "Đang tải tệp lên máy chủ…" : "Đã nhận tệp · Bắt đầu chuyển đổi…",
          null,
          `${formatBytes(ev.loaded)} / ${formatBytes(ev.total)}`
        );
      }
    };

    xhr.onload = () => {
      state.activeXhr = null;
      state.isSubmitting = false;
      let payload = null;
      try { payload = JSON.parse(xhr.responseText); } catch (_) {}
      if (xhr.status >= 200 && xhr.status < 300 && payload && payload.job_id) {
        state.currentJob = payload;
        state.files = [];
        inspectAndRenderStaging();
        if (payload.sources) renderProgressChecklist(payload.sources);
        watchJobProgress(payload.job_id);
      } else if (xhr.status === 401) {
        cleanupActiveTransport();
        handleSessionExpired("Phiên đăng nhập đã hết hạn hoặc bị thu hồi. Vui lòng đăng nhập lại.");
      } else {
        cleanupActiveTransport();
        const errMsg = (payload && payload.error) || "Không thể khởi tạo lô chuyển đổi.";
        navigateView("upload", true);
        inspectAndRenderStaging();
        showToast(errMsg, true);
      }
    };

    xhr.onerror = () => {
      state.activeXhr = null;
      cleanupActiveTransport();
      navigateView("upload", true);
      inspectAndRenderStaging();
      showToast("Mất kết nối tới máy chủ AutoSuite. Vui lòng thử lại.", true);
    };

    xhr.send(formData);
  }

  function watchJobProgress(jobId) {
    if (state.activeSse) {
      try { state.activeSse.close(); } catch (_) {}
      state.activeSse = null;
    }
    if (state.pollTimer) {
      clearInterval(state.pollTimer);
      state.pollTimer = null;
    }
    let finished = false;
    updateProgressUI(28, "Đang chuyển đổi tài liệu…", null, "Đang phân tích & xuất tệp…");

    const onJobFinished = (jobSnapshot) => {
      if (finished) return;
      finished = true;
      cleanupActiveTransport();
      els.progressFill.classList.remove("active-shimmer");
      state.currentJob = jobSnapshot;
      if (jobSnapshot.sources) renderProgressChecklist(jobSnapshot.sources);

      const hasOutputs = Array.isArray(jobSnapshot.outputs) && jobSnapshot.outputs.length > 0;
      const isErrorEnd = jobSnapshot.status === "failed" || !hasOutputs;
      if (isErrorEnd) {
        updateProgressUI(100, "Đã dừng xử lý", "Đang mở chi tiết báo lỗi…", "");
      } else {
        updateProgressUI(100, "Hoàn tất 100%!", "Đang mở màn hình tải xuống…", "");
      }

      state.finishTimer = setTimeout(() => {
        state.finishTimer = null;
        renderDownloadScreen(jobSnapshot);
        navigateView("download", true, jobSnapshot.job_id);
      }, 180);
    };

    const applySnapshotUpdate = (snap) => {
      if (finished || !snap) return;
      if (snap.status === "review" || snap.status === "failed" || snap.status === "cancelled") {
        onJobFinished(snap);
        return;
      }
      if (snap.sources) renderProgressChecklist(snap.sources);
      if (snap.progress) {
        const p = snap.progress;
        const mappedPct = 28 + Math.round(((p.percent || 15) / 100) * 68);
        updateProgressUI(
          mappedPct,
          "Đang xử lý tài liệu…",
          null,
          p.total > 0 ? `Đang xử lý ${p.completed}/${p.total}: ${p.current_file || ""}` : ""
        );
      }
    };

    if (window.EventSource) {
      const sse = new EventSource(`/api/jobs/${jobId}/events`);
      state.activeSse = sse;

      sse.addEventListener("progress", (ev) => {
        if (finished) return;
        try {
          const p = JSON.parse(ev.data);
          const mappedPct = 28 + Math.round(((p.percent || 10) / 100) * 68);
          const counter =
            p.total > 0
              ? `Đang xử lý ${p.completed}/${p.total}: ${p.current_file || ""}`
              : "Đang xử lý…";
          updateProgressUI(mappedPct, "Đang xử lý tài liệu…", null, counter);
          if (Array.isArray(p.sources)) {
            renderProgressChecklist(p.sources);
          }
        } catch (_) {}
      });

      sse.addEventListener("done", (ev) => {
        if (finished) return;
        try {
          const snap = JSON.parse(ev.data);
          onJobFinished(snap);
        } catch (_) {
          fetchJobSnapshot(jobId, onJobFinished);
        }
      });

      sse.onerror = () => {
        if (finished) return;
        try { sse.close(); } catch (_) {}
        state.activeSse = null;
        startFallbackPolling(jobId, onJobFinished, applySnapshotUpdate);
      };

      // Sequential heartbeat poll while SSE is open (avoids overlap & tolerates ~30s proxy hiccups)
      let heartbeatErrors = 0;
      const runHeartbeat = async () => {
        if (finished || !state.activeSse) return;
        const res = await fetchJobSnapshotDetailed(jobId);
        if (finished) return;
        if (res.ok) {
          heartbeatErrors = 0;
          applySnapshotUpdate(res.data);
          if (!finished && state.activeSse) {
            state.pollTimer = setTimeout(runHeartbeat, 2200);
          }
        } else if (res.status === 401) {
          cleanupActiveTransport();
          handleSessionExpired("Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.");
        } else if (res.fatal) {
          cleanupActiveTransport();
          navigateView("upload", true);
          showToast("Lô chuyển đổi không còn tồn tại hoặc đã bị hủy.", true);
        } else {
          heartbeatErrors++;
          if (heartbeatErrors >= 15) {
            cleanupActiveTransport();
            navigateView("upload", true);
            showToast("Mất kết nối tới máy chủ AutoSuite. Vui lòng thử lại.", true);
          } else if (!finished && state.activeSse) {
            state.pollTimer = setTimeout(runHeartbeat, 2200);
          }
        }
      };
      state.pollTimer = setTimeout(runHeartbeat, 2200);
    } else {
      startFallbackPolling(jobId, onJobFinished, applySnapshotUpdate);
    }
  }

  function startFallbackPolling(jobId, onDone, onUpdate) {
    if (state.pollTimer) {
      clearTimeout(state.pollTimer);
      clearInterval(state.pollTimer);
      state.pollTimer = null;
    }
    let transientErrors = 0;
    let active = true;
    const pollOnce = async () => {
      if (!active) return;
      const res = await fetchJobSnapshotDetailed(jobId);
      if (!active) return;
      if (res.ok) {
        transientErrors = 0;
        const snap = res.data;
        if (snap.status === "review" || snap.status === "failed" || snap.status === "cancelled") {
          active = false;
          onDone(snap);
          return;
        }
        if (onUpdate) onUpdate(snap);
        state.pollTimer = setTimeout(pollOnce, 850);
      } else if (res.status === 401) {
        active = false;
        cleanupActiveTransport();
        handleSessionExpired("Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.");
      } else if (res.fatal) {
        active = false;
        cleanupActiveTransport();
        navigateView("upload", true);
        showToast("Lô chuyển đổi không còn tồn tại hoặc đã bị hủy.", true);
      } else {
        transientErrors++;
        if (transientErrors >= 15) {
          active = false;
          cleanupActiveTransport();
          navigateView("upload", true);
          showToast("Mất kết nối tới máy chủ AutoSuite. Vui lòng thử lại.", true);
        } else {
          state.pollTimer = setTimeout(pollOnce, 2000);
        }
      }
    };
    state.pollTimer = setTimeout(pollOnce, 750);
  }

  async function fetchJobSnapshotDetailed(jobId) {
    try {
      const res = await fetch(`/api/jobs/${jobId}`, { cache: "no-store" });
      if (res.status === 404 || res.status === 401 || res.status === 403) {
        return { ok: false, fatal: true, status: res.status, data: null };
      }
      if (!res.ok) return { ok: false, fatal: false, status: res.status, data: null };
      const data = await res.json();
      return { ok: true, fatal: false, status: res.status, data };
    } catch (_) {
      return { ok: false, fatal: false, status: 0, data: null };
    }
  }

  async function fetchJobSnapshot(jobId, callback) {
    const res = await fetchJobSnapshotDetailed(jobId);
    if (!res.ok || !res.data) return false;
    callback(res.data);
    return true;
  }

  function buildSingleDownloadUrl(jobId, outputId, finalName) {
    const params = new URLSearchParams({ output_id: outputId, name: finalName });
    return `/api/jobs/${jobId}/download?${params.toString()}`;
  }

  async function flushPendingPatchOutputs() {
    clearTimeout(state.patchDebounce);
    state.patchDebounce = null;
    const args = state.pendingPatchArgs;
    if (!args) return;
    state.pendingPatchArgs = null;
    try {
      await fetch(`/api/jobs/${args.jobId}/outputs`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          names: args.namesMap,
          selected_ids: args.selectedIds,
        }),
      });
    } catch (_) {}
  }

  function schedulePatchOutputs(jobId, namesMap, selectedIds) {
    state.pendingPatchArgs = {
      jobId,
      namesMap: { ...namesMap },
      selectedIds: [...selectedIds],
    };
    clearTimeout(state.patchDebounce);
    state.patchDebounce = setTimeout(() => {
      flushPendingPatchOutputs();
    }, 260);
  }

  /**
   * Stream directly from HTTP response body to disk via File System Access API (0 MB RAM buffering)
   */
  async function saveSingleWithPicker(url, suggestedName, targetFmt, feedbackEl, fallbackLink) {
    if (!window.showSaveFilePicker) {
      fallbackLink.click();
      return;
    }
    const ext =
      getExt(suggestedName) ||
      (targetFmt === "docx" ? ".docx" : targetFmt === "xlsx" ? ".xlsx" : targetFmt === "img" ? ".png" : ".pdf");
    let mime = MIME_PDF;
    let desc = "Tài liệu PDF (.pdf)";
    if (ext === ".docx") {
      mime = MIME_DOCX;
      desc = "Microsoft Word (.docx)";
    } else if (ext === ".xlsx") {
      mime = MIME_XLSX;
      desc = "Bảng tính Excel (.xlsx)";
    } else if (ext === ".png") {
      mime = MIME_PNG;
      desc = "Ảnh PNG (.png)";
    } else if (ext === ".jpg" || ext === ".jpeg") {
      mime = MIME_JPEG;
      desc = "Ảnh JPEG (.jpg)";
    }
    try {
      feedbackEl.hidden = false;
      feedbackEl.textContent = "Đang mở hộp thoại chọn ổ đĩa / thư mục lưu tệp…";
      const handle = await window.showSaveFilePicker({
        suggestedName,
        types: [{ description: desc, accept: { [mime]: [ext] } }],
      });
      const res = await fetch(url);
      if (!res.ok || !res.body) throw new Error("Download stream error");
      const writable = await handle.createWritable();
      await res.body.pipeTo(writable);
      feedbackEl.textContent = `✓ Đã lưu thành công "${handle.name}" vào vị trí bạn chọn.`;
    } catch (err) {
      if (err && err.name === "AbortError") {
        feedbackEl.hidden = true;
        return;
      }
      feedbackEl.hidden = true;
      fallbackLink.click();
    }
  }

  async function saveBatchToFolder(jobId, items, feedbackEl, fallbackZipLink) {
    if (!window.showDirectoryPicker) {
      fallbackZipLink.click();
      return;
    }
    try {
      feedbackEl.hidden = false;
      feedbackEl.textContent = "Đang mở hộp thoại chọn thư mục đích trên máy tính…";
      const dirHandle = await window.showDirectoryPicker({ mode: "readwrite" });
      const usedNames = new Set();
      let saved = 0;
      let renamedCollisions = 0;
      const fileExistsInDir = async (fname) => {
        try {
          await dirHandle.getFileHandle(fname);
          return true;
        } catch (_) {
          return false;
        }
      };
      for (const item of items) {
        const ext = getExt(item.finalName) || ".pdf";
        const baseStem = stripExt(item.finalName, ext);
        let uniqueName = `${baseStem}${ext}`;
        let serial = 1;
        let collided = false;
        while (usedNames.has(uniqueName.toLowerCase()) || (await fileExistsInDir(uniqueName))) {
          uniqueName = `${baseStem} (${serial})${ext}`;
          serial++;
          collided = true;
        }
        if (collided) renamedCollisions++;
        usedNames.add(uniqueName.toLowerCase());

        feedbackEl.textContent = `Đang lưu (${saved + 1}/${items.length}): ${uniqueName}…`;
        const url = buildSingleDownloadUrl(jobId, item.outputId, uniqueName);
        const res = await fetch(url);
        if (!res.ok || !res.body) throw new Error("Stream failed");
        const fileHandle = await dirHandle.getFileHandle(uniqueName, { create: true });
        const writable = await fileHandle.createWritable();
        await res.body.pipeTo(writable);
        saved++;
      }
      feedbackEl.textContent =
        renamedCollisions > 0
          ? `✓ Đã lưu trọn bộ ${saved} tệp vào thư mục "${dirHandle.name}" (tự thêm hậu tố cho ${renamedCollisions} tệp trùng tên để không ghi đè tệp có sẵn).`
          : `✓ Đã lưu trọn bộ ${saved} tệp vào thư mục "${dirHandle.name}".`;
    } catch (err) {
      if (err && err.name === "AbortError") {
        feedbackEl.hidden = true;
        return;
      }
      feedbackEl.hidden = true;
      fallbackZipLink.click();
    }
  }

  function openQuickPreview(outputId) {
    if (outputId && els.selectPreviewOutput) {
      els.selectPreviewOutput.value = outputId;
      state.previewLoadedFor = "";
    }
    els.drawerPreview.open = true;
    loadPreviewForSelected();
    els.drawerPreview.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  function isAdvancedToolsEnabled() {
    try {
      return (
        Boolean(state.user && state.user.role === "Admin") &&
        localStorage.getItem("autosuite_show_advanced_tools") === "1"
      );
    } catch (_) {
      return false;
    }
  }

  function renderDownloadScreen(job, options = {}) {
    const preserveDrawers = Boolean(options.preserveDrawers);
    const wasPreviewOpen = preserveDrawers && els.drawerPreview.open;
    const wasAiOpen = preserveDrawers && els.drawerAi && els.drawerAi.open;

    state.currentJob = job;
    if (!wasPreviewOpen) {
      state.previewLoadedFor = "";
      els.drawerPreview.open = false;
    }
    if (els.drawerAi && !wasAiOpen) {
      els.drawerAi.open = false;
    }
    els.singleSaveFeedback.hidden = true;
    els.batchSaveFeedback.hidden = true;

    const isDocx = job.target_format === "docx";
    const isXlsx = job.target_format === "xlsx";
    const isImg = job.target_format === "img";
    const defaultExt = isDocx ? ".docx" : isXlsx ? ".xlsx" : isImg ? ".png" : ".pdf";
    const hasAnyXlsxPreview = (job.outputs || []).some((o) => o.has_preview_blocks);
    // Allow inline table preview for .xlsx outputs whenever preview_blocks are available
    if (els.drawerPreview) els.drawerPreview.hidden = isXlsx && !hasAnyXlsxPreview;

    // Render structured Diagnostics Card for any issues
    const allIssues = [];
    if (job.error_message) {
      allIssues.push({ severity: "error", file: "Hệ thống", message_vi: job.error_message });
    }
    for (const s of job.sources || []) {
      for (const iss of s.issues || []) {
        allIssues.push({ severity: iss.severity, file: s.original_name, message_vi: iss.message_vi });
      }
    }
    for (const o of job.outputs || []) {
      for (const iss of o.issues || []) {
        allIssues.push({ severity: iss.severity, file: o.final_name, message_vi: iss.message_vi });
      }
    }

    // FR-011 Batch Outcome Summary Strip (Total Source / Succeeded / Failed / Skipped)
    const sourcesList = job.sources || [];
    const totalSrc = sourcesList.length;
    const okSrc = sourcesList.filter((s) => s.status === "converted").length;
    const failSources = sourcesList.filter((s) => s.status === "failed");
    const failSrc = failSources.length;
    const skipSrc = sourcesList.filter((s) => s.status === "skipped").length;
    const outputs = job.outputs || [];

    els.downloadIssues.innerHTML = "";
    if (allIssues.length > 0) {
      const hasError = allIssues.some((i) => i.severity !== "warning");
      const card = document.createElement("div");
      card.className = hasError ? "diag-card" : "diag-card warn-only";
      const title = document.createElement("div");
      title.className = "diag-title";
      title.textContent = hasError
        ? `Chi tiết tệp cần lưu ý (${allIssues.length})`
        : `Lưu ý sau khi chuyển đổi (${allIssues.length})`;
      const ul = document.createElement("ul");
      ul.className = "diag-list";
      for (const iss of allIssues) {
        const li = document.createElement("li");
        li.className = iss.severity === "warning" ? "diag-row warn" : "diag-row";
        const strong = document.createElement("strong");
        strong.textContent = `${iss.file}:`;
        const span = document.createElement("span");
        span.textContent = iss.message_vi;
        li.append(strong, span);
        ul.appendChild(li);
      }
      card.append(title, ul);

      // US3 Scenario 3: Retry ONLY failed files without discarding succeeded outputs on server
      if (failSrc > 0 && outputs.length > 0 && state.lastSubmittedFiles.length > 0) {
        const failedNames = new Set(failSources.map((s) => (s.original_name || "").toLowerCase()));
        const retryFiles = state.lastSubmittedFiles.filter((f) =>
          failedNames.has((f.name || "").toLowerCase())
        );
        if (retryFiles.length > 0) {
          const actRow = document.createElement("div");
          actRow.className = "diag-actions-row";
          const retryBtn = document.createElement("button");
          retryBtn.type = "button";
          retryBtn.className = "btn-mini";
          retryBtn.textContent = `↻ Thử lại tệp lỗi (${retryFiles.length})`;
          retryBtn.addEventListener("click", () => {
            cleanupActiveTransport();
            stopActiveDocChat();
            state.files = [...retryFiles];
            inspectAndRenderStaging();
            navigateView("upload", true);
            showToast(`Đã nạp lại ${retryFiles.length} tệp lỗi — các tệp đã xong vẫn được giữ nguyên trong phiên cũ.`);
          });
          actRow.appendChild(retryBtn);
          card.appendChild(actRow);
        }
      }

      els.downloadIssues.appendChild(card);
      els.downloadIssues.hidden = false;
    } else {
      els.downloadIssues.hidden = true;
    }

    if (els.batchOutcomeStrip) {
      const showOutcomeStrip = totalSrc > 1 || failSrc > 0 || skipSrc > 0;
      els.batchOutcomeStrip.hidden = !showOutcomeStrip;
      if (showOutcomeStrip) {
        if (els.outStatTotal) els.outStatTotal.textContent = String(totalSrc);
        if (els.outStatOk) els.outStatOk.textContent = String(okSrc);
        if (els.outStatFail) els.outStatFail.textContent = String(failSrc);
        if (els.outStatFailWrap) els.outStatFailWrap.hidden = failSrc === 0;
        if (els.outStatSkip) els.outStatSkip.textContent = String(skipSrc);
        if (els.outStatSkipWrap) els.outStatSkipWrap.hidden = skipSrc === 0;
      }
    }

    if (outputs.length === 0) {
      els.emptyCard.hidden = false;
      els.btnRetryKeepFiles.hidden = state.lastSubmittedFiles.length === 0;
      els.singleCard.hidden = true;
      els.batchCard.hidden = true;
      els.optionalDrawers.hidden = true;
      els.footerBar.hidden = true;
      els.guestHistoryNudge.hidden = true;
      return;
    }

    const showAdvanced = isAdvancedToolsEnabled();
    const canUseAiDrawer = Boolean(
      state.user || (state.capabilities && state.capabilities.require_auth === false)
    );
    els.emptyCard.hidden = true;
    els.optionalDrawers.hidden = false;
    els.footerBar.hidden = false;
    // US5: Expose collapsed AI suggestion drawer for PDF batches to all authenticated users
    if (els.drawerAi) els.drawerAi.hidden = !canUseAiDrawer || isDocx || isImg || isXlsx;
    if (els.downloadReportLinks) {
      els.downloadReportLinks.hidden = !(showAdvanced || totalSrc > 1 || failSrc > 0 || skipSrc > 0);
    }
    els.guestHistoryNudge.hidden = Boolean(state.user);

    els.linkReportCsv.href = `/api/jobs/${job.job_id}/report.csv`;
    els.linkReportJson.href = `/api/jobs/${job.job_id}/report.json`;

    const ocrAppliedText = ocrLangLabel(job.ocr_language || "vie");
    const syncOutputOptionLabels = (outputId, newName) => {
      [els.selectPreviewOutput, els.selectChatOutput].forEach((sel) => {
        if (!sel) return;
        const opt = Array.from(sel.options).find((o) => o.value === outputId);
        if (opt) opt.textContent = newName;
      });
    };

    const elapsedStr = job.elapsed_seconds ? `Hoàn thành trong ${job.elapsed_seconds} giây` : "";
    const supportsSavePicker = typeof window.showSaveFilePicker === "function";
    const supportsDirPicker = typeof window.showDirectoryPicker === "function";

    if (outputs.length === 1) {
      els.singleCard.hidden = false;
      els.batchCard.hidden = true;

      const out = outputs[0];
      const outIsXlsx = isXlsx || getExt(out.final_name) === ".xlsx";
      const outExt = getExt(out.final_name) || (outIsXlsx ? ".xlsx" : defaultExt);
      els.singleElapsed.textContent = elapsedStr;
      els.singleExtBadge.textContent = outIsXlsx
        ? "XLSX"
        : isDocx
          ? "DOCX"
          : isImg
            ? outExt.replace(".", "").toUpperCase()
            : "PDF";
      els.singleExtBadge.className = `ext-icon-badge ${outIsXlsx ? "xlsx" : isDocx ? "docx" : isImg ? "img" : "pdf"}`;
      els.singleExtLocked.textContent = outExt;
      const hideSinglePreview = outIsXlsx && !out.has_preview_blocks;
      if (els.btnSingleQuickPreview) els.btnSingleQuickPreview.hidden = hideSinglePreview;
      if (els.drawerPreview) els.drawerPreview.hidden = hideSinglePreview;

      const initialStem = stripExt(out.final_name, outExt);
      els.singleNameStem.value = initialStem;

      els.singleMetaChips.innerHTML = "";
      const addChip = (txt, tone = "") => {
        const s = document.createElement("span");
        s.className = tone === true || tone === "good" ? "meta-chip good" : tone === "warn" ? "meta-chip warn" : "meta-chip";
        s.textContent = txt;
        els.singleMetaChips.appendChild(s);
      };
      addChip(formatBytes(out.byte_size || 0));
      if (!isImg && !outIsXlsx) addChip(`${out.page_count || 1} trang`);
      if (out.detail_label) {
        addChip(`✓ ${out.detail_label}`, "good");
      } else if (isDocx) {
        if (out.conversion_mode === "visual_layout") {
          addChip("✓ Giữ nguyên 100% bố cục & hình ảnh", "good");
        } else if (out.table_count > 0) {
          addChip(`✓ Giữ nguyên ${out.table_count} bảng biểu`, "good");
        } else if (out.conversion_mode === "pdf2docx_layout") {
          addChip("✓ Giữ nguyên bố cục & định dạng Word", "good");
        } else {
          addChip("✓ Văn bản Word chỉnh sửa được", "good");
        }
      } else if (out.searchable_text === true) {
        addChip(`✓ Chuẩn A4 · OCR ${ocrAppliedText} · Tìm kiếm được`, "good");
      } else if (out.searchable_text === false) {
        addChip(`⚠ OCR (${ocrAppliedText}): chưa nhận diện được chữ — hãy mở Xem trước kiểm tra`, "warn");
      } else if (out.searchable_text === null) {
        addChip("✓ Xuất chuẩn từ Word / Office", "good");
      }

      const syncSingleLinks = () => {
        const safeStem = cleanStemClient(els.singleNameStem.value);
        const safeFull = `${safeStem}${outExt}`;
        const dlUrl = buildSingleDownloadUrl(job.job_id, out.output_id, safeFull);
        els.btnSingleDownload.href = dlUrl;
        els.btnSingleDownload.setAttribute("download", safeFull);
        if (els.btnSingleDownloadTxt) {
          els.btnSingleDownloadTxt.setAttribute("download", `${safeStem}.txt`);
        }
        out.final_name = safeFull;
        syncOutputOptionLabels(out.output_id, safeFull);
      };
      syncSingleLinks();

      els.singleNameStem.oninput = () => {
        syncSingleLinks();
        schedulePatchOutputs(job.job_id, { [out.output_id]: out.final_name }, [out.output_id]);
      };
      els.singleNameStem.onblur = () => {
        const cleaned = cleanStemClient(els.singleNameStem.value);
        if (els.singleNameStem.value !== cleaned) {
          els.singleNameStem.value = cleaned;
          syncSingleLinks();
          schedulePatchOutputs(job.job_id, { [out.output_id]: out.final_name }, [out.output_id]);
        }
      };

      els.btnSingleSaveAs.hidden = !supportsSavePicker;
      els.btnSingleSaveAs.onclick = () => {
        syncSingleLinks();
        saveSingleWithPicker(
          els.btnSingleDownload.href,
          out.final_name,
          job.target_format,
          els.singleSaveFeedback,
          els.btnSingleDownload
        );
      };

      els.btnSingleQuickPreview.onclick = () => openQuickPreview(out.output_id);
      if (els.btnSingleQuickChat) {
        const canChat = !isImg && !outIsXlsx;
        els.btnSingleQuickChat.hidden = !canChat;
        els.btnSingleQuickChat.onclick = () => openQuickDocChat(out.output_id);
      }

      // Copy extracted text & Download .TXT for PDF/DOCX
      if (els.singleTextTools) {
        const canText = !isImg && !outIsXlsx;
        els.singleTextTools.hidden = !canText;
        if (canText) {
          els.btnSingleDownloadTxt.href = `/api/jobs/${job.job_id}/outputs/${out.output_id}/text?download=1`;
          els.btnSingleDownloadTxt.setAttribute(
            "download",
            `${cleanStemClient(stripExt(out.final_name, outExt))}.txt`
          );
          els.btnSingleCopyText.onclick = async () => {
            els.btnSingleCopyText.disabled = true;
            try {
              const r = await fetch(`/api/jobs/${job.job_id}/outputs/${out.output_id}/text`, {
                cache: "no-store",
              });
              const d = await r.json();
              if (!r.ok || !d.has_text) {
                showToast("Tài liệu chưa có lớp chữ (hãy chạy OCR trước khi sao chép).", true);
                return;
              }
              await navigator.clipboard.writeText(d.text);
              showToast(`✓ Đã sao chép toàn bộ chữ (${d.page_count} trang) vào bộ nhớ tạm!`);
            } catch (_) {
              showToast("Không sao chép được tự động — hãy bấm Tải chữ (.TXT).", true);
            } finally {
              els.btnSingleCopyText.disabled = false;
            }
          };
        }
      }

      // Zero re-upload Job Chaining ("Làm tiếp ngay với tệp này")
      if (els.singleChainStrip) {
        const isPdfOut = !isDocx && !isImg && !outIsXlsx;
        els.singleChainStrip.hidden = !isPdfOut;
        if (isPdfOut) {
          els.singleChainStrip.querySelectorAll(".chain-btn").forEach((btn) => {
            btn.onclick = () => triggerChainFromOutput(job.job_id, out.output_id, btn.dataset.chain);
          });
        }
      }
    } else {
      els.singleCard.hidden = true;
      els.batchCard.hidden = false;
      els.batchElapsed.textContent = elapsedStr;

      const namesMap = {};
      const selectedSet = new Set();
      const rowCheckboxes = [];
      const rowEntries = [];
      outputs.forEach((o) => {
        namesMap[o.output_id] = o.final_name;
        if (o.selected !== false) selectedSet.add(o.output_id);
      });

      const refreshDuplicateBadges = () => {
        const freq = new Map();
        for (const entry of rowEntries) {
          const k = (namesMap[entry.out.output_id] || "").toLowerCase();
          freq.set(k, (freq.get(k) || 0) + 1);
        }
        for (const entry of rowEntries) {
          const k = (namesMap[entry.out.output_id] || "").toLowerCase();
          const isDup = (freq.get(k) || 0) > 1;
          entry.group.classList.toggle("input-invalid", isDup);
          entry.dupWarnEl.hidden = !isDup;
        }
      };

      const refreshBatchTopBar = () => {
        const chosen = outputs.filter((o) => selectedSet.has(o.output_id));
        const sumBytes = chosen.reduce((acc, o) => acc + (o.byte_size || 0), 0);
        els.batchTitle.textContent = `${chosen.length}/${outputs.length} tệp sẵn sàng tải xuống (${formatBytes(sumBytes)})`;

        els.chkBatchSelectAll.checked = chosen.length === outputs.length;
        els.chkBatchSelectAll.indeterminate =
          chosen.length > 0 && chosen.length < outputs.length;
        els.batchSelectAllLabel.textContent = `Chọn tất cả (${chosen.length}/${outputs.length})`;

        const idsCsv = chosen.map((o) => o.output_id).join(",");
        const namesJson = JSON.stringify(namesMap);
        const zipParams = new URLSearchParams({ ids: idsCsv });
        // Avoid URI-too-long on large batches — server already tracks edited_names via PATCH
        if (namesJson.length <= 1200) {
          zipParams.set("names", namesJson);
        }
        if (chosen.length > 0) {
          els.btnBatchZip.href = `/api/jobs/${job.job_id}/download-zip?${zipParams.toString()}`;
          els.btnBatchZip.setAttribute(
            "download",
            isDocx
              ? "AutoSuite-Word.zip"
              : isXlsx
                ? "AutoSuite-Excel.zip"
                : isImg
                  ? "AutoSuite-Images.zip"
                  : "AutoSuite-PDF.zip"
          );
          els.btnBatchZip.removeAttribute("aria-disabled");
          els.btnBatchZip.tabIndex = 0;
        } else {
          els.btnBatchZip.removeAttribute("href");
          els.btnBatchZip.setAttribute("aria-disabled", "true");
          els.btnBatchZip.tabIndex = -1;
        }
        els.btnBatchZip.style.pointerEvents = chosen.length ? "auto" : "none";
        els.btnBatchZip.style.opacity = chosen.length ? "1" : "0.5";
        els.btnBatchFolder.disabled = chosen.length === 0;

        if (els.btnBatchMergePdfs) {
          const pdfChosen = chosen.filter((o) => getExt(o.final_name) === ".pdf");
          const totalPdfs = outputs.filter((o) => getExt(o.final_name) === ".pdf").length;
          els.btnBatchMergePdfs.hidden = totalPdfs < 2;
          els.btnBatchMergePdfs.disabled = pdfChosen.length < 2;
          els.btnBatchMergePdfs.textContent =
            pdfChosen.length >= 2
              ? `🔗 Ghép ${pdfChosen.length} PDF đã chọn thành 1 tệp`
              : "🔗 Chọn ≥ 2 PDF để ghép";
        }
      };

      els.btnBatchZip.onclick = async (ev) => {
        if (!state.pendingPatchArgs) return;
        ev.preventDefault();
        await flushPendingPatchOutputs();
        window.location.href = els.btnBatchZip.href;
      };

      els.batchList.innerHTML = "";
      outputs.forEach((out) => {
        const outExt = getExt(out.final_name) || defaultExt;
        const li = document.createElement("li");
        li.className = "batch-item";

        const chk = document.createElement("input");
        chk.type = "checkbox";
        chk.checked = selectedSet.has(out.output_id);
        chk.setAttribute("aria-label", `Chọn tải tệp ${out.final_name}`);
        chk.style.width = "18px";
        chk.style.height = "18px";
        rowCheckboxes.push({ chk, outputId: out.output_id });

        const mainDiv = document.createElement("div");
        mainDiv.className = "batch-item-main";

        const group = document.createElement("div");
        group.className = "stem-input-group";
        const stemInput = document.createElement("input");
        stemInput.type = "text";
        stemInput.className = "name-stem-input";
        stemInput.setAttribute("aria-label", `Đổi tên tệp ${out.source_label || out.final_name}`);
        stemInput.style.fontSize = "0.9rem";
        stemInput.style.padding = "0.38rem 0.6rem";
        stemInput.value = stripExt(out.final_name, outExt);
        const extSpan = document.createElement("span");
        extSpan.className = "ext-locked-pill";
        extSpan.textContent = outExt;
        group.append(stemInput, extSpan);

        const dupWarnEl = document.createElement("div");
        dupWarnEl.className = "batch-dup-warn";
        dupWarnEl.textContent = "⚠ Trùng tên với tệp khác trong lô — hệ thống sẽ tự thêm hậu tố khi tải";
        dupWarnEl.hidden = true;

        const metaDiv = document.createElement("div");
        metaDiv.className = "batch-item-meta";
        const outIsXlsx = isXlsx || getExt(out.final_name) === ".xlsx";
        const detail = out.detail_label
          ? out.detail_label
          : outIsXlsx
            ? "Bảng tính Excel (.xlsx)"
            : isDocx
              ? out.conversion_mode === "visual_layout"
                ? "Giữ nguyên bố cục"
                : `Giữ ${out.table_count || 0} bảng`
              : out.searchable_text === true
                ? `OCR ${ocrAppliedText} · A4`
                : out.searchable_text === false
                  ? `⚠ OCR (${ocrAppliedText}): chưa nhận diện được chữ — cần xem lại`
                  : "PDF chuẩn";
        metaDiv.textContent = `Nguồn: ${out.source_label} · ${isImg || outIsXlsx ? "" : `${out.page_count || 1} trang · `}${detail} · ${formatBytes(out.byte_size || 0)}`;
        mainDiv.append(group, dupWarnEl, metaDiv);

        let txtLink = null;
        // Batch per-file quick text export & zero re-upload chaining tools
        if (!isImg && !outIsXlsx) {
          const extraRow = document.createElement("div");
          extraRow.className = "batch-extra-row";

          const copyBtn = document.createElement("button");
          copyBtn.type = "button";
          copyBtn.className = "btn-mini";
          copyBtn.textContent = "📋 Chép chữ";
          copyBtn.addEventListener("click", async () => {
            copyBtn.disabled = true;
            try {
              const r = await fetch(`/api/jobs/${job.job_id}/outputs/${out.output_id}/text`, { cache: "no-store" });
              const d = await r.json();
              if (!r.ok || !d.has_text) {
                showToast("Tệp này chưa có lớp chữ (hãy OCR trước).", true);
              } else {
                await navigator.clipboard.writeText(d.text);
                showToast(`✓ Đã sao chép chữ của ${out.final_name}!`);
              }
            } catch (_) {
              showToast("Không sao chép được tự động — hãy bấm tải .TXT.", true);
            } finally {
              copyBtn.disabled = false;
            }
          });

          txtLink = document.createElement("a");
          txtLink.className = "btn-mini";
          txtLink.href = `/api/jobs/${job.job_id}/outputs/${out.output_id}/text?download=1`;
          txtLink.setAttribute("download", `${cleanStemClient(stripExt(out.final_name, outExt))}.txt`);
          txtLink.textContent = "⬇ .TXT";
          extraRow.append(copyBtn, txtLink);

          if (!isDocx) {
            [
              ["compress", "🗜 Nén"],
              ["docx", "📝 Word"],
              ["xlsx", "📊 Excel"],
              ["watermark", "✍ Đóng dấu"],
            ].forEach(([act, lbl]) => {
              const cBtn = document.createElement("button");
              cBtn.type = "button";
              cBtn.className = "btn-mini chain-btn";
              cBtn.textContent = lbl;
              cBtn.addEventListener("click", () => triggerChainFromOutput(job.job_id, out.output_id, act));
              extraRow.appendChild(cBtn);
            });
          }
          mainDiv.appendChild(extraRow);
        }

        const actWrap = document.createElement("div");
        actWrap.className = "batch-item-actions";

        const viewBtn = document.createElement("button");
        viewBtn.type = "button";
        viewBtn.className = "btn-mini";
        viewBtn.textContent = "👁 Xem";
        viewBtn.hidden = outIsXlsx && !out.has_preview_blocks;
        viewBtn.addEventListener("click", () => openQuickPreview(out.output_id));

        const dlA = document.createElement("a");
        dlA.className = "btn btn-emerald btn-mini-dl";
        dlA.textContent = "⬇ Tải";
        const updateRowLink = () => {
          const safeStem = cleanStemClient(stemInput.value);
          const full = `${safeStem}${outExt}`;
          namesMap[out.output_id] = full;
          out.final_name = full;
          dlA.href = buildSingleDownloadUrl(job.job_id, out.output_id, full);
          dlA.setAttribute("download", full);
          if (txtLink) txtLink.setAttribute("download", `${safeStem}.txt`);
          syncOutputOptionLabels(out.output_id, full);
        };
        updateRowLink();
        rowEntries.push({ out, group, stemInput, dupWarnEl, outExt, txtLink });

        stemInput.addEventListener("input", () => {
          updateRowLink();
          refreshDuplicateBadges();
          refreshBatchTopBar();
          schedulePatchOutputs(job.job_id, namesMap, Array.from(selectedSet));
        });
        stemInput.addEventListener("blur", () => {
          const cleaned = cleanStemClient(stemInput.value);
          if (stemInput.value !== cleaned) {
            stemInput.value = cleaned;
            updateRowLink();
            refreshDuplicateBadges();
            refreshBatchTopBar();
            schedulePatchOutputs(job.job_id, namesMap, Array.from(selectedSet));
          }
        });
        chk.addEventListener("change", () => {
          if (chk.checked) selectedSet.add(out.output_id);
          else selectedSet.delete(out.output_id);
          refreshBatchTopBar();
          schedulePatchOutputs(job.job_id, namesMap, Array.from(selectedSet));
        });

        actWrap.append(viewBtn, dlA);
        li.append(chk, mainDiv, actWrap);
        els.batchList.appendChild(li);
      });
      refreshDuplicateBadges();

      els.chkBatchSelectAll.onchange = () => {
        const wantAll = els.chkBatchSelectAll.checked;
        selectedSet.clear();
        rowCheckboxes.forEach(({ chk, outputId }) => {
          chk.checked = wantAll;
          if (wantAll) selectedSet.add(outputId);
        });
        refreshBatchTopBar();
        schedulePatchOutputs(job.job_id, namesMap, Array.from(selectedSet));
      };

      refreshBatchTopBar();
      if (els.btnBatchMergePdfs) {
        els.btnBatchMergePdfs.onclick = async () => {
          const pdfIds = outputs
            .filter((o) => selectedSet.has(o.output_id) && getExt(o.final_name) === ".pdf")
            .map((o) => o.output_id);
          if (pdfIds.length < 2) {
            showToast("Hãy tích chọn ít nhất 2 tệp PDF để ghép.", true);
            return;
          }
          cleanupActiveTransport();
          stopActiveDocChat();
          state.parentJobId = job.job_id;
          navigateView("converting", true);
          startElapsedClock();
          els.progressFill.classList.add("active-shimmer");
          updateProgressUI(22, `Đang ghép ${pdfIds.length} tệp PDF thành 1 tệp…`, "Không cần tải tệp lên lại.", "Đang khởi tạo…");
          try {
            const res = await fetch(`/api/jobs/${job.job_id}/merge-outputs`, {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ output_ids: pdfIds, merged_name: "Tai-lieu-gop.pdf" }),
            });
            const data = await res.json();
            if (!res.ok || !data.job_id) {
              cleanupActiveTransport();
              showToast((data && data.error) || "Không thể ghép các tệp PDF này.", true);
              navigateView("download", false, job.job_id);
              return;
            }
            state.currentJob = data;
            watchJobProgress(data.job_id);
          } catch (_) {
            cleanupActiveTransport();
            showToast("Lỗi kết nối khi ghép PDF.", true);
            navigateView("download", false, job.job_id);
          }
        };
      }
      els.btnBatchFolder.hidden = !supportsDirPicker;
      els.btnBatchFolder.onclick = () => {
        const items = outputs
          .filter((o) => selectedSet.has(o.output_id))
          .map((o) => ({ outputId: o.output_id, finalName: namesMap[o.output_id] }));
        if (items.length > 0) {
          saveBatchToFolder(job.job_id, items, els.batchSaveFeedback, els.btnBatchZip);
        }
      };
    }

    // Populate Preview Selector
    const prevSelected = els.selectPreviewOutput.value;
    els.selectPreviewOutput.innerHTML = "";
    outputs.forEach((o) => {
      const opt = document.createElement("option");
      opt.value = o.output_id;
      opt.textContent = o.final_name;
      els.selectPreviewOutput.appendChild(opt);
    });
    if (prevSelected && outputs.some((o) => o.output_id === prevSelected)) {
      els.selectPreviewOutput.value = prevSelected;
    }
    els.previewSelectorRow.hidden = outputs.length <= 1;
    setupDocChatForJob(job, outputs, !isImg);
    renderAiSuggestions(job);

    if (wasPreviewOpen) {
      loadPreviewForSelected();
    }
  }

  async function loadPreviewForSelected() {
    const job = state.currentJob;
    if (!job || !job.outputs || !job.outputs.length) return;
    const outId = els.selectPreviewOutput.value || job.outputs[0].output_id;
    const outObj = job.outputs.find((o) => o.output_id === outId) || job.outputs[0];
    const outExt = getExt((outObj && outObj.final_name) || "");
    const isDocx = job.target_format === "docx" || outExt === ".docx";
    const isXlsx = job.target_format === "xlsx" || outExt === ".xlsx";
    const isImg = job.target_format === "img" || [".png", ".jpg", ".jpeg", ".webp"].includes(outExt);
    const cacheKey = `${job.job_id}:${outId}`;

    if (!isDocx && !isXlsx) {
      const viewUrl = `/api/jobs/${job.job_id}/outputs/${outId}/view`;
      els.linkPreviewNewtab.href = viewUrl;
      els.linkPreviewNewtab.textContent = isImg
        ? "Mở ảnh trong tab mới ↗"
        : "Mở PDF trong tab mới ↗";
      els.linkPreviewNewtab.hidden = false;
    } else {
      els.linkPreviewNewtab.hidden = true;
    }

    if (state.previewLoadedFor === cacheKey) return;
    state.previewLoadedFor = cacheKey;

    els.previewContainer.innerHTML = "";
    els.previewContainer.classList.remove("is-iframe");

    if (isImg) {
      const img = document.createElement("img");
      img.className = "preview-slide-img";
      img.alt = "Xem trước ảnh xuất từ PDF";
      img.src = `/api/jobs/${job.job_id}/outputs/${outId}/view`;
      els.previewContainer.appendChild(img);
      return;
    }
    if (!isDocx && !isXlsx) {
      const viewUrl = `/api/jobs/${job.job_id}/outputs/${outId}/view`;
      const isCompactMobile = window.matchMedia && window.matchMedia("(max-width: 680px)").matches;
      if (isCompactMobile) {
        const card = document.createElement("div");
        card.className = "preview-mobile-pdf-card";
        const p = document.createElement("p");
        p.textContent =
          "Trình duyệt di động không hỗ trợ cuộn PDF nhúng trong khung. Hãy mở trực tiếp trong tab mới để xem sắc nét toàn màn hình.";
        const openBtn = document.createElement("a");
        openBtn.className = "btn btn-cobalt";
        openBtn.href = viewUrl;
        openBtn.target = "_blank";
        openBtn.rel = "noopener";
        openBtn.textContent = "📄 Mở PDF trong tab mới ↗";
        card.append(p, openBtn);
        els.previewContainer.appendChild(card);
        return;
      }
      els.previewContainer.classList.add("is-iframe");
      const iframe = document.createElement("iframe");
      iframe.className = "preview-iframe";
      iframe.loading = "lazy";
      iframe.title = "Xem trước tài liệu PDF";
      iframe.src = viewUrl;
      els.previewContainer.appendChild(iframe);
      return;
    }

    const loading = document.createElement("div");
    loading.className = "muted-meta";
    loading.textContent = isXlsx
      ? "Đang dựng bản xem trước bảng tính Excel…"
      : "Đang dựng bản xem trước Word…";
    els.previewContainer.appendChild(loading);

    try {
      const res = await fetch(`/api/jobs/${job.job_id}/outputs/${outId}/preview-blocks`, {
        cache: "no-store",
      });
      if (res.status === 401) {
        handleSessionExpired("Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.");
        return;
      }
      const data = await res.json();
      els.previewContainer.innerHTML = "";
      const blocks = data.blocks || [];
      if (!blocks.length) {
        const empty = document.createElement("div");
        empty.className = "muted-meta";
        empty.textContent = isXlsx
          ? "Tệp bảng tính Excel (.xlsx) đã sẵn sàng tải xuống."
          : "Tệp Word (.docx) đã sẵn sàng tải xuống.";
        els.previewContainer.appendChild(empty);
        return;
      }
      let curPage = 0;
      for (const blk of blocks) {
        if (blk.page !== curPage) {
          curPage = blk.page;
          const pg = document.createElement("div");
          pg.className = "preview-page-sep";
          pg.textContent = blk.sheet_name
            ? `— ${blk.sheet_name} —`
            : isXlsx
              ? `— Trang tính ${curPage} —`
              : `— Trang ${curPage} —`;
          els.previewContainer.appendChild(pg);
        }
        if (blk.type === "image_page" && blk.media) {
          const img = document.createElement("img");
          img.className = "preview-slide-img";
          img.loading = "lazy";
          img.alt = `Trang ${blk.page}`;
          img.src = `/api/jobs/${job.job_id}/outputs/${outId}/media/${encodeURIComponent(blk.media)}`;
          els.previewContainer.appendChild(img);
        } else if (blk.type === "table" && Array.isArray(blk.rows)) {
          const scroller = document.createElement("div");
          scroller.className = "preview-table-scroll";
          const tbl = document.createElement("table");
          tbl.className = "preview-table";
          for (const row of blk.rows) {
            const tr = document.createElement("tr");
            for (const cell of row) {
              const td = document.createElement("td");
              td.textContent = String(cell ?? "");
              tr.appendChild(td);
            }
            tbl.appendChild(tr);
          }
          scroller.appendChild(tbl);
          els.previewContainer.appendChild(scroller);
        } else {
          const p = document.createElement(blk.heading ? "h4" : "p");
          p.style.margin = "0.35rem 0";
          p.textContent = String(blk.text || "");
          els.previewContainer.appendChild(p);
        }
      }
    } catch (_) {
      els.previewContainer.textContent = "Không tải được bản xem trước.";
    }
  }

  function syncAiRunButtonState() {
    if (!els.btnRunAi || !els.aiProvider) return;
    const isCloud = els.aiProvider.value === "openai";
    const promptOk = Boolean(els.aiPrompt && els.aiPrompt.value.trim());
    if (isCloud) {
      const consentOk = Boolean(els.aiConsent && els.aiConsent.checked);
      els.btnRunAi.disabled = !state.aiCloudConfigured || !consentOk || !promptOk;
    } else {
      const hasLocal = Boolean(els.aiOllamaModel && els.aiOllamaModel.value);
      els.btnRunAi.disabled = !hasLocal || !promptOk;
    }
  }

  async function refreshAiModels() {
    if (!els.aiOllamaModel) return;
    els.aiOllamaModel.innerHTML = "<option value=''>Đang kiểm tra bộ xử lý AI cục bộ…</option>";
    try {
      const res = await fetch("/api/ai/models", { cache: "no-store" });
      const data = await res.json();
      state.aiModelsLoaded = true;
      state.aiCloudConfigured = Boolean(data.openai_key_configured);
      if (data.default_openai_model && els.aiOpenaiModel) {
        els.aiOpenaiModel.value = data.default_openai_model;
      }
      if (els.aiProvider) {
        const openaiOpt = Array.from(els.aiProvider.options).find((o) => o.value === "openai");
        if (openaiOpt) {
          openaiOpt.disabled = !state.aiCloudConfigured;
          openaiOpt.textContent = state.aiCloudConfigured
            ? "AI trực tuyến (Cloud API)"
            : "AI trực tuyến (Chưa cấu hình API Key)";
        }
      }
      els.aiOllamaModel.innerHTML = "";
      if (data.models && data.models.length > 0) {
        for (const m of data.models) {
          const opt = document.createElement("option");
          opt.value = m;
          opt.textContent = m;
          els.aiOllamaModel.appendChild(opt);
        }
      } else {
        const opt = document.createElement("option");
        opt.value = "";
        opt.textContent = data.ollama_running
          ? "Chưa cài mô hình AI cục bộ"
          : "Bộ xử lý AI cục bộ chưa bật";
        els.aiOllamaModel.appendChild(opt);
        if (state.aiCloudConfigured && els.aiProvider && els.aiProvider.value === "ollama") {
          els.aiProvider.value = "openai";
          els.aiProvider.dispatchEvent(new Event("change"));
        }
      }
    } catch (_) {
      els.aiOllamaModel.innerHTML = "<option value=''>Chưa kết nối được bộ xử lý AI cục bộ</option>";
    } finally {
      syncAiRunButtonState();
    }
  }

  function renderAiSuggestions(job) {
    if (!els.aiResultsList || !els.btnApplyAiNames) return;
    els.aiResultsList.innerHTML = "";
    const withSug = (job.outputs || []).filter((o) => o.ai_suggestion || o.ai_error);
    const hasValidSug = withSug.some((o) => o.ai_suggestion);
    els.btnApplyAiNames.hidden = !hasValidSug;
    if (els.aiReviewConfirmWrap) els.aiReviewConfirmWrap.hidden = !hasValidSug;
    if (els.chkAiReviewed) els.chkAiReviewed.checked = false;
    els.btnApplyAiNames.disabled = true;
    for (const o of withSug) {
      const div = document.createElement("div");
      div.className = "ai-res-item";
      if (o.ai_suggestion) {
        const s = o.ai_suggestion;
        const badge =
          s.decision === "keep" ? "✓ Giữ" : s.decision === "skip" ? "⊘ Bỏ qua" : "👁 Xem lại";
        const row = document.createElement("div");
        row.className = "ai-res-row";
        const info = document.createElement("div");
        info.className = "ai-res-info";
        const strong = document.createElement("strong");
        strong.textContent = `${badge} · ${o.final_name} → ${s.suggested_basename}.pdf`;
        const sub = document.createElement("div");
        sub.className = "muted-meta";
        sub.textContent = `${s.category} — ${s.reason}`;
        info.append(strong, sub);

        const applyOneBtn = document.createElement("button");
        applyOneBtn.type = "button";
        applyOneBtn.className = "btn-mini";
        applyOneBtn.textContent = "Áp dụng tệp này";
        applyOneBtn.addEventListener("click", async () => {
          applyOneBtn.disabled = true;
          try {
            const names = { [o.output_id]: `${s.suggested_basename}.pdf` };
            const curSel = (job.outputs || [])
              .filter((x) => x.selected !== false)
              .map((x) => x.output_id);
            const nextSel =
              s.decision === "skip"
                ? curSel.filter((id) => id !== o.output_id)
                : Array.from(new Set([...curSel, o.output_id]));
            const res = await fetch(`/api/jobs/${job.job_id}/outputs`, {
              method: "PATCH",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ names, selected_ids: nextSel }),
            });
            if (res.ok) {
              const updated = await res.json();
              renderDownloadScreen(updated, { preserveDrawers: true });
              showToast(`✓ Đã áp dụng gợi ý cho ${s.suggested_basename}.pdf`);
            }
          } catch (_) {
            showToast("Không áp dụng được gợi ý AI cho tệp này.", true);
          } finally {
            applyOneBtn.disabled = false;
          }
        });
        row.append(info, applyOneBtn);
        div.appendChild(row);
      } else if (o.ai_error) {
        div.textContent = `⚠ ${o.final_name}: ${o.ai_error}`;
      }
      els.aiResultsList.appendChild(div);
    }
  }

  // Document Q&A & Summarization Chatbot
  function stopActiveDocChat() {
    if (state.chatAbort) {
      try {
        state.chatAbort.abort();
      } catch (_) {}
      state.chatAbort = null;
    }
    state.chatStreaming = false;
    if (els.btnChatSend) els.btnChatSend.hidden = false;
    if (els.btnChatStop) els.btnChatStop.hidden = true;
    if (els.inputDocChat) els.inputDocChat.disabled = false;
  }

  async function refreshDocChatStatus() {
    if (!els.docChatEnginePill) return;
    try {
      const res = await fetch("/api/chat/status", { cache: "no-store" });
      if (!res.ok) throw new Error("status");
      const info = await res.json();
      state.chatStatus = info;
      els.docChatEnginePill.className = "doc-chat-engine-pill";
      if (info.active_mode === "ollama") {
        els.docChatEnginePill.classList.add("local");
        els.docChatEnginePill.textContent = "● Trợ lý AI sẵn sàng";
      } else if (info.active_mode === "openai") {
        els.docChatEnginePill.classList.add("cloud");
        els.docChatEnginePill.textContent = "● Trợ lý AI sẵn sàng";
      } else {
        els.docChatEnginePill.textContent = "● Trợ lý nhanh sẵn sàng";
      }
      if (els.docChatCloudWrap) {
        els.docChatCloudWrap.hidden = !(info.openai_ready && !info.preferred_ollama_model);
      }
    } catch (_) {
      els.docChatEnginePill.className = "doc-chat-engine-pill";
      els.docChatEnginePill.textContent = "● Trích xuất nhanh cục bộ";
      if (els.docChatCloudWrap) els.docChatCloudWrap.hidden = true;
    }
  }

  function appendFormattedInline(parent, text) {
    const tokenRe = /(\*\*[^*]+\*\*|\[Trang\s+\d+\]|_[^_]+_|\*[^*\n]+\*)/g;
    let lastIdx = 0;
    let match;
    while ((match = tokenRe.exec(text)) !== null) {
      if (match.index > lastIdx) {
        parent.appendChild(document.createTextNode(text.slice(lastIdx, match.index)));
      }
      const tok = match[0];
      if (tok.startsWith("**") && tok.endsWith("**")) {
        const strong = document.createElement("strong");
        strong.textContent = tok.slice(2, -2);
        parent.appendChild(strong);
      } else if (tok.startsWith("[Trang")) {
        const badge = document.createElement("span");
        badge.className = "chat-cite-badge";
        badge.textContent = tok;
        parent.appendChild(badge);
      } else if ((tok.startsWith("_") && tok.endsWith("_")) || (tok.startsWith("*") && tok.endsWith("*"))) {
        const em = document.createElement("em");
        em.textContent = tok.slice(1, -1);
        parent.appendChild(em);
      } else {
        parent.appendChild(document.createTextNode(tok));
      }
      lastIdx = match.index + tok.length;
    }
    if (lastIdx < text.length) {
      parent.appendChild(document.createTextNode(text.slice(lastIdx)));
    }
  }

  function renderSafeChatText(container, text) {
    container.textContent = "";
    const lines = String(text || "").split(/\r?\n/);
    for (const rawLine of lines) {
      const line = rawLine.trim();
      if (!line) continue;
      if (/^[-•*]\s+/.test(line)) {
        const div = document.createElement("div");
        div.className = "chat-bullet";
        appendFormattedInline(div, line.replace(/^[-•*]\s+/, ""));
        container.appendChild(div);
      } else {
        const div = document.createElement("div");
        div.className = "chat-line";
        appendFormattedInline(div, line);
        container.appendChild(div);
      }
    }
  }

  function renderDocChatEmptyState() {
    if (!els.docChatMessages) return;
    els.docChatMessages.textContent = "";
    const hint = document.createElement("div");
    hint.className = "chat-empty-hint";
    hint.textContent =
      "Chọn một gợi ý nhanh bên trên hoặc nhập câu hỏi bất kỳ — câu trả lời trích dẫn đúng số trang trong tài liệu của bạn.";
    els.docChatMessages.appendChild(hint);
  }

  async function triggerChainFromOutput(jobId, outputId, action) {
    const body = { output_id: outputId };
    if (action === "compress") {
      body.target_format = "pdf";
      body.pdf_operation = "compress_pdf";
      body.compress_level = "balanced";
    } else if (action === "docx") {
      body.target_format = "docx";
      body.pdf_operation = "auto";
      body.word_mode = "layout";
    } else if (action === "protect") {
      const pw = await openChainProtectModal();
      if (!pw || !pw.trim()) return;
      body.target_format = "pdf";
      body.pdf_operation = "protect_pdf";
      body.pdf_password = pw;
    } else if (action === "watermark") {
      const wmCfg = await openChainWatermarkModal();
      if (!wmCfg) return;
      body.target_format = "pdf";
      body.pdf_operation = "watermark_pdf";
      body.watermark_text = wmCfg.watermarkText;
      body.add_page_numbers = wmCfg.addPageNumbers;
    } else if (action === "xlsx") {
      body.target_format = "xlsx";
      body.pdf_operation = "pdf_to_xlsx";
    } else if (action === "img") {
      body.target_format = "img";
      body.pdf_operation = "pdf_to_img";
      body.image_format = "png";
    } else {
      return;
    }

    cleanupActiveTransport();
    stopActiveDocChat();
    state.parentJobId = jobId;
    navigateView("converting", true);
    startElapsedClock();
    els.progressFill.classList.add("active-shimmer");
    updateProgressUI(20, "Đang chuyển tiếp tệp sang bước xử lý tiếp theo…", "Không cần tải tệp lên lại.", "Đang khởi tạo…");

    try {
      const res = await fetch(`/api/jobs/${jobId}/chain`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      if (res.status === 401) {
        cleanupActiveTransport();
        handleSessionExpired("Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.");
        return;
      }
      const data = await res.json();
      if (!res.ok || !data.job_id) {
        cleanupActiveTransport();
        state.parentJobId = "";
        showToast((data && data.error) || "Không thể chuyển tiếp tác vụ.", true);
        navigateView("download", false, jobId);
        return;
      }
      state.currentJob = data;
      watchJobProgress(data.job_id);
    } catch (_) {
      cleanupActiveTransport();
      state.parentJobId = "";
      showToast("Lỗi kết nối khi chuyển tiếp tệp.", true);
      navigateView("download", false, jobId);
    }
  }

  function scrollChatIfNearBottom(el) {
    if (!el) return;
    const gap = el.scrollHeight - el.scrollTop - el.clientHeight;
    if (gap <= 72) {
      el.scrollTop = el.scrollHeight;
    }
  }

  function appendChatBubble(role, text, _metaLabel) {
    const empty = els.docChatMessages.querySelector(".chat-empty-hint");
    if (empty) empty.remove();

    const bubble = document.createElement("div");
    bubble.className = `chat-bubble ${role}`;

    const body = document.createElement("div");
    if (role === "user") {
      body.textContent = text;
    } else {
      renderSafeChatText(body, text);
    }
    bubble.appendChild(body);
    let citeFooter = null;
    if (role === "assistant") {
      citeFooter = document.createElement("div");
      citeFooter.className = "chat-cite-footer";
      citeFooter.hidden = true;
      bubble.appendChild(citeFooter);
    }
    els.docChatMessages.appendChild(bubble);
    els.docChatMessages.scrollTop = els.docChatMessages.scrollHeight;
    return { bubble, metaEl: null, citeFooter, copyBtn: null, body };
  }

  function setupDocChatForJob(job, outputs, eligible) {
    if (!els.drawerDocChat) return;
    stopActiveDocChat();
    els.drawerDocChat.hidden = !eligible;
    if (!eligible) return;

    const prevOut = els.selectChatOutput ? els.selectChatOutput.value : "";
    if (els.selectChatOutput) {
      els.selectChatOutput.textContent = "";
      outputs.forEach((o) => {
        const opt = document.createElement("option");
        opt.value = o.output_id;
        opt.textContent = o.final_name;
        els.selectChatOutput.appendChild(opt);
      });
      if (prevOut && outputs.some((o) => o.output_id === prevOut)) {
        els.selectChatOutput.value = prevOut;
      }
    }
    if (els.docChatFileRow) {
      els.docChatFileRow.hidden = outputs.length <= 1;
    }
    const activeOutId = (els.selectChatOutput && els.selectChatOutput.value) || outputs[0].output_id;
    const newKey = `${job.job_id}:${activeOutId}`;
    if (state.chatJobKey !== newKey) {
      state.chatJobKey = newKey;
      state.chatHistory = [];
      renderDocChatEmptyState();
    }
  }

  function openQuickDocChat(outputId) {
    if (!els.drawerDocChat || els.drawerDocChat.hidden) return;
    if (outputId && els.selectChatOutput) {
      els.selectChatOutput.value = outputId;
      const job = state.currentJob;
      if (job) {
        const key = `${job.job_id}:${outputId}`;
        if (state.chatJobKey !== key) {
          state.chatJobKey = key;
          state.chatHistory = [];
          renderDocChatEmptyState();
        }
      }
    }
    els.drawerDocChat.open = true;
    refreshDocChatStatus();
    els.drawerDocChat.scrollIntoView({ behavior: "smooth", block: "nearest" });
    if (els.inputDocChat) els.inputDocChat.focus();
  }

  async function sendDocChatMessage(rawQuestion) {
    const job = state.currentJob;
    if (!job || !job.outputs || !job.outputs.length || state.chatStreaming) return;
    const question = String(rawQuestion || "").trim();
    if (!question) return;

    const outputId = (els.selectChatOutput && els.selectChatOutput.value) || job.outputs[0].output_id;
    if (!state.chatStatus) {
      await refreshDocChatStatus();
    }

    const controller = new AbortController();
    state.chatAbort = controller;
    state.chatStreaming = true;
    els.btnChatSend.hidden = true;
    els.btnChatStop.hidden = false;
    els.inputDocChat.value = "";
    els.inputDocChat.disabled = true;

    appendChatBubble("user", question);
    const assistantUi = appendChatBubble("assistant", "Đang đọc nội dung tài liệu…", "Đang xử lý…");
    let fullReply = "";

    try {
      const res = await fetch(`/api/jobs/${job.job_id}/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
        signal: controller.signal,
        body: JSON.stringify({
          output_id: outputId,
          message: question,
          history: state.chatHistory.slice(-6),
          provider: "auto",
          cloud_consent: Boolean(els.chkChatCloudConsent && els.chkChatCloudConsent.checked),
        }),
      });

      if (res.status === 401) {
        handleSessionExpired("Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.");
        return;
      }
      if (!res.ok) {
        let errMsg = "Không thể trả lời câu hỏi lúc này.";
        try {
          const errJson = await res.json();
          if (errJson && errJson.error) errMsg = errJson.error;
        } catch (_) {}
        assistantUi.bubble.className = "chat-bubble error";
        if (assistantUi.citeFooter) assistantUi.citeFooter.remove();
        assistantUi.body.textContent = errMsg;
        if (els.inputDocChat && !els.inputDocChat.value) els.inputDocChat.value = question;
        return;
      }

      const reader = res.body.getReader();
      const decoder = new TextDecoder("utf-8");
      let buffer = "";
      let currentEvent = "message";

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const frames = buffer.split("\n\n");
        buffer = frames.pop() || "";

        for (const frame of frames) {
          let evName = currentEvent;
          const dataLines = [];
          for (const line of frame.split(/\r?\n/)) {
            if (line.startsWith("event:")) {
              evName = line.slice(6).trim();
            } else if (line.startsWith("data:")) {
              dataLines.push(line.slice(5).trim());
            }
          }
          if (!dataLines.length) continue;
          let parsed = null;
          try {
            parsed = JSON.parse(dataLines.join("\n"));
          } catch (_) {
            continue;
          }
          if (evName === "meta" && parsed) {
            if (
              assistantUi.citeFooter &&
              Array.isArray(parsed.cited_pages) &&
              parsed.cited_pages.length > 0
            ) {
              assistantUi.citeFooter.textContent = `Tham khảo: Trang ${parsed.cited_pages.join(", ")}`;
              assistantUi.citeFooter.hidden = false;
            }
          } else if (evName === "delta" && parsed && parsed.text) {
            fullReply += parsed.text;
            renderSafeChatText(assistantUi.body, fullReply);
            scrollChatIfNearBottom(els.docChatMessages);
          } else if (evName === "error" && parsed && parsed.error) {
            assistantUi.bubble.className = "chat-bubble error";
            if (assistantUi.citeFooter) assistantUi.citeFooter.remove();
            assistantUi.body.textContent = parsed.error;
          }
        }
      }

      if (fullReply.trim()) {
        const cleanCopy = fullReply.trim();
        state.chatHistory.push({ role: "user", content: question });
        state.chatHistory.push({ role: "assistant", content: cleanCopy });
        if (state.chatHistory.length > 12) {
          state.chatHistory = state.chatHistory.slice(-12);
        }
      } else if (assistantUi.body.textContent === "Đang đọc nội dung tài liệu…") {
        assistantUi.body.textContent = "Đã dừng tạo câu trả lời.";
      }
    } catch (err) {
      if (err && err.name === "AbortError") {
        if (!fullReply.trim()) {
          assistantUi.body.textContent = "Đã dừng trả lời theo yêu cầu.";
        }
      } else {
        assistantUi.bubble.className = "chat-bubble error";
        if (assistantUi.citeFooter) assistantUi.citeFooter.remove();
        assistantUi.body.textContent = "Kết nối trợ lý bị gián đoạn. Vui lòng thử lại.";
        if (!fullReply.trim() && els.inputDocChat && !els.inputDocChat.value) {
          els.inputDocChat.value = question;
        }
      }
    } finally {
      stopActiveDocChat();
      if (els.inputDocChat) els.inputDocChat.focus();
    }
  }

  async function resetToUpload(deleteServerJob = true, restoreLastFiles = false) {
    cleanupActiveTransport();
    stopActiveDocChat();
    const oldJob = state.currentJob;
    const parentId = state.parentJobId;
    state.currentJob = null;
    state.parentJobId = "";
    state.chatJobKey = "";
    state.chatHistory = [];

    if (deleteServerJob && oldJob && oldJob.job_id) {
      try {
        await fetch(`/api/jobs/${oldJob.job_id}`, { method: "DELETE" });
      } catch (_) {}
    }

    // If cancelling a chained/merged follow-up job, return cleanly to the parent result screen
    if (restoreLastFiles && parentId) {
      const ok = await fetchJobSnapshot(parentId, (snap) => {
        renderDownloadScreen(snap);
        navigateView("download", true, parentId);
      });
      if (ok) {
        showToast("Đã hủy bước nối tiếp — quay lại tệp kết quả trước đó.");
        return;
      }
    }

    state.files = restoreLastFiles ? [...state.lastSubmittedFiles] : [];
    if (!restoreLastFiles) {
      clearSensitiveUploadInputs();
    }
    inspectAndRenderStaging();
    navigateView("upload", true);
  }

  // Event Wiring
  if (els.drawerDocChat) {
    els.drawerDocChat.addEventListener("toggle", () => {
      if (els.drawerDocChat.open) {
        refreshDocChatStatus();
      }
    });
  }
  if (els.selectChatOutput) {
    els.selectChatOutput.addEventListener("change", () => {
      stopActiveDocChat();
      const job = state.currentJob;
      state.chatJobKey = job ? `${job.job_id}:${els.selectChatOutput.value}` : "";
      state.chatHistory = [];
      renderDocChatEmptyState();
    });
  }
  if (els.btnChatClear) {
    els.btnChatClear.addEventListener("click", () => {
      stopActiveDocChat();
      state.chatHistory = [];
      renderDocChatEmptyState();
    });
  }
  if (els.btnChatStop) {
    els.btnChatStop.addEventListener("click", () => stopActiveDocChat());
  }
  if (els.docChatChips) {
    els.docChatChips.querySelectorAll(".doc-chat-chip").forEach((chip) => {
      chip.addEventListener("click", () => {
        const prompt = chip.getAttribute("data-prompt");
        if (prompt) sendDocChatMessage(prompt);
      });
    });
  }
  if (els.formDocChat) {
    els.formDocChat.addEventListener("submit", (ev) => {
      ev.preventDefault();
      if (els.inputDocChat) sendDocChatMessage(els.inputDocChat.value);
    });
  }
  document.querySelectorAll(".tool-tab[data-mode]").forEach((btn) => {
    btn.addEventListener("click", () => setMode(btn.dataset.mode));
  });

  if (els.btnMoreTools && els.moreToolsMenu) {
    els.btnMoreTools.addEventListener("click", (ev) => {
      ev.stopPropagation();
      const willOpen = els.moreToolsMenu.hidden;
      els.moreToolsMenu.hidden = !willOpen;
      els.btnMoreTools.setAttribute("aria-expanded", willOpen ? "true" : "false");
    });
    document.addEventListener("click", (ev) => {
      if (!els.moreToolsMenu.hidden && !els.moreToolsMenu.contains(ev.target) && ev.target !== els.btnMoreTools) {
        closeMoreToolsMenu();
      }
    });
    document.addEventListener("keydown", (ev) => {
      if (ev.key === "Escape") {
        closeMoreToolsMenu(true);
        if (els.fchatPanel && !els.fchatPanel.hidden) {
          els.fchatPanel.hidden = true;
          if (els.floatingChatRoot) els.floatingChatRoot.classList.remove("is-open");
          if (els.fabAiChat) {
            els.fabAiChat.setAttribute("aria-expanded", "false");
            els.fabAiChat.focus();
          }
        }
        resetDragOverlayState();
      }
    });
  }

  document.querySelectorAll("[data-pdf-route]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.pdfRouteChoice = btn.dataset.pdfRoute;
      inspectAndRenderStaging();
    });
  });

  document.querySelectorAll("[data-word-mode]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.wordMode = btn.dataset.wordMode;
      inspectAndRenderStaging();
    });
  });

  document.querySelectorAll("[data-compress-level]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.compressLevel = btn.dataset.compressLevel;
      inspectAndRenderStaging();
    });
  });

  document.querySelectorAll("[data-img-format]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.imageFormat = btn.dataset.imgFormat;
      inspectAndRenderStaging();
    });
  });

  document.querySelectorAll("[data-img-merge]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.imgMergeChoice = btn.dataset.imgMerge === "true";
      inspectAndRenderStaging();
    });
  });

  if (els.inputMergedName) {
    els.inputMergedName.addEventListener("input", () => inspectAndRenderStaging());
  }
  if (els.chkSplitEach) {
    els.chkSplitEach.addEventListener("change", () => inspectAndRenderStaging());
  }

  function clearSensitiveUploadInputs() {
    if (els.inputPdfPassword) els.inputPdfPassword.value = "";
    if (els.inputWatermarkText) els.inputWatermarkText.value = "";
    if (els.inputPageRanges) els.inputPageRanges.value = "";
    if (els.inputSignCustomPage) els.inputSignCustomPage.value = "";
    try { resetVisualPageOrganizer(); } catch (_) {}
  }

  // Persist autostart preference
  try {
    els.chkAutostart.checked = localStorage.getItem("autosuite_autostart") === "1";
    els.chkAutostart.addEventListener("change", () => {
      localStorage.setItem("autosuite_autostart", els.chkAutostart.checked ? "1" : "0");
    });
  } catch (_) {}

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

  els.fileInput.addEventListener("change", () => {
    if (els.fileInput.files && els.fileInput.files.length) {
      addFiles(els.fileInput.files);
    }
  });

  els.btnAddMore.addEventListener("click", () => {
    els.fileInput.value = "";
    els.fileInput.click();
  });

  els.btnRemoveInvalid.addEventListener("click", () => {
    const route = computeEffectiveRoute();
    state.files = [...route.eligibleFiles];
    inspectAndRenderStaging();
    showToast("Đã loại bỏ các tệp lỗi / không tương thích.");
  });

  els.btnClearFiles.addEventListener("click", () => {
    state.files = [];
    clearSensitiveUploadInputs();
    inspectAndRenderStaging();
  });

  els.btnStartConvert.addEventListener("click", startConversion);

  els.btnCancelJob.addEventListener("click", () => resetToUpload(true, true));
  els.btnRetryKeepFiles.addEventListener("click", () => resetToUpload(true, true));
  els.btnRetryEmpty.addEventListener("click", () => resetToUpload(true, false));
  els.btnConvertAnother.addEventListener("click", () => resetToUpload(true, false));
  els.brandHome.addEventListener("click", (ev) => {
    ev.preventDefault();
    cleanupActiveTransport();
    navigateView("home", true);
  });

  let pendingAfterLogin = null;

  function clearAuthContextNotice() {
    if (els.authContextNotice) {
      els.authContextNotice.textContent = "";
      els.authContextNotice.hidden = true;
    }
  }

  function isAuthRequired() {
    return !state.capabilities || state.capabilities.require_auth !== false;
  }

  function requireLoginForAction(intent, message, useReplace = false) {
    if (state.user || !isAuthRequired()) return true;
    pendingAfterLogin = intent || { type: "upload", mode: "auto" };
    if (els.authContextNotice) {
      els.authContextNotice.textContent = `🔒 ${message || "Vui lòng đăng nhập để tiếp tục sử dụng AutoSuite."}`;
      els.authContextNotice.hidden = false;
    } else {
      showToast(message || "Vui lòng đăng nhập để tiếp tục.");
    }
    if (useReplace) {
      history.replaceState({ view: "login" }, "", "#login");
      navigateView("login", false);
    } else {
      navigateView("login", true);
    }
    setTimeout(() => {
      if (els.loginIdentifier) els.loginIdentifier.focus();
    }, 60);
    return false;
  }

  function completePendingAfterLogin() {
    clearAuthContextNotice();
    const pending = pendingAfterLogin;
    pendingAfterLogin = null;
    if (pending && pending.type === "ai") {
      navigateView("home", true);
      setTimeout(() => openFloatingChatPanel(), 80);
      return;
    }
    if (pending && pending.type === "upload") {
      cleanupActiveTransport();
      setMode(pending.mode || "auto");
      inspectAndRenderStaging();
      navigateView("upload", true);
      window.scrollTo({ top: 0, behavior: "smooth" });
      return;
    }
    navigateView(state.files.length > 0 ? "upload" : "home", true);
  }

  function openFloatingChatPanel() {
    if (!requireLoginForAction({ type: "ai" }, "Vui lòng đăng nhập để trò chuyện với Trợ lý AI AutoSuite.")) {
      return;
    }
    if (!els.fchatPanel) return;
    if (els.floatingChatRoot) {
      els.floatingChatRoot.hidden = false;
      els.floatingChatRoot.classList.add("is-open");
    }
    els.fchatPanel.hidden = false;
    if (els.fabAiChat) els.fabAiChat.setAttribute("aria-expanded", "true");
    if (els.inputFchat) els.inputFchat.focus();
  }

  function launchToolFromHome(modeName, noticeText = "") {
    const targetMode = modeName || "auto";
    if (
      !requireLoginForAction(
        { type: "upload", mode: targetMode },
        noticeText || "Vui lòng đăng nhập để bắt đầu chuyển đổi tài liệu."
      )
    ) {
      return;
    }
    cleanupActiveTransport();
    setMode(targetMode);
    inspectAndRenderStaging();
    navigateView("upload", true);
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  if (els.navLinkHome) {
    els.navLinkHome.addEventListener("click", (ev) => {
      ev.preventDefault();
      cleanupActiveTransport();
      navigateView("home", true);
    });
  }
  if (els.navLinkTools) {
    els.navLinkTools.addEventListener("click", (ev) => {
      ev.preventDefault();
      launchToolFromHome(state.mode || "auto", "Vui lòng đăng nhập để mở công cụ chuyển đổi.");
    });
  }
  if (els.navLinkAi) {
    els.navLinkAi.addEventListener("click", () => openFloatingChatPanel());
  }
  if (els.btnHomeStart) {
    els.btnHomeStart.addEventListener("click", () =>
      launchToolFromHome("auto", "Vui lòng đăng nhập để bắt đầu chuyển đổi tài liệu.")
    );
  }
  if (els.btnHomeBandStart) {
    els.btnHomeBandStart.addEventListener("click", () =>
      launchToolFromHome("auto", "Vui lòng đăng nhập để bắt đầu chuyển đổi tài liệu.")
    );
  }
  if (els.btnHomeOpenAi) {
    els.btnHomeOpenAi.addEventListener("click", () => openFloatingChatPanel());
  }
  if (els.btnHomeAiCta) {
    els.btnHomeAiCta.addEventListener("click", () => openFloatingChatPanel());
  }
  if (els.btnHomePickFile) {
    els.btnHomePickFile.addEventListener("click", () => {
      if (!requireLoginForAction({ type: "upload", mode: "auto" }, "Vui lòng đăng nhập trước khi tải tệp lên xử lý.")) {
        return;
      }
      setMode("auto");
      els.fileInput.value = "";
      els.fileInput.click();
    });
  }

  // Homepage Tool Hub Filtering & Click-to-Launch
  let activeHomeCategory = "all";
  function normalizeViSearch(text) {
    return (text || "")
      .toLowerCase()
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .replace(/đ/g, "d")
      .trim();
  }
  function filterHomeTools() {
    if (!els.homeToolsGrid) return;
    const q = normalizeViSearch(els.homeToolSearch ? els.homeToolSearch.value : "");
    let visibleCount = 0;
    els.homeToolsGrid.querySelectorAll(".home-tool-card").forEach((card) => {
      const cat = card.dataset.cat || "";
      const catMatch = activeHomeCategory === "all" || cat === activeHomeCategory;
      const hay = normalizeViSearch(
        `${card.textContent || ""} ${card.dataset.keywords || ""}`
      );
      const qMatch = !q || hay.includes(q);
      const show = catMatch && qMatch;
      card.hidden = !show;
      if (show) visibleCount++;
    });
    if (els.homeToolsEmpty) {
      els.homeToolsEmpty.hidden = visibleCount > 0;
    }
  }
  if (els.homeCatBar) {
    els.homeCatBar.querySelectorAll(".home-cat-pill").forEach((pill) => {
      pill.addEventListener("click", () => {
        activeHomeCategory = pill.dataset.homeCat || "all";
        els.homeCatBar.querySelectorAll(".home-cat-pill").forEach((b) => {
          const isAct = b === pill;
          b.classList.toggle("active", isAct);
          b.setAttribute("aria-selected", isAct ? "true" : "false");
        });
        filterHomeTools();
      });
    });
  }
  if (els.homeToolSearch) {
    els.homeToolSearch.addEventListener("input", filterHomeTools);
  }
  if (els.homeToolsGrid) {
    els.homeToolsGrid.querySelectorAll(".home-tool-card").forEach((card) => {
      card.addEventListener("click", () => {
        if (card.dataset.homeAction === "open-ai") {
          openFloatingChatPanel();
          return;
        }
        const m = card.dataset.homeMode || "auto";
        launchToolFromHome(m);
      });
    });
  }

  // Global Drag & Drop + Clipboard Ctrl+V Screenshot Paste
  let dragDepth = 0;

  function resetDragOverlayState() {
    dragDepth = 0;
    if (els.dragOverlay) els.dragOverlay.hidden = true;
    if (els.dropzone) els.dropzone.classList.remove("dragover");
  }

  function canAcceptGlobalFileInput(targetEl) {
    if (
      (els.viewConverting && !els.viewConverting.hidden) ||
      (els.viewAuth && !els.viewAuth.hidden) ||
      (els.viewAccount && !els.viewAccount.hidden) ||
      (els.viewAdmin && !els.viewAdmin.hidden)
    ) {
      return false;
    }
    if (targetEl && typeof targetEl.closest === "function") {
      if (targetEl.closest("#floating-chat-panel") || targetEl.closest("#opt-sign-controls")) {
        return false;
      }
    }
    return true;
  }

  window.addEventListener("blur", resetDragOverlayState);
  if (els.dragOverlay) {
    els.dragOverlay.addEventListener("click", resetDragOverlayState);
  }
  window.addEventListener("beforeunload", (ev) => {
    if (state.activeXhr || state.activeSse || state.pollTimer) {
      ev.preventDefault();
      ev.returnValue = "";
    }
  });

  window.addEventListener("dragenter", (ev) => {
    if (state.dragSrcIndex !== -1 || !canAcceptGlobalFileInput(ev.target)) return;
    if (ev.dataTransfer && Array.from(ev.dataTransfer.types || []).includes("Files")) {
      ev.preventDefault();
      dragDepth++;
      els.dragOverlay.hidden = false;
      els.dropzone.classList.add("dragover");
    }
  });

  window.addEventListener("dragover", (ev) => {
    if (state.dragSrcIndex !== -1 || !canAcceptGlobalFileInput(ev.target)) return;
    if (ev.dataTransfer && Array.from(ev.dataTransfer.types || []).includes("Files")) {
      ev.preventDefault();
    }
  });

  window.addEventListener("dragleave", () => {
    if (state.dragSrcIndex !== -1) return;
    dragDepth = Math.max(0, dragDepth - 1);
    if (dragDepth === 0) {
      els.dragOverlay.hidden = true;
      els.dropzone.classList.remove("dragover");
    }
  });

  window.addEventListener("drop", (ev) => {
    if (state.dragSrcIndex !== -1) return;
    resetDragOverlayState();
    if (!canAcceptGlobalFileInput(ev.target)) return;
    if (ev.dataTransfer && ev.dataTransfer.files && ev.dataTransfer.files.length) {
      ev.preventDefault();
      if (!requireLoginForAction({ type: "upload", mode: "auto" }, "Vui lòng đăng nhập để tải tệp lên chuyển đổi.")) {
        return;
      }
      addFiles(ev.dataTransfer.files);
    }
  });

  window.addEventListener("paste", (ev) => {
    const active = document.activeElement;
    const tag = (active && active.tagName) || "";
    if (tag === "INPUT" || tag === "TEXTAREA" || !canAcceptGlobalFileInput(active)) return;
    const files = ev.clipboardData && ev.clipboardData.files;
    if (files && files.length > 0) {
      ev.preventDefault();
      if (!requireLoginForAction({ type: "upload", mode: "auto" }, "Vui lòng đăng nhập để dán ảnh chuyển đổi.")) {
        return;
      }
      addFiles(files);
      showToast(`Đã dán ${files.length} tệp từ bộ nhớ tạm.`);
    }
  });

  // Lazy Preview Drawer (+ Hidden Advanced AI Drawer)
  els.drawerPreview.addEventListener("toggle", () => {
    if (els.drawerPreview.open) loadPreviewForSelected();
  });

  els.selectPreviewOutput.addEventListener("change", () => {
    state.previewLoadedFor = "";
    if (els.drawerPreview.open) loadPreviewForSelected();
  });

  if (els.chkAdminAdvancedTools) {
    try {
      els.chkAdminAdvancedTools.checked =
        localStorage.getItem("autosuite_show_advanced_tools") === "1";
      els.chkAdminAdvancedTools.addEventListener("change", () => {
        localStorage.setItem(
          "autosuite_show_advanced_tools",
          els.chkAdminAdvancedTools.checked ? "1" : "0"
        );
        showToast(
          els.chkAdminAdvancedTools.checked
            ? "Đã bật hiển thị công cụ nâng cao (AI & Báo cáo) cho tài khoản Admin."
            : "Đã ẩn công cụ nâng cao khỏi màn hình tải xuống."
        );
      });
    } catch (_) {}
  }

  if (els.drawerAi) {
    els.drawerAi.addEventListener("toggle", () => {
      if (els.drawerAi.open && !state.aiModelsLoaded) {
        refreshAiModels();
      }
    });
    els.aiProvider.addEventListener("change", () => {
      const isCloud = els.aiProvider.value === "openai";
      els.aiOllamaWrap.hidden = isCloud;
      els.aiOpenaiWrap.hidden = !isCloud;
      els.aiConsentWrap.hidden = !isCloud;
      syncAiRunButtonState();
    });
    if (els.aiConsent) els.aiConsent.addEventListener("change", syncAiRunButtonState);
    if (els.aiPrompt) els.aiPrompt.addEventListener("input", syncAiRunButtonState);
    if (els.aiOllamaModel) els.aiOllamaModel.addEventListener("change", syncAiRunButtonState);
    els.btnRefreshOllama.addEventListener("click", refreshAiModels);
    els.btnRunAi.addEventListener("click", async () => {
      const job = state.currentJob;
      if (!job) return;
      const provider = els.aiProvider.value;
      const model =
        provider === "ollama" ? els.aiOllamaModel.value : els.aiOpenaiModel.value.trim();
      const filterRequest = els.aiPrompt.value.trim();
      if (!model) {
        showToast("Hãy chọn hoặc nhập tên model AI trước khi chạy.", true);
        return;
      }
      els.btnRunAi.disabled = true;
      els.btnRunAi.textContent = "Đang phân loại bằng AI…";
      try {
        const res = await fetch(`/api/jobs/${job.job_id}/ai-classify`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            provider,
            model,
            filter_request: filterRequest,
            cloud_consent: els.aiConsent.checked,
          }),
        });
        const data = await res.json();
        if (!res.ok) {
          showToast(data.error || "Phân loại AI thất bại.", true);
        } else {
          renderDownloadScreen(data, { preserveDrawers: true });
          els.drawerAi.open = true;
        }
      } catch (_) {
        showToast("Lỗi kết nối khi gọi AI.", true);
      } finally {
        els.btnRunAi.textContent = "✨ Chạy AI gợi ý tên tệp";
        syncAiRunButtonState();
      }
    });
    if (els.chkAiReviewed && els.btnApplyAiNames) {
      els.chkAiReviewed.addEventListener("change", () => {
        els.btnApplyAiNames.disabled = !els.chkAiReviewed.checked;
      });
    }
    els.btnApplyAiNames.addEventListener("click", async () => {
      const job = state.currentJob;
      if (!job) return;
      if (els.chkAiReviewed && !els.chkAiReviewed.checked) {
        showToast("Vui lòng đánh dấu xác nhận đã xem gợi ý AI trước khi áp dụng.", true);
        return;
      }
      const names = {};
      const selected = [];
      for (const o of job.outputs || []) {
        if (o.ai_suggestion) {
          names[o.output_id] = `${o.ai_suggestion.suggested_basename}.pdf`;
          if (o.ai_suggestion.decision !== "skip") selected.push(o.output_id);
        } else {
          names[o.output_id] = o.final_name;
          selected.push(o.output_id);
        }
      }
      els.btnApplyAiNames.disabled = true;
      try {
        const res = await fetch(`/api/jobs/${job.job_id}/outputs`, {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ names, selected_ids: selected }),
        });
        if (res.status === 401) {
          handleSessionExpired("Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.");
          return;
        }
        if (res.ok) {
          const updated = await res.json();
          renderDownloadScreen(updated, { preserveDrawers: true });
          showToast("Đã áp dụng tên gợi ý từ AI.");
        } else {
          const errData = await res.json().catch(() => ({}));
          showToast((errData && errData.error) || "Không áp dụng được gợi ý AI.", true);
        }
      } catch (_) {
        showToast("Lỗi kết nối khi áp dụng gợi ý AI.", true);
      } finally {
        els.btnApplyAiNames.disabled = !(els.chkAiReviewed && els.chkAiReviewed.checked);
      }
    });
  }
  if (els.btnDiscardTemp) {
    els.btnDiscardTemp.addEventListener("click", async () => {
      const ok = await openConfirmModal({
        title: "Hủy lô & xóa bản tạm?",
        message: "Toàn bộ tệp tạm của lô hiện tại sẽ bị xóa ngay khỏi máy chủ và không thể khôi phục.",
        confirmLabel: "Xóa ngay",
        danger: true,
      });
      if (!ok) return;
      await resetToUpload(true, false);
      showToast("✓ Đã hủy lô và xóa sạch toàn bộ tệp tạm.");
    });
  }

  // -------------------------------------------------------------------------
  // Authentication, Account History & Admin RBAC Logic
  // -------------------------------------------------------------------------

  function setFieldError(inputEl, errEl, message) {
    if (errEl) errEl.textContent = message || "";
    if (inputEl) inputEl.classList.toggle("input-invalid", Boolean(message));
  }

  function clearAuthErrors() {
    els.authErrorBox.hidden = true;
    els.authErrorBox.textContent = "";
    if (els.authSuccessBox) {
      els.authSuccessBox.hidden = true;
      els.authSuccessBox.textContent = "";
    }
    [
      [els.loginIdentifier, els.errLoginIdentifier],
      [els.loginPassword, els.errLoginPassword],
      [els.signupUsername, els.errSignupUsername],
      [els.signupEmail, els.errSignupEmail],
      [els.signupOtpCode, els.errSignupOtp],
      [els.signupPassword, els.errSignupPassword],
      [els.signupConfirm, els.errSignupConfirm],
      [els.forgotEmail, els.errForgotEmail],
      [els.forgotOtpCode, els.errForgotOtp],
      [els.forgotNewPw, els.errForgotNewPw],
      [els.forgotConfirmPw, els.errForgotConfirmPw],
    ].forEach(([inp, err]) => setFieldError(inp, err, ""));
  }

  [
    [els.loginIdentifier, els.errLoginIdentifier],
    [els.loginPassword, els.errLoginPassword],
    [els.signupUsername, els.errSignupUsername],
    [els.signupEmail, els.errSignupEmail],
    [els.signupOtpCode, els.errSignupOtp],
    [els.signupPassword, els.errSignupPassword],
    [els.signupConfirm, els.errSignupConfirm],
    [els.forgotEmail, els.errForgotEmail],
    [els.forgotOtpCode, els.errForgotOtp],
    [els.forgotNewPw, els.errForgotNewPw],
    [els.forgotConfirmPw, els.errForgotConfirmPw],
  ].forEach(([inp, err]) => {
    if (inp) {
      inp.addEventListener("input", () => setFieldError(inp, err, ""));
    }
  });

  function switchAuthTab(tabName) {
    clearAuthErrors();
    const isSignup = tabName === "signup";
    const isForgot = tabName === "forgot";
    const isLogin = !isSignup && !isForgot;
    if (!isLogin && els.authContextNotice) {
      els.authContextNotice.hidden = true;
    }
    els.tabAuthLogin.classList.toggle("active", isLogin);
    els.tabAuthSignup.classList.toggle("active", isSignup);
    els.tabAuthLogin.setAttribute("aria-selected", isLogin ? "true" : "false");
    els.tabAuthSignup.setAttribute("aria-selected", isSignup ? "true" : "false");
    els.formLogin.hidden = isSignup || isForgot;
    els.formSignup.hidden = !isSignup;
    if (els.formForgot) els.formForgot.hidden = !isForgot;
    updateAuthOtpVisibility();
  }

  function startOtpCooldown(btn, seconds = 60) {
    if (!btn) return;
    if (btn._otpTimer) clearInterval(btn._otpTimer);
    let left = Math.max(5, Math.round(seconds));
    btn.disabled = true;
    btn.textContent = `Gửi lại (${left}s)`;
    btn._otpTimer = setInterval(() => {
      left--;
      if (left <= 0) {
        clearInterval(btn._otpTimer);
        btn._otpTimer = null;
        btn.disabled = false;
        btn.textContent = "Gửi mã OTP";
      } else {
        btn.textContent = `Gửi lại (${left}s)`;
      }
    }, 1000);
  }

  async function requestEmailOtp(emailInput, errEmailEl, btn, purpose) {
    clearAuthErrors();
    const emailVal = (emailInput && emailInput.value ? emailInput.value : "").trim().toLowerCase();
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]{2,}$/.test(emailVal)) {
      setFieldError(emailInput, errEmailEl, "Vui lòng nhập địa chỉ Gmail hợp lệ trước khi gửi mã.");
      return;
    }
    btn.disabled = true;
    btn.textContent = "Đang gửi…";
    try {
      const res = await fetch("/api/auth/otp/send", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: emailVal, purpose }),
      });
      const data = await res.json();
      if (!res.ok) {
        els.authErrorBox.textContent = data.error || "Không gửi được mã OTP.";
        els.authErrorBox.hidden = false;
        if (data.field_errors && data.field_errors.email) {
          setFieldError(emailInput, errEmailEl, data.field_errors.email);
        }
        btn.disabled = false;
        btn.textContent = "Gửi mã OTP";
      } else {
        if (els.authSuccessBox) {
          els.authSuccessBox.textContent =
            data.message || `Đã gửi mã OTP 6 số tới ${emailVal}.`;
          els.authSuccessBox.hidden = false;
        }
        showToast("✓ Đã gửi mã OTP qua Gmail!");
        startOtpCooldown(btn, data.cooldown_seconds || 60);
      }
    } catch (_) {
      els.authErrorBox.textContent = "Lỗi kết nối máy chủ khi gửi mã OTP.";
      els.authErrorBox.hidden = false;
      btn.disabled = false;
      btn.textContent = "Gửi mã OTP";
    }
  }

  function formatDateVi(isoStr) {
    if (!isoStr) return "";
    try {
      const d = new Date(isoStr);
      return d.toLocaleString("vi-VN", {
        day: "2-digit",
        month: "2-digit",
        year: "numeric",
        hour: "2-digit",
        minute: "2-digit",
      });
    } catch (_) {
      return isoStr;
    }
  }

  function renderAuthHeader() {
    const u = state.user;
    els.authGuestControls.hidden = Boolean(u);
    els.authUserControls.hidden = !u;
    updateAuthGateBanner();
    if (
      els.guestHistoryNudge &&
      !els.viewDownload.hidden &&
      state.currentJob &&
      (state.currentJob.outputs || []).length > 0
    ) {
      els.guestHistoryNudge.hidden = Boolean(u);
    }
    if (!u) return;

    const initial = (u.username || u.email || "U").trim().charAt(0).toUpperCase();
    els.navUserAvatar.textContent = initial;
    els.navUserName.textContent = u.username;
    els.navUserRole.textContent = u.role;
    els.navUserRole.className = u.role === "Admin" ? "role-badge admin" : "role-badge";
    els.navBtnAdmin.hidden = u.role !== "Admin";
  }

  async function refreshCurrentUser() {
    try {
      const res = await fetch("/api/auth/me", { cache: "no-store" });
      if (res.ok) {
        const data = await res.json();
        state.user = data.authenticated ? data.user : null;
      } else {
        state.user = null;
      }
    } catch (_) {
      state.user = null;
    }
    state.authChecked = true;
    renderAuthHeader();
    return state.user;
  }

  async function loadAccountScreen() {
    if (!state.authChecked) await refreshCurrentUser();
    if (!state.user) {
      navigateView("login", true);
      showToast("Vui lòng đăng nhập để xem hồ sơ và lịch sử chuyển đổi.", true);
      return;
    }
    const u = state.user;
    els.accountAvatarLg.textContent = (u.username || "U").trim().charAt(0).toUpperCase();
    els.accountUsername.textContent = u.username;
    els.accountRoleBadge.textContent = u.role;
    els.accountRoleBadge.className = u.role === "Admin" ? "role-badge admin" : "role-badge";
    els.accountEmail.textContent = u.email;
    els.accountCreated.textContent = `Tham gia lúc: ${formatDateVi(u.created_at)}`;
    els.pwChangeMsg.hidden = true;
    navigateView("account", false);

    els.historyList.innerHTML = "";
    els.historyEmpty.hidden = true;
    els.historyLoading.hidden = false;

    try {
      const res = await fetch("/api/account/history", { cache: "no-store" });
      els.historyLoading.hidden = true;
      if (res.status === 401) {
        handleSessionExpired("Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.");
        return;
      }
      const data = await res.json();
      const items = data.items || [];
      els.historyList.innerHTML = "";
      els.historyEmpty.hidden = items.length > 0;
      if (els.btnClearHistory) els.btnClearHistory.hidden = items.length === 0;
      if (els.accountHistorySearch) els.accountHistorySearch.value = "";
      if (els.accountHistorySearchWrap) els.accountHistorySearchWrap.hidden = items.length < 2;

      const updateAccountStatsFromDom = () => {
        const rows = Array.from(els.historyList.querySelectorAll(".history-item"));
        const runs = rows.length;
        const files = rows.reduce((s, r) => s + Number(r.dataset.fileCount || 0), 0);
        const bytes = rows.reduce((s, r) => s + Number(r.dataset.totalBytes || 0), 0);
        if (els.accountStatsStrip) els.accountStatsStrip.hidden = runs === 0;
        if (els.accStatRuns) els.accStatRuns.textContent = String(runs);
        if (els.accStatFiles) els.accStatFiles.textContent = String(files);
        if (els.accStatBytes) els.accStatBytes.textContent = formatBytes(bytes);
        if (els.btnClearHistory) els.btnClearHistory.hidden = runs === 0;
        if (els.accountHistorySearchWrap) els.accountHistorySearchWrap.hidden = runs < 2;
      };

      for (const item of items) {
        const li = document.createElement("li");
        li.className = "history-item";
        li.dataset.fileCount = String(item.file_count || 0);
        li.dataset.totalBytes = String(item.total_bytes || 0);

        const left = document.createElement("div");
        left.className = "history-left";
        const fmt = String(item.target_format || "pdf").toLowerCase();
        const fmtClass = fmt === "docx" ? "docx" : fmt === "xlsx" ? "xlsx" : fmt === "img" ? "img" : "pdf";
        const fmtLabel = fmt === "docx" ? "DOCX" : fmt === "xlsx" ? "XLSX" : fmt === "img" ? "IMG" : "PDF";
        li.dataset.searchHay = normalizeViSearch(`${item.summary_names || ""} ${fmtLabel} ${fmt}`);

        const badge = document.createElement("span");
        badge.className = `history-fmt ${fmtClass}`;
        badge.textContent = fmtLabel;

        const info = document.createElement("div");
        info.style.minWidth = "0";
        const nameDiv = document.createElement("div");
        nameDiv.className = "history-names";
        nameDiv.textContent = item.summary_names;
        const subDiv = document.createElement("div");
        subDiv.className = "history-sub";
        subDiv.textContent = `${item.file_count} tệp · ${formatBytes(item.total_bytes || 0)} · ${formatDateVi(item.created_at)}`;
        info.append(nameDiv, subDiv);
        left.append(badge, info);

        const actRight = document.createElement("div");
        actRight.style.display = "flex";
        actRight.style.alignItems = "center";
        actRight.style.gap = "0.45rem";
        actRight.style.flexShrink = "0";

        if (item.can_reopen) {
          const openBtn = document.createElement("button");
          openBtn.type = "button";
          openBtn.className = "btn-mini history-reopen-btn";
          openBtn.textContent = "Mở lại →";
          openBtn.addEventListener("click", () => {
            location.hash = `#download/${item.job_id}`;
          });
          actRight.appendChild(openBtn);
        } else {
          const expTag = document.createElement("span");
          expTag.className = "history-expired-tag";
          expTag.textContent = "Đã tự xóa tạm";
          actRight.appendChild(expTag);
        }

        const delBtn = document.createElement("button");
        delBtn.type = "button";
        delBtn.className = "btn-mini danger-text";
        delBtn.textContent = "Xóa";
        delBtn.addEventListener("click", async () => {
          delBtn.disabled = true;
          try {
            const dr = await fetch(`/api/account/history/${item.id}`, { method: "DELETE" });
            if (dr.status === 401) {
              handleSessionExpired("Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.");
              return;
            }
            if (!dr.ok) {
              showToast("Không xóa được mục lịch sử này.", true);
              return;
            }
            li.remove();
            if (!els.historyList.children.length) els.historyEmpty.hidden = false;
            updateAccountStatsFromDom();
            filterAccountHistoryList();
          } catch (_) {
            showToast("Lỗi kết nối khi xóa mục lịch sử.", true);
          } finally {
            delBtn.disabled = false;
          }
        });
        actRight.appendChild(delBtn);

        li.append(left, actRight);
        els.historyList.appendChild(li);
      }
      updateAccountStatsFromDom();
    } catch (_) {
      els.historyLoading.hidden = true;
      els.historyEmpty.hidden = false;
    }
  }

  async function loadAdminScreen() {
    if (!state.authChecked) await refreshCurrentUser();
    if (!state.user) {
      navigateView("login", true);
      showToast("Vui lòng đăng nhập tài khoản Quản trị (Admin).", true);
      return;
    }
    navigateView("admin", false);
    els.adminForbiddenCard.hidden = true;
    els.adminPanelCard.hidden = false;
    els.adminUsersTbody.innerHTML =
      "<tr><td colspan='6' class='muted-meta'>Đang tải danh sách người dùng…</td></tr>";

    try {
      const res = await fetch("/api/admin/users", { cache: "no-store" });
      if (res.status === 401) {
        handleSessionExpired("Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.");
        return;
      }
      if (res.status === 403) {
        els.adminForbiddenCard.hidden = false;
        els.adminPanelCard.hidden = true;
        return;
      }
      const data = await res.json();
      els.adminForbiddenCard.hidden = true;
      els.adminPanelCard.hidden = false;
      if (els.adminDefaultPwAlert) {
        els.adminDefaultPwAlert.hidden = !Boolean(data.using_default_password);
      }

      // Load live Admin System Stats & Security Settings
      fetch("/api/admin/stats", { cache: "no-store" })
        .then((r) => (r.ok ? r.json() : null))
        .then((st) => {
          if (!st || !els.adminStatsGrid) return;
          els.adminStatsGrid.hidden = false;
          els.statUsers.textContent = String(st.total_users || 0);
          els.statUsersSub.textContent = `${st.admin_users || 0} Admin · ${st.disabled_users || 0} bị khóa`;
          els.statJobs.textContent = String(st.total_history_jobs || 0);
          els.statBytesSub.textContent = `${st.total_history_files || 0} tệp · ${formatBytes(st.total_history_bytes || 0)}`;
          els.statRam.textContent = st.ram_mb ? `${st.ram_mb} MB` : "Nhẹ RAM";
          els.statActiveSub.textContent = `${st.running_jobs || 0} đang chạy · ${st.active_staged_jobs || 0} lưu tạm`;
          const eng = [];
          if (st.libreoffice_ready) eng.push("Office");
          if (st.ocr_ready) eng.push("OCR");
          if (st.heic_ready) eng.push("HEIC");
          els.statEngines.textContent = eng.join(" · ") || "Cơ bản";
          els.statAiSub.textContent = st.ollama_running || st.cloud_ai_configured
            ? "Trợ lý AI: Đang hoạt động"
            : "AI hướng dẫn & trích xuất nhanh";
          if (st.settings) {
            if (els.chkAdminRequireAuth) els.chkAdminRequireAuth.checked = Boolean(st.settings.require_auth);
            if (els.chkAdminAllowReg) els.chkAdminAllowReg.checked = Boolean(st.settings.allow_registration);
            if (els.chkAdminRequireOtp) els.chkAdminRequireOtp.checked = Boolean(st.settings.require_email_otp);
          }
        })
        .catch(() => {});

      // Load Admin Gmail SMTP config (masked password)
      fetch("/api/admin/smtp", { cache: "no-store" })
        .then((r) => (r.ok ? r.json() : null))
        .then((smtp) => {
          if (!smtp) return;
          if (els.smtpUser) els.smtpUser.value = smtp.username || "";
          if (els.smtpPass) {
            els.smtpPass.value = "";
            els.smtpPass.placeholder = smtp.has_password
              ? "•••••••••••• (Đã lưu — để trống nếu giữ nguyên)"
              : "Mật khẩu ứng dụng Google (16 ký tự)";
          }
          if (els.smtpFromName) els.smtpFromName.value = smtp.from_name || "AutoSuite";
          if (els.smtpHost) els.smtpHost.value = smtp.host || "smtp.gmail.com";
          if (els.smtpPort) els.smtpPort.value = String(smtp.port || 587);
          if (els.adminSmtpStatus) {
            els.adminSmtpStatus.textContent = smtp.configured ? "✓ Đã sẵn sàng" : "Chưa cấu hình";
            els.adminSmtpStatus.className = smtp.configured ? "role-badge ok" : "role-badge";
          }
        })
        .catch(() => {});

      // Load Admin Cloud AI config (masked API key)
      fetch("/api/admin/ai", { cache: "no-store" })
        .then((r) => (r.ok ? r.json() : null))
        .then((ai) => {
          if (!ai) return;
          if (els.aiCfgBaseUrl) els.aiCfgBaseUrl.value = ai.base_url || "https://api.openai.com/v1";
          if (els.aiCfgModel) els.aiCfgModel.value = ai.model || "gpt-4o-mini";
          if (els.aiCfgApiKey) {
            els.aiCfgApiKey.value = "";
            els.aiCfgApiKey.placeholder = ai.configured
              ? `${ai.api_key_masked || "••••••••"} (Đã lưu — để trống nếu giữ nguyên)`
              : "API Key (được mã hóa an toàn trong DB)";
          }
          if (els.btnClearAiCfg) els.btnClearAiCfg.hidden = ai.source !== "admin_db";
          if (els.adminAiStatus) {
            els.adminAiStatus.textContent = ai.configured
              ? `✓ Đã kết nối (${ai.model || "AI"})`
              : "Chế độ cục bộ";
            els.adminAiStatus.className = ai.configured ? "role-badge ok" : "role-badge";
          }
        })
        .catch(() => {});

      // Load Admin Audit Logs
      fetch("/api/admin/audit-logs", { cache: "no-store" })
        .then((r) => (r.ok ? r.json() : null))
        .then((al) => {
          if (!al || !els.adminAuditList) return;
          const items = al.items || [];
          els.adminAuditList.innerHTML = "";
          if (els.adminAuditEmpty) els.adminAuditEmpty.hidden = items.length > 0;
          for (const row of items) {
            const li = document.createElement("li");
            li.className = "audit-log-item";
            const main = document.createElement("span");
            main.className = "audit-log-main";
            main.textContent = `[${row.actor_username}] ${row.action} → ${row.target}${row.detail ? ` (${row.detail})` : ""}`;
            const tm = document.createElement("span");
            tm.className = "audit-log-time";
            tm.textContent = formatDateVi(row.created_at);
            li.append(main, tm);
            els.adminAuditList.appendChild(li);
          }
        })
        .catch(() => {});

      els.adminUsersTbody.innerHTML = "";

      for (const u of data.users || []) {
        const tr = document.createElement("tr");
        tr.dataset.searchHay = normalizeViSearch(
          `${u.id} ${u.username} ${u.email} ${u.role} ${u.is_disabled ? "khoa" : "hoat dong"}`
        );
        const cells = [
          String(u.id),
          u.username + (state.user && u.id === state.user.id ? " (Bạn)" : ""),
          u.email,
        ];
        cells.forEach((txt) => {
          const td = document.createElement("td");
          td.textContent = txt;
          tr.appendChild(td);
        });

        const tdRole = document.createElement("td");
        const rb = document.createElement("span");
        rb.className = u.role === "Admin" ? "role-badge admin" : "role-badge";
        rb.textContent = u.role;
        tdRole.appendChild(rb);
        if (u.is_disabled) {
          const db = document.createElement("span");
          db.className = "role-badge disabled";
          db.style.marginLeft = "0.3rem";
          db.textContent = "Đã khóa";
          tdRole.appendChild(db);
        }
        if (u.using_default_password) {
          const pwWarn = document.createElement("span");
          pwWarn.className = "role-badge warn-pw";
          pwWarn.title = "Tài khoản Admin này vẫn đang dùng mật khẩu mặc định ban đầu!";
          pwWarn.textContent = "⚠ MK mặc định";
          tdRole.appendChild(pwWarn);
        }
        tr.appendChild(tdRole);

        const tdDate = document.createElement("td");
        tdDate.textContent = formatDateVi(u.created_at);
        tr.appendChild(tdDate);

        const tdAct = document.createElement("td");
        tdAct.style.display = "flex";
        tdAct.style.gap = "0.4rem";

        const nextRole = u.role === "Admin" ? "User" : "Admin";
        const roleBtn = document.createElement("button");
        roleBtn.type = "button";
        roleBtn.className = "btn-mini";
        roleBtn.textContent = nextRole === "Admin" ? "Nâng Admin" : "Hạ User";
        roleBtn.addEventListener("click", async () => {
          const ok = await openConfirmModal({
            title: "Đổi vai trò tài khoản",
            message: `Xác nhận đổi vai trò của "${u.username}" sang ${nextRole}?`,
            confirmLabel: nextRole === "Admin" ? "Nâng lên Admin" : "Hạ xuống User",
          });
          if (!ok) return;
          roleBtn.disabled = true;
          try {
            const r = await fetch(`/api/admin/users/${u.id}/role`, {
              method: "PATCH",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ role: nextRole }),
            });
            if (r.status === 401) {
              handleSessionExpired("Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.");
              return;
            }
            const resp = await r.json();
            if (!r.ok) showToast(resp.error || "Không đổi được quyền.", true);
            else {
              showToast(`Đã đổi quyền ${u.username} sang ${nextRole}.`);
              await refreshCurrentUser();
              loadAdminScreen();
            }
          } catch (_) {
            showToast("Lỗi kết nối khi cập nhật vai trò.", true);
          } finally {
            roleBtn.disabled = false;
          }
        });
        tdAct.appendChild(roleBtn);

        if (!state.user || u.id !== state.user.id) {
          const lockBtn = document.createElement("button");
          lockBtn.type = "button";
          lockBtn.className = "btn-mini";
          lockBtn.textContent = u.is_disabled ? "Mở khóa" : "Khóa";
          lockBtn.addEventListener("click", async () => {
            const wantDisable = !u.is_disabled;
            const ok = await openConfirmModal({
              title: wantDisable ? "Tạm khóa tài khoản" : "Mở khóa tài khoản",
              message: wantDisable
                ? `Tạm khóa tài khoản "${u.username}"? Người này sẽ bị đăng xuất và không thể đăng nhập lại cho tới khi được mở khóa.`
                : `Mở khóa lại cho tài khoản "${u.username}"?`,
              confirmLabel: wantDisable ? "Tạm khóa" : "Mở khóa",
              danger: wantDisable,
            });
            if (!ok) return;
            lockBtn.disabled = true;
            try {
              const r = await fetch(`/api/admin/users/${u.id}/status`, {
                method: "PATCH",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ is_disabled: wantDisable }),
              });
              if (r.status === 401) {
                handleSessionExpired("Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.");
                return;
              }
              const resp = await r.json();
              if (!r.ok) showToast(resp.error || "Không cập nhật được trạng thái.", true);
              else {
                showToast(wantDisable ? `Đã tạm khóa ${u.username}.` : `Đã mở khóa ${u.username}.`);
                loadAdminScreen();
              }
            } catch (_) {
              showToast("Lỗi kết nối khi cập nhật trạng thái tài khoản.", true);
            } finally {
              lockBtn.disabled = false;
            }
          });
          tdAct.appendChild(lockBtn);

          const resetPwBtn = document.createElement("button");
          resetPwBtn.type = "button";
          resetPwBtn.className = "btn-mini";
          resetPwBtn.textContent = "Đặt lại MK";
          resetPwBtn.addEventListener("click", async () => {
            const ok = await openConfirmModal({
              title: "Cấp mật khẩu tạm mới",
              message: `Tạo mật khẩu tạm mới cho tài khoản "${u.username}" và thu hồi các phiên đăng nhập cũ?`,
              confirmLabel: "Tạo mật khẩu tạm",
            });
            if (!ok) return;
            resetPwBtn.disabled = true;
            try {
              const r = await fetch(`/api/admin/users/${u.id}/reset-password`, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: "{}",
              });
              if (r.status === 401) {
                handleSessionExpired("Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.");
                return;
              }
              const resp = await r.json();
              if (!r.ok) {
                showToast(resp.error || "Không đặt lại được mật khẩu.", true);
              } else {
                showToast(`Đã cấp mật khẩu tạm mới cho ${u.username}.`);
                await openTempPasswordModal(u.username, resp.temporary_password);
              }
            } catch (_) {
              showToast("Lỗi kết nối khi đặt lại mật khẩu.", true);
            } finally {
              resetPwBtn.disabled = false;
            }
          });
          tdAct.appendChild(resetPwBtn);

          const rmBtn = document.createElement("button");
          rmBtn.type = "button";
          rmBtn.className = "btn-mini danger-text";
          rmBtn.textContent = "Xóa";
          rmBtn.addEventListener("click", async () => {
            const ok = await openConfirmModal({
              title: "Xóa vĩnh viễn tài khoản",
              message: `Xác nhận xóa vĩnh viễn tài khoản "${u.username}" (${u.email})? Hành động này không thể hoàn tác.`,
              confirmLabel: "Xóa vĩnh viễn",
              danger: true,
            });
            if (!ok) return;
            rmBtn.disabled = true;
            try {
              const r = await fetch(`/api/admin/users/${u.id}`, { method: "DELETE" });
              if (r.status === 401) {
                handleSessionExpired("Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.");
                return;
              }
              const resp = await r.json();
              if (!r.ok) showToast(resp.error || "Không xóa được người dùng.", true);
              else {
                showToast(`Đã xóa tài khoản ${u.username}.`);
                loadAdminScreen();
              }
            } catch (_) {
              showToast("Lỗi kết nối khi xóa người dùng.", true);
            } finally {
              rmBtn.disabled = false;
            }
          });
          tdAct.appendChild(rmBtn);
        }

        tr.appendChild(tdAct);
        els.adminUsersTbody.appendChild(tr);
      }
      filterAdminUsersTable();
    } catch (_) {
      showToast("Không tải được danh sách người dùng.", true);
    }
  }

  function resetPrivateClientState() {
    cleanupActiveTransport();
    stopActiveDocChat();
    try { stopFloatingChat(); } catch (_) {}
    fchatState.history = [];
    fchatState.docId = "";
    fchatState.docName = "";
    fchatState.docPages = 0;
    try { sessionStorage.removeItem(FCHAT_STORAGE_KEY); } catch (_) {}
    if (els.fchatDocPill) els.fchatDocPill.hidden = true;
    if (els.fchatMessages) {
      els.fchatMessages.innerHTML =
        '<div class="chat-empty-hint">Hỏi bất kỳ điều gì về AutoSuite, hoặc bấm biểu tượng <strong>📎</strong> bên dưới để tải tệp <strong>PDF, Word, PowerPoint, Excel, Ảnh chụp hoặc TXT</strong> lên tóm tắt &amp; hỏi đáp trực tiếp!</div>';
    }
    if (els.floatingChatRoot) els.floatingChatRoot.classList.remove("is-open");
    state.files = [];
    state.lastSubmittedFiles = [];
    state.currentJob = null;
    state.parentJobId = "";
    clearSensitiveUploadInputs();
    if (els.fchatCloudWrap) els.fchatCloudWrap.hidden = true;
    if (els.chkFchatCloudConsent) els.chkFchatCloudConsent.checked = false;
    try {
      signState.uploadedDataUrl = "";
      if (els.inputSignTyped) els.inputSignTyped.value = "";
      if (els.inputSignFile) els.inputSignFile.value = "";
      if (els.signUploadPreview) {
        els.signUploadPreview.innerHTML = "";
        els.signUploadPreview.hidden = true;
      }
      clearSignCanvas();
    } catch (_) {}
  }

  function handleSessionExpired(message) {
    state.user = null;
    pendingAfterLogin = null;
    resetPrivateClientState();
    renderAuthHeader();
    if (els.authContextNotice) {
      els.authContextNotice.textContent = `🔒 ${message || "Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại."}`;
      els.authContextNotice.hidden = false;
    }
    showToast(message || "Phiên đăng nhập đã hết hạn.", true);
    navigateView("login", true);
  }

  async function performLogout() {
    try {
      await fetch("/api/auth/logout", { method: "POST" });
    } catch (_) {}
    state.user = null;
    pendingAfterLogin = null;
    clearAuthContextNotice();
    resetPrivateClientState();
    renderAuthHeader();
    showToast("Đã đăng xuất và dọn sạch phiên làm việc an toàn.");
    navigateView("home", true);
  }

  function filterAdminUsersTable() {
    if (!els.adminUsersTbody) return;
    const q = normalizeViSearch(els.adminUserSearch ? els.adminUserSearch.value : "");
    const rows = Array.from(els.adminUsersTbody.querySelectorAll("tr"));
    let visible = 0;
    rows.forEach((tr) => {
      const hay = tr.dataset.searchHay || normalizeViSearch(tr.textContent || "");
      const hide = Boolean(q && !hay.includes(q));
      tr.hidden = hide;
      if (!hide) visible++;
    });
    if (els.adminSearchEmpty) {
      els.adminSearchEmpty.hidden = !(q && rows.length > 0 && visible === 0);
    }
  }
  function filterAccountHistoryList() {
    if (!els.historyList) return;
    const q = normalizeViSearch(els.accountHistorySearch ? els.accountHistorySearch.value : "");
    const rows = Array.from(els.historyList.querySelectorAll(".history-item"));
    let visible = 0;
    rows.forEach((li) => {
      const hay = li.dataset.searchHay || normalizeViSearch(li.textContent || "");
      const hide = Boolean(q && !hay.includes(q));
      li.hidden = hide;
      if (!hide) visible++;
    });
    if (els.historySearchEmpty) {
      els.historySearchEmpty.hidden = !(q && rows.length > 0 && visible === 0);
    }
  }
  if (els.adminUserSearch) {
    els.adminUserSearch.addEventListener("input", filterAdminUsersTable);
  }
  if (els.accountHistorySearch) {
    els.accountHistorySearch.addEventListener("input", filterAccountHistoryList);
  }
  if (els.btnClearHistory) {
    els.btnClearHistory.addEventListener("click", async () => {
      const ok = await openConfirmModal({
        title: "Xóa toàn bộ lịch sử?",
        message: "Bạn chắc chắn muốn xóa toàn bộ nhật ký lịch sử chuyển đổi trên tài khoản của mình?",
        confirmLabel: "Xóa tất cả",
        danger: true,
      });
      if (!ok) return;
      els.btnClearHistory.disabled = true;
      try {
        const res = await fetch("/api/account/history", { method: "DELETE" });
        if (res.status === 401) {
          handleSessionExpired("Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.");
          return;
        }
        if (res.ok) {
          els.historyList.innerHTML = "";
          els.historyEmpty.hidden = false;
          if (els.historySearchEmpty) els.historySearchEmpty.hidden = true;
          els.btnClearHistory.hidden = true;
          if (els.accountStatsStrip) els.accountStatsStrip.hidden = true;
          if (els.accountHistorySearchWrap) els.accountHistorySearchWrap.hidden = true;
          if (els.accountHistorySearch) els.accountHistorySearch.value = "";
          showToast("Đã xóa sạch lịch sử chuyển đổi của bạn.");
        } else {
          showToast("Không xóa được lịch sử. Vui lòng thử lại.", true);
        }
      } catch (_) {
        showToast("Lỗi kết nối khi xóa lịch sử.", true);
      } finally {
        els.btnClearHistory.disabled = false;
      }
    });
  }

  els.tabAuthLogin.addEventListener("click", () => navigateView("login", true));
  els.tabAuthSignup.addEventListener("click", () => navigateView("signup", true));
  els.navBtnLogout.addEventListener("click", performLogout);
  els.btnAccountLogout.addEventListener("click", performLogout);
  els.btnRefreshHistory.addEventListener("click", loadAccountScreen);
  els.btnRefreshAdmin.addEventListener("click", loadAdminScreen);

  document.querySelectorAll(".btn-pw-toggle").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = $(btn.dataset.pwTarget);
      if (!target) return;
      const showing = target.type === "password";
      target.type = showing ? "text" : "password";
      btn.setAttribute("aria-pressed", showing ? "true" : "false");
      btn.setAttribute("aria-label", showing ? "Ẩn mật khẩu" : "Hiện mật khẩu");
    });
  });

  els.formLogin.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    clearAuthErrors();
    const idVal = els.loginIdentifier.value.trim();
    const pwVal = els.loginPassword.value;
    let clientErr = false;
    if (!idVal) {
      setFieldError(els.loginIdentifier, els.errLoginIdentifier, "Vui lòng nhập email hoặc tên người dùng.");
      clientErr = true;
    }
    if (!pwVal) {
      setFieldError(els.loginPassword, els.errLoginPassword, "Vui lòng nhập mật khẩu.");
      clientErr = true;
    }
    if (clientErr) return;

    els.btnSubmitLogin.disabled = true;
    els.btnSubmitLogin.textContent = "Đang đăng nhập…";
    try {
      const res = await fetch("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          identifier: idVal,
          password: pwVal,
          remember_me: els.loginRemember.checked,
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        els.authErrorBox.textContent = data.error || "Đăng nhập thất bại.";
        els.authErrorBox.hidden = false;
        if (data.field_errors) {
          if (data.field_errors.identifier)
            setFieldError(els.loginIdentifier, els.errLoginIdentifier, data.field_errors.identifier);
          if (data.field_errors.password)
            setFieldError(els.loginPassword, els.errLoginPassword, data.field_errors.password);
        }
      } else {
        state.user = data.user;
        renderAuthHeader();
        els.formLogin.reset();
        showToast(`Chào mừng ${data.user.username}!`);
        completePendingAfterLogin();
      }
    } catch (_) {
      els.authErrorBox.textContent = "Không kết nối được máy chủ.";
      els.authErrorBox.hidden = false;
    } finally {
      els.btnSubmitLogin.disabled = false;
      els.btnSubmitLogin.textContent = "Đăng nhập";
    }
  });

  els.formSignup.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    clearAuthErrors();
    const uVal = els.signupUsername.value.trim();
    const eVal = els.signupEmail.value.trim();
    const otpVal = (els.signupOtpCode && els.signupOtpCode.value ? els.signupOtpCode.value : "").replace(/\s+/g, "");
    const pVal = els.signupPassword.value;
    const cVal = els.signupConfirm.value;
    const needOtp = Boolean(state.capabilities && state.capabilities.email_otp_required);
    let clientErr = false;
    if (uVal.length < 3) {
      setFieldError(els.signupUsername, els.errSignupUsername, "Tên người dùng cần tối thiểu 3 ký tự.");
      clientErr = true;
    }
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(eVal)) {
      setFieldError(els.signupEmail, els.errSignupEmail, "Vui lòng nhập địa chỉ email hợp lệ.");
      clientErr = true;
    }
    if (needOtp && !/^\d{6}$/.test(otpVal)) {
      setFieldError(els.signupOtpCode, els.errSignupOtp, "Vui lòng bấm 'Gửi mã OTP' và nhập đủ 6 chữ số.");
      clientErr = true;
    }
    if (pVal.length < 6) {
      setFieldError(els.signupPassword, els.errSignupPassword, "Mật khẩu cần tối thiểu 6 ký tự.");
      clientErr = true;
    }
    if (pVal !== cVal) {
      setFieldError(els.signupConfirm, els.errSignupConfirm, "Xác nhận mật khẩu chưa khớp.");
      clientErr = true;
    }
    if (clientErr) return;

    els.btnSubmitSignup.disabled = true;
    els.btnSubmitSignup.textContent = "Đang tạo tài khoản…";
    try {
      const res = await fetch("/api/auth/register", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          username: uVal,
          email: eVal,
          otp_code: otpVal,
          password: pVal,
          confirm_password: cVal,
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        els.authErrorBox.textContent = data.error || "Đăng ký thất bại.";
        els.authErrorBox.hidden = false;
        if (data.field_errors) {
          if (data.field_errors.username)
            setFieldError(els.signupUsername, els.errSignupUsername, data.field_errors.username);
          if (data.field_errors.email)
            setFieldError(els.signupEmail, els.errSignupEmail, data.field_errors.email);
          if (data.field_errors.otp_code)
            setFieldError(els.signupOtpCode, els.errSignupOtp, data.field_errors.otp_code);
          if (data.field_errors.password)
            setFieldError(els.signupPassword, els.errSignupPassword, data.field_errors.password);
          if (data.field_errors.confirm_password)
            setFieldError(els.signupConfirm, els.errSignupConfirm, data.field_errors.confirm_password);
        }
      } else {
        state.user = data.user;
        renderAuthHeader();
        els.formSignup.reset();
        showToast(`Đăng ký thành công! Vai trò: ${data.user.role}.`);
        completePendingAfterLogin();
      }
    } catch (_) {
      els.authErrorBox.textContent = "Không kết nối được máy chủ.";
      els.authErrorBox.hidden = false;
    } finally {
      els.btnSubmitSignup.disabled = false;
      els.btnSubmitSignup.textContent = "Đăng ký & Vào sử dụng ngay";
    }
  });

  els.formChangePw.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    els.pwChangeMsg.hidden = true;
    if (els.pwNew.value.length < 6) {
      els.pwChangeMsg.hidden = false;
      els.pwChangeMsg.className = "alert alert-error";
      els.pwChangeMsg.textContent = "Mật khẩu mới cần tối thiểu 6 ký tự.";
      return;
    }
    if (els.pwNew.value !== els.pwConfirm.value) {
      els.pwChangeMsg.hidden = false;
      els.pwChangeMsg.className = "alert alert-error";
      els.pwChangeMsg.textContent = "Xác nhận mật khẩu mới chưa khớp.";
      return;
    }

    els.btnSavePw.disabled = true;
    try {
      const res = await fetch("/api/account/password", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          current_password: els.pwCurrent.value,
          new_password: els.pwNew.value,
          confirm_password: els.pwConfirm.value,
        }),
      });
      const data = await res.json();
      els.pwChangeMsg.hidden = false;
      if (!res.ok) {
        els.pwChangeMsg.className = "alert alert-error";
        els.pwChangeMsg.textContent = data.error || "Đổi mật khẩu thất bại.";
      } else {
        els.pwChangeMsg.className = "alert alert-success";
        els.pwChangeMsg.textContent = data.message || "Đã cập nhật mật khẩu.";
        els.formChangePw.reset();
      }
    } catch (_) {
      els.pwChangeMsg.hidden = false;
      els.pwChangeMsg.className = "alert alert-error";
      els.pwChangeMsg.textContent = "Lỗi kết nối máy chủ.";
    } finally {
      els.btnSavePw.disabled = false;
    }
  });

  if (els.formAdminCreateUser) {
    els.formAdminCreateUser.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      els.adminCreateMsg.hidden = true;
      els.btnAdminCreateUser.disabled = true;
      try {
        const res = await fetch("/api/admin/users", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            username: els.adminNewUsername.value.trim(),
            email: els.adminNewEmail.value.trim(),
            password: els.adminNewPassword.value,
            role: els.adminNewRole.value,
          }),
        });
        const data = await res.json();
        els.adminCreateMsg.hidden = false;
        if (!res.ok) {
          els.adminCreateMsg.className = "alert alert-error";
          els.adminCreateMsg.textContent = data.error || "Không tạo được tài khoản.";
        } else {
          els.adminCreateMsg.className = "alert alert-success";
          els.adminCreateMsg.textContent = `✓ Đã tạo tài khoản ${data.user.username} (${data.user.role}).`;
          els.formAdminCreateUser.reset();
          loadAdminScreen();
        }
      } catch (_) {
        els.adminCreateMsg.hidden = false;
        els.adminCreateMsg.className = "alert alert-error";
        els.adminCreateMsg.textContent = "Lỗi kết nối máy chủ.";
      } finally {
        els.btnAdminCreateUser.disabled = false;
      }
    });
  }

  document.querySelectorAll("[data-sec-action]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.securityAction = btn.dataset.secAction;
      inspectAndRenderStaging();
    });
  });

  async function saveAdminSecuritySettings() {
    try {
      const res = await fetch("/api/admin/settings", {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          require_auth: Boolean(els.chkAdminRequireAuth && els.chkAdminRequireAuth.checked),
          allow_registration: Boolean(els.chkAdminAllowReg && els.chkAdminAllowReg.checked),
          require_email_otp: Boolean(els.chkAdminRequireOtp && els.chkAdminRequireOtp.checked),
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        showToast(data.error || "Không lưu được cài đặt bảo mật.", true);
        loadAdminScreen();
      } else {
        showToast("✓ Đã cập nhật chính sách bảo mật hệ thống.");
        syncCapabilities();
      }
    } catch (_) {
      showToast("Lỗi kết nối khi lưu cài đặt.", true);
    }
  }

  if (els.chkAdminRequireAuth) {
    els.chkAdminRequireAuth.addEventListener("change", saveAdminSecuritySettings);
  }
  if (els.chkAdminAllowReg) {
    els.chkAdminAllowReg.addEventListener("change", saveAdminSecuritySettings);
  }
  if (els.chkAdminRequireOtp) {
    els.chkAdminRequireOtp.addEventListener("change", saveAdminSecuritySettings);
  }

  if (els.btnSendSignupOtp) {
    els.btnSendSignupOtp.addEventListener("click", () => {
      requestEmailOtp(els.signupEmail, els.errSignupEmail, els.btnSendSignupOtp, "register");
    });
  }
  if (els.btnSendForgotOtp) {
    els.btnSendForgotOtp.addEventListener("click", () => {
      requestEmailOtp(els.forgotEmail, els.errForgotEmail, els.btnSendForgotOtp, "reset");
    });
  }

  if (els.formForgot) {
    els.formForgot.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      clearAuthErrors();
      const eVal = els.forgotEmail.value.trim().toLowerCase();
      const otpVal = (els.forgotOtpCode.value || "").replace(/\s+/g, "");
      const pVal = els.forgotNewPw.value;
      const cVal = els.forgotConfirmPw.value;
      let clientErr = false;
      if (!/^[^@\s]+@[^@\s]+\.[^@\s]{2,}$/.test(eVal)) {
        setFieldError(els.forgotEmail, els.errForgotEmail, "Vui lòng nhập địa chỉ email hợp lệ.");
        clientErr = true;
      }
      if (!/^\d{6}$/.test(otpVal)) {
        setFieldError(els.forgotOtpCode, els.errForgotOtp, "Mã OTP phải gồm đúng 6 chữ số.");
        clientErr = true;
      }
      if (pVal.length < 6) {
        setFieldError(els.forgotNewPw, els.errForgotNewPw, "Mật khẩu mới cần tối thiểu 6 ký tự.");
        clientErr = true;
      }
      if (pVal !== cVal) {
        setFieldError(els.forgotConfirmPw, els.errForgotConfirmPw, "Xác nhận mật khẩu mới chưa khớp.");
        clientErr = true;
      }
      if (clientErr) return;

      els.btnSubmitForgot.disabled = true;
      els.btnSubmitForgot.textContent = "Đang đặt lại mật khẩu…";
      try {
        const res = await fetch("/api/auth/forgot-password/reset", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            email: eVal,
            otp_code: otpVal,
            new_password: pVal,
            confirm_password: cVal,
          }),
        });
        const data = await res.json();
        if (!res.ok) {
          els.authErrorBox.textContent = data.error || "Không đặt lại được mật khẩu.";
          els.authErrorBox.hidden = false;
          if (data.field_errors) {
            if (data.field_errors.email)
              setFieldError(els.forgotEmail, els.errForgotEmail, data.field_errors.email);
            if (data.field_errors.otp_code)
              setFieldError(els.forgotOtpCode, els.errForgotOtp, data.field_errors.otp_code);
            if (data.field_errors.new_password)
              setFieldError(els.forgotNewPw, els.errForgotNewPw, data.field_errors.new_password);
            if (data.field_errors.confirm_password)
              setFieldError(els.forgotConfirmPw, els.errForgotConfirmPw, data.field_errors.confirm_password);
          }
        } else {
          els.formForgot.reset();
          showToast("✓ Đã đặt lại mật khẩu thành công! Mời bạn đăng nhập.");
          navigateView("login", true);
          if (els.loginIdentifier) els.loginIdentifier.value = eVal;
          if (els.authSuccessBox) {
            els.authSuccessBox.textContent =
              data.message || "Đặt lại mật khẩu thành công! Bạn có thể đăng nhập bằng mật khẩu mới.";
            els.authSuccessBox.hidden = false;
          }
        }
      } catch (_) {
        els.authErrorBox.textContent = "Lỗi kết nối máy chủ.";
        els.authErrorBox.hidden = false;
      } finally {
        els.btnSubmitForgot.disabled = false;
        els.btnSubmitForgot.textContent = "Đặt lại mật khẩu ngay";
      }
    });
  }

  if (els.formAdminSmtp) {
    els.formAdminSmtp.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      els.adminSmtpMsg.hidden = true;
      els.btnSaveSmtp.disabled = true;
      try {
        const payload = {
          username: (els.smtpUser.value || "").trim(),
          host: (els.smtpHost.value || "smtp.gmail.com").trim(),
          port: parseInt(els.smtpPort.value || "587", 10) || 587,
          from_name: (els.smtpFromName.value || "AutoSuite").trim(),
        };
        if (els.smtpPass.value && els.smtpPass.value.trim()) {
          payload.password = els.smtpPass.value.trim();
        }
        const res = await fetch("/api/admin/smtp", {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        const data = await res.json();
        els.adminSmtpMsg.hidden = false;
        if (!res.ok) {
          els.adminSmtpMsg.className = "alert alert-error";
          els.adminSmtpMsg.textContent = data.error || "Không lưu được cấu hình Gmail.";
        } else {
          els.adminSmtpMsg.className = "alert alert-success";
          els.adminSmtpMsg.textContent = data.smtp && data.smtp.configured
            ? "✓ Đã lưu cấu hình Gmail SMTP và bật xác minh OTP! Hãy bấm 'Gửi mail thử' để kiểm tra."
            : "Đã lưu cài đặt SMTP (hãy điền đủ Gmail & Mật khẩu ứng dụng 16 ký tự để kích hoạt).";
          if (els.smtpPass) els.smtpPass.value = "";
          await syncCapabilities();
          loadAdminScreen();
        }
      } catch (_) {
        els.adminSmtpMsg.hidden = false;
        els.adminSmtpMsg.className = "alert alert-error";
        els.adminSmtpMsg.textContent = "Lỗi kết nối khi lưu cấu hình Gmail.";
      } finally {
        els.btnSaveSmtp.disabled = false;
      }
    });
  }

  if (els.btnTestSmtp) {
    els.btnTestSmtp.addEventListener("click", async () => {
      els.adminSmtpMsg.hidden = true;
      els.btnTestSmtp.disabled = true;
      els.btnTestSmtp.textContent = "Đang gửi thử…";
      try {
        const res = await fetch("/api/admin/smtp/test", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ to_email: (els.smtpTestTo && els.smtpTestTo.value || "").trim() }),
        });
        const data = await res.json();
        els.adminSmtpMsg.hidden = false;
        if (!res.ok) {
          els.adminSmtpMsg.className = "alert alert-error";
          els.adminSmtpMsg.textContent = data.error || "Gửi email thử nghiệm thất bại.";
        } else {
          els.adminSmtpMsg.className = "alert alert-success";
          els.adminSmtpMsg.textContent = data.message || "✓ Gửi email thử nghiệm thành công!";
          showToast("✓ Đã gửi email thử nghiệm thành công!");
        }
      } catch (_) {
        els.adminSmtpMsg.hidden = false;
        els.adminSmtpMsg.className = "alert alert-error";
        els.adminSmtpMsg.textContent = "Lỗi kết nối máy chủ khi gửi thử.";
      } finally {
        els.btnTestSmtp.disabled = false;
        els.btnTestSmtp.textContent = "✉ Gửi mail thử";
      }
    });
  }

  document.querySelectorAll(".ai-preset-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      if (els.aiCfgBaseUrl) els.aiCfgBaseUrl.value = btn.dataset.aiPresetUrl || "";
      if (els.aiCfgModel) els.aiCfgModel.value = btn.dataset.aiPresetModel || "";
      if (els.aiCfgApiKey) els.aiCfgApiKey.focus();
      showToast(`Đã điền sẵn cấu hình ${btn.textContent}. Hãy dán API Key rồi bấm Lưu.`);
    });
  });

  if (els.formAdminAi) {
    els.formAdminAi.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      if (els.adminAiMsg) els.adminAiMsg.hidden = true;
      if (els.btnSaveAiCfg) els.btnSaveAiCfg.disabled = true;
      try {
        const payload = {
          base_url: (els.aiCfgBaseUrl && els.aiCfgBaseUrl.value || "").trim(),
          model: (els.aiCfgModel && els.aiCfgModel.value || "").trim(),
        };
        if (els.aiCfgApiKey && els.aiCfgApiKey.value.trim()) {
          payload.api_key = els.aiCfgApiKey.value.trim();
        }
        const res = await fetch("/api/admin/ai", {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        const data = await res.json();
        if (els.adminAiMsg) els.adminAiMsg.hidden = false;
        if (!res.ok) {
          if (els.adminAiMsg) {
            els.adminAiMsg.className = "alert alert-error";
            els.adminAiMsg.textContent = data.error || "Không lưu được cấu hình AI.";
          }
        } else {
          if (els.adminAiMsg) {
            els.adminAiMsg.className = "alert alert-success";
            els.adminAiMsg.textContent = data.ai && data.ai.configured
              ? "✓ Đã mã hóa & lưu cấu hình Trợ lý AI! Hãy bấm 'Kiểm tra kết nối' để xác nhận."
              : "Đã lưu cấu hình AI (chưa có API Key — chatbot vẫn dùng chế độ hướng dẫn & đọc tệp cục bộ).";
          }
          if (els.aiCfgApiKey) els.aiCfgApiKey.value = "";
          await syncCapabilities();
          loadAdminScreen();
        }
      } catch (_) {
        if (els.adminAiMsg) {
          els.adminAiMsg.hidden = false;
          els.adminAiMsg.className = "alert alert-error";
          els.adminAiMsg.textContent = "Lỗi kết nối máy chủ khi lưu cấu hình AI.";
        }
      } finally {
        if (els.btnSaveAiCfg) els.btnSaveAiCfg.disabled = false;
      }
    });
  }

  if (els.btnTestAiCfg) {
    els.btnTestAiCfg.addEventListener("click", async () => {
      if (els.adminAiMsg) els.adminAiMsg.hidden = true;
      els.btnTestAiCfg.disabled = true;
      els.btnTestAiCfg.textContent = "Đang kiểm tra…";
      try {
        const res = await fetch("/api/admin/ai/test", { method: "POST" });
        const data = await res.json();
        if (els.adminAiMsg) els.adminAiMsg.hidden = false;
        if (!res.ok) {
          if (els.adminAiMsg) {
            els.adminAiMsg.className = "alert alert-error";
            els.adminAiMsg.textContent = data.error || "Kiểm tra kết nối AI thất bại.";
          }
        } else {
          if (els.adminAiMsg) {
            els.adminAiMsg.className = "alert alert-success";
            els.adminAiMsg.textContent = `✓ ${data.message || "Kết nối Trợ lý AI thành công!"}`;
          }
          showToast("✓ Kết nối Trợ lý AI thành công!");
        }
      } catch (_) {
        if (els.adminAiMsg) {
          els.adminAiMsg.hidden = false;
          els.adminAiMsg.className = "alert alert-error";
          els.adminAiMsg.textContent = "Lỗi kết nối máy chủ khi kiểm tra AI.";
        }
      } finally {
        els.btnTestAiCfg.disabled = false;
        els.btnTestAiCfg.textContent = "⚡ Kiểm tra kết nối";
      }
    });
  }

  if (els.btnClearAiCfg) {
    els.btnClearAiCfg.addEventListener("click", async () => {
      const ok = await openConfirmModal({
        title: "Xóa API Key Trợ lý AI?",
        message: "Bạn chắc chắn muốn xóa API Key AI đang lưu trong cơ sở dữ liệu máy chủ?",
        confirmLabel: "Xóa API Key",
        danger: true,
      });
      if (!ok) return;
      els.btnClearAiCfg.disabled = true;
      try {
        const res = await fetch("/api/admin/ai", {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ api_key: "__CLEAR__" }),
        });
        if (res.status === 401) {
          handleSessionExpired("Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.");
          return;
        }
        if (res.ok) {
          showToast("Đã xóa API Key AI khỏi cơ sở dữ liệu.");
          await syncCapabilities();
          loadAdminScreen();
        }
      } catch (_) {
        showToast("Không xóa được API Key AI.", true);
      } finally {
        els.btnClearAiCfg.disabled = false;
      }
    });
  }

  // Browser History Back / Forward Support
  async function syncFromLocationHash() {
    const h = location.hash || "";
    if (h === "#login" || h === "#signup") {
      if (state.user) {
        history.replaceState({ view: "home" }, "", "#home");
        navigateView("home", false);
        return;
      }
      navigateView(h.slice(1), false);
    } else if (h === "#forgot") {
      navigateView("forgot", false);
    } else if (h === "#account") {
      await loadAccountScreen();
    } else if (h === "#admin") {
      await loadAdminScreen();
    } else if (h.startsWith("#download/")) {
      const jobId = h.slice("#download/".length).trim();
      if (state.currentJob && state.currentJob.job_id === jobId) {
        renderDownloadScreen(state.currentJob);
        navigateView("download", false, jobId);
        return;
      }
      const ok = await fetchJobSnapshot(jobId, (snap) => {
        renderDownloadScreen(snap);
        navigateView("download", false, jobId);
      });
      if (!ok) {
        if (!state.user && isAuthRequired()) {
          history.replaceState({ view: "home" }, "", "#home");
          navigateView("home", false);
        } else {
          history.replaceState({ view: "upload" }, "", "#upload");
          navigateView("upload", false);
        }
      }
    } else if (h === "#converting" && (state.activeXhr || state.activeSse || state.pollTimer)) {
      navigateView("converting", false);
    } else if (h.startsWith("#tool/")) {
      const requestedMode = h.slice("#tool/".length).trim();
      cleanupActiveTransport();
      const validModes = new Set([
        "auto",
        "office2pdf",
        "pdf2word",
        "ocr2pdf",
        "merge",
        "compresspdf",
        "splitpdf",
        "pdf2img",
        "securitypdf",
        "watermarkpdf",
        "signpdf",
        "pdf2xlsx",
      ]);
      const chosen = validModes.has(requestedMode) ? requestedMode : "auto";
      if (
        !requireLoginForAction(
          { type: "upload", mode: chosen },
          "Vui lòng đăng nhập để bắt đầu chuyển đổi tài liệu.",
          true
        )
      ) {
        return;
      }
      setMode(chosen);
      inspectAndRenderStaging();
      navigateView("upload", false);
    } else if (h === "#upload") {
      cleanupActiveTransport();
      if (
        !requireLoginForAction(
          { type: "upload", mode: state.mode || "auto" },
          "Vui lòng đăng nhập để bắt đầu chuyển đổi tài liệu.",
          true
        )
      ) {
        return;
      }
      inspectAndRenderStaging();
      navigateView("upload", false);
    } else {
      cleanupActiveTransport();
      if (h === "#converting" || (h && h !== "#home")) {
        history.replaceState({ view: "home" }, "", "#home");
      }
      navigateView("home", false);
    }
  }

  // -------------------------------------------------------------------------
  // Floating Site-Wide AI Assistant Chatbot (Available on Every Screen)
  // -------------------------------------------------------------------------
  const FCHAT_STORAGE_KEY = "autosuite_fchat_v1";
  const fchatState = {
    history: [],
    docId: "",
    docName: "",
    docPages: 0,
    abortCtrl: null,
  };

  function saveFloatingChatSession() {
    try {
      sessionStorage.setItem(
        FCHAT_STORAGE_KEY,
        JSON.stringify({
          history: fchatState.history.slice(-12),
          docId: fchatState.docId || "",
          docName: fchatState.docName || "",
          docPages: fchatState.docPages || 0,
        })
      );
    } catch (_) {}
  }

  function restoreFloatingChatSession() {
    try {
      const raw = sessionStorage.getItem(FCHAT_STORAGE_KEY);
      if (!raw) return;
      const saved = JSON.parse(raw);
      if (saved && Array.isArray(saved.history)) {
        fchatState.history = saved.history.slice(-12);
        for (const turn of fchatState.history) {
          if (turn && (turn.role === "user" || turn.role === "assistant") && turn.content) {
            appendFloatingBubble(turn.role, turn.content);
          }
        }
      }
      if (saved && saved.docId && saved.docName) {
        fchatState.docId = saved.docId;
        fchatState.docName = saved.docName;
        fchatState.docPages = saved.docPages || 0;
        if (els.fchatDocName) {
          els.fchatDocName.textContent = `${saved.docName}${saved.docPages ? ` (${saved.docPages} trang)` : ""}`;
        }
        if (els.fchatDocPill) els.fchatDocPill.hidden = false;
        syncFloatingChatCloudConsentVisibility();
      }
    } catch (_) {}
  }

  function syncFloatingChatCloudConsentVisibility() {
    if (!els.fchatCloudWrap) return;
    const hasDoc = Boolean(fchatState.docId);
    const hasCloud = Boolean(
      (state.capabilities && state.capabilities.cloud_ai_configured) ||
      (state.chatStatus && state.chatStatus.openai_ready)
    );
    els.fchatCloudWrap.hidden = !(hasDoc && hasCloud);
  }

  function stopFloatingChat() {
    if (fchatState.abortCtrl) {
      try { fchatState.abortCtrl.abort(); } catch (_) {}
      fchatState.abortCtrl = null;
    }
    if (els.btnFchatSend) els.btnFchatSend.hidden = false;
    if (els.btnFchatStop) els.btnFchatStop.hidden = true;
    if (els.inputFchat) els.inputFchat.disabled = false;
  }

  function appendFloatingBubble(role, text, _metaLabel) {
    if (!els.fchatMessages) return null;
    const empty = els.fchatMessages.querySelector(".chat-empty-hint");
    if (empty) empty.remove();
    const bubble = document.createElement("div");
    bubble.className = `chat-bubble ${role}`;
    const body = document.createElement("div");
    if (role === "assistant") renderSafeChatText(body, text || "");
    else body.textContent = text || "";
    bubble.appendChild(body);
    els.fchatMessages.appendChild(bubble);
    els.fchatMessages.scrollTop = els.fchatMessages.scrollHeight;
    return { bubble, metaEl: null, copyBtn: null, body };
  }

  async function sendFloatingChat(rawText) {
    const q = (rawText || "").trim();
    if (!q) return;
    stopFloatingChat();
    if (els.inputFchat) {
      els.inputFchat.value = "";
      els.inputFchat.disabled = true;
    }
    if (els.btnFchatSend) els.btnFchatSend.hidden = true;
    if (els.btnFchatStop) els.btnFchatStop.hidden = false;

    appendFloatingBubble("user", q);
    const ui = appendFloatingBubble("assistant", "Đang suy nghĩ…", "Trợ lý AI AutoSuite");
    const ctrl = new AbortController();
    fchatState.abortCtrl = ctrl;
    let full = "";

    try {
      const res = await fetch("/api/chat/assistant", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          message: q,
          history: fchatState.history.slice(-10),
          doc_id: fchatState.docId || "",
          cloud_consent: Boolean(els.chkFchatCloudConsent && els.chkFchatCloudConsent.checked),
        }),
        signal: ctrl.signal,
      });
      if (res.status === 401) {
        handleSessionExpired("Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại để dùng Trợ lý AI.");
        return;
      }
      if (!res.ok) {
        let err = "Không thể kết nối Trợ lý AI.";
        try { const j = await res.json(); if (j && j.error) err = j.error; } catch (_) {}
        if (res.status === 404 && fchatState.docId) {
          fchatState.docId = "";
          fchatState.docName = "";
          fchatState.docPages = 0;
          if (els.fchatDocPill) els.fchatDocPill.hidden = true;
          if (els.fchatCloudWrap) els.fchatCloudWrap.hidden = true;
          saveFloatingChatSession();
        }
        ui.bubble.className = "chat-bubble error";
        ui.body.textContent = err;
        if (els.inputFchat && !els.inputFchat.value) els.inputFchat.value = q;
        return;
      }
      const reader = res.body.getReader();
      const dec = new TextDecoder("utf-8");
      let buf = "";
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buf += dec.decode(value, { stream: true });
        let splitIdx;
        while ((splitIdx = buf.indexOf("\n\n")) !== -1) {
          const frame = buf.slice(0, splitIdx);
          buf = buf.slice(splitIdx + 2);
          let evName = "message";
          const dataLines = [];
          for (const ln of frame.split(/\r?\n/)) {
            if (ln.startsWith("event:")) evName = ln.slice(6).trim();
            else if (ln.startsWith("data:")) dataLines.push(ln.slice(5).trimStart());
          }
          if (!dataLines.length) continue;
          let payload = null;
          try { payload = JSON.parse(dataLines.join("\n")); } catch (_) {}
          if (!payload) continue;
          if (evName === "delta" && payload.text) {
            full += payload.text;
            renderSafeChatText(ui.body, full);
            scrollChatIfNearBottom(els.fchatMessages);
          } else if (evName === "error" && payload.error) {
            ui.bubble.className = "chat-bubble error";
            ui.body.textContent = payload.error;
          }
        }
      }
      if (full.trim()) {
        const clean = full.trim();
        fchatState.history.push({ role: "user", content: q });
        fchatState.history.push({ role: "assistant", content: clean });
        if (fchatState.history.length > 12) fchatState.history = fchatState.history.slice(-12);
        saveFloatingChatSession();
      }
    } catch (err) {
      if (err && err.name === "AbortError") {
        if (!full.trim()) ui.body.textContent = "Đã dừng trả lời.";
      } else {
        ui.bubble.className = "chat-bubble error";
        ui.body.textContent = "Kết nối trợ lý bị gián đoạn. Vui lòng thử lại.";
        if (!full.trim() && els.inputFchat && !els.inputFchat.value) {
          els.inputFchat.value = q;
        }
      }
    } finally {
      stopFloatingChat();
      if (els.inputFchat) els.inputFchat.focus();
    }
  }

  if (els.fabAiChat && els.fchatPanel) {
    els.fabAiChat.addEventListener("click", () => {
      const willOpen = els.fchatPanel.hidden;
      els.fchatPanel.hidden = !willOpen;
      if (els.floatingChatRoot) els.floatingChatRoot.classList.toggle("is-open", willOpen);
      els.fabAiChat.setAttribute("aria-expanded", willOpen ? "true" : "false");
      if (willOpen && els.inputFchat) els.inputFchat.focus();
    });
  }
  if (els.btnFchatClose && els.fchatPanel) {
    els.btnFchatClose.addEventListener("click", () => {
      els.fchatPanel.hidden = true;
      if (els.floatingChatRoot) els.floatingChatRoot.classList.remove("is-open");
      if (els.fabAiChat) els.fabAiChat.setAttribute("aria-expanded", "false");
    });
  }
  if (els.btnFchatClear && els.fchatMessages) {
    els.btnFchatClear.addEventListener("click", () => {
      stopFloatingChat();
      fchatState.history = [];
      saveFloatingChatSession();
      els.fchatMessages.innerHTML =
        '<div class="chat-empty-hint">Hỏi bất kỳ điều gì về AutoSuite, hoặc bấm biểu tượng <strong>📎</strong> bên dưới để tải tệp <strong>PDF, Word, PowerPoint, Excel, Ảnh chụp hoặc TXT</strong> lên tóm tắt &amp; hỏi đáp trực tiếp!</div>';
    });
  }
  if (els.btnFchatStop) {
    els.btnFchatStop.addEventListener("click", stopFloatingChat);
  }
  if (els.fchatChips) {
    els.fchatChips.querySelectorAll(".fchat-chip").forEach((chip) => {
      chip.addEventListener("click", () => {
        const p = chip.getAttribute("data-fprompt");
        if (p) sendFloatingChat(p);
      });
    });
  }
  if (els.formFchat) {
    els.formFchat.addEventListener("submit", (ev) => {
      ev.preventDefault();
      if (els.inputFchat) sendFloatingChat(els.inputFchat.value);
    });
  }
  if (els.btnFchatAttach && els.fchatFileInput) {
    els.btnFchatAttach.addEventListener("click", () => {
      els.fchatFileInput.value = "";
      els.fchatFileInput.click();
    });
    els.fchatFileInput.addEventListener("change", async () => {
      const file = els.fchatFileInput.files && els.fchatFileInput.files[0];
      if (!file) return;
      if (file.size === 0) {
        showToast("Tệp đính kèm bị rỗng (0 B).", true);
        return;
      }
      if (file.size > 20 * 1024 * 1024) {
        showToast("Tệp đính kèm khung chat tối đa 20 MB.", true);
        return;
      }
      els.btnFchatAttach.disabled = true;
      els.btnFchatAttach.textContent = "⏳";
      const uploadingUi = appendFloatingBubble("assistant", `Đang đọc nội dung tệp "${file.name}"…`);
      try {
        const fd = new FormData();
        fd.append("file", file, file.name);
        const res = await fetch("/api/chat/upload", { method: "POST", body: fd });
        if (res.status === 401) {
          if (uploadingUi && uploadingUi.bubble) uploadingUi.bubble.remove();
          handleSessionExpired("Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại để đính kèm tệp.");
          return;
        }
        const data = await res.json();
        if (!res.ok) {
          if (uploadingUi) {
            uploadingUi.bubble.className = "chat-bubble error";
            uploadingUi.body.textContent = data.error || "Không đọc được tệp đính kèm.";
          }
          showToast(data.error || "Không đọc được tệp đính kèm.", true);
        } else {
          fchatState.docId = data.doc_id;
          fchatState.docName = data.doc_name;
          fchatState.docPages = data.page_count || 0;
          fchatState.history = [];
          if (els.fchatDocName) els.fchatDocName.textContent = `${data.doc_name} (${data.page_count} trang)`;
          if (els.fchatDocPill) els.fchatDocPill.hidden = false;
          syncFloatingChatCloudConsentVisibility();
          if (uploadingUi) {
            renderSafeChatText(
              uploadingUi.body,
              `Đã đọc xong **${data.doc_name}** (${data.page_count} trang). Bạn muốn mình tóm tắt hay tìm thông tin gì trong tài liệu này?`
            );
          }
          saveFloatingChatSession();
          showToast(`✓ Đã đính kèm "${data.doc_name}" vào khung chat!`);
        }
      } catch (_) {
        if (uploadingUi) {
          uploadingUi.bubble.className = "chat-bubble error";
          uploadingUi.body.textContent = "Lỗi kết nối khi tải tệp vào khung chat.";
        }
        showToast("Lỗi kết nối khi tải tệp vào khung chat.", true);
      } finally {
        els.btnFchatAttach.disabled = false;
        els.btnFchatAttach.textContent = "📎";
      }
    });
  }
  if (els.btnFchatDetach) {
    els.btnFchatDetach.addEventListener("click", () => {
      fchatState.docId = "";
      fchatState.docName = "";
      fchatState.docPages = 0;
      if (els.fchatDocPill) els.fchatDocPill.hidden = true;
      if (els.fchatCloudWrap) els.fchatCloudWrap.hidden = true;
      if (els.chkFchatCloudConsent) els.chkFchatCloudConsent.checked = false;
      saveFloatingChatSession();
      showToast("Đã gỡ tệp đính kèm khỏi khung chat.");
    });
  }

  // Light / Dark Theme Toggle (Persisted in localStorage)
  function applyTheme(theme) {
    const isDark = theme === "dark";
    document.documentElement.dataset.theme = isDark ? "dark" : "light";
    if (els.btnThemeToggle) {
      const label = isDark ? "Chuyển sang giao diện Sáng" : "Chuyển sang giao diện Tối";
      els.btnThemeToggle.title = label;
      els.btnThemeToggle.setAttribute("aria-label", label);
      els.btnThemeToggle.setAttribute("aria-pressed", isDark ? "true" : "false");
    }
  }
  try {
    const savedTheme = localStorage.getItem("autosuite_theme");
    if (savedTheme === "dark") applyTheme("dark");
  } catch (_) {}
  if (els.btnThemeToggle) {
    els.btnThemeToggle.addEventListener("click", () => {
      const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
      applyTheme(next);
      try { localStorage.setItem("autosuite_theme", next); } catch (_) {}
    });
  }

  // -------------------------------------------------------------------------
  // v1.1 Visual PDF Page Organizer (Thumbnail Grid) & Electronic Signature Studio
  // -------------------------------------------------------------------------
  const vpageState = {
    fileKey: "",
    items: [], // [{ page, dataUrl, rotate, included }]
    dirty: false,
    totalPages: 0,
    loading: false,
  };

  function syncManualSplitDimState() {
    const dimmed = Boolean(vpageState.dirty && vpageState.items.length > 0);
    if (els.inputPageRanges && els.inputPageRanges.parentElement) {
      els.inputPageRanges.parentElement.classList.toggle("split-manual-dimmed", dimmed);
    }
    if (els.selectRotation && els.selectRotation.parentElement) {
      els.selectRotation.parentElement.classList.toggle("split-manual-dimmed", dimmed);
    }
    if (els.vpageOverrideNote) {
      els.vpageOverrideNote.hidden = !dimmed;
    }
  }

  function resetVisualPageOrganizer() {
    vpageState.fileKey = "";
    vpageState.items = [];
    vpageState.dirty = false;
    vpageState.totalPages = 0;
    vpageState.loading = false;
    if (els.vpageGrid) els.vpageGrid.innerHTML = "";
    if (els.visualOrganizerBox) els.visualOrganizerBox.hidden = true;
    syncManualSplitDimState();
  }

  function renderVisualPageGrid() {
    if (!els.vpageGrid || !els.vpageStatus) return;
    els.vpageGrid.innerHTML = "";
    const kept = vpageState.items.filter((x) => x.included).length;
    const extraPages = Math.max(0, vpageState.totalPages - vpageState.items.length);
    const extraNotice =
      extraPages > 0
        ? ` · Đang hiện ${vpageState.items.length}/${vpageState.totalPages} trang đầu (trang ${vpageState.items.length + 1}–${vpageState.totalPages} tự động giữ nguyên phía sau)`
        : "";
    els.vpageStatus.textContent = `Giữ ${kept + extraPages}/${vpageState.totalPages || vpageState.items.length} trang${
      vpageState.dirty ? " · Đã chỉnh trực quan" : " · Bấm ảnh để ẩn/hiện hoặc xoay ↻"
    }${extraNotice}`;
    syncManualSplitDimState();

    vpageState.items.forEach((item, idx) => {
      const card = document.createElement("div");
      card.className = item.included ? "vpage-card" : "vpage-card excluded";

      const thumbWrap = document.createElement("div");
      thumbWrap.className = "vpage-thumb-wrap";
      thumbWrap.tabIndex = 0;
      thumbWrap.setAttribute("role", "button");
      thumbWrap.setAttribute("aria-pressed", item.included ? "true" : "false");
      thumbWrap.setAttribute(
        "aria-label",
        item.included ? `Trang ${item.page} — bấm để bỏ trang này` : `Trang ${item.page} — bấm để giữ lại trang này`
      );
      thumbWrap.title = item.included ? "Bấm để bỏ trang này" : "Bấm để giữ lại trang này";
      const togglePageIncluded = () => {
        item.included = !item.included;
        vpageState.dirty = true;
        renderVisualPageGrid();
      };
      thumbWrap.addEventListener("click", togglePageIncluded);
      thumbWrap.addEventListener("keydown", (ev) => {
        if (ev.key === "Enter" || ev.key === " ") {
          ev.preventDefault();
          togglePageIncluded();
        }
      });

      const img = document.createElement("img");
      img.className = "vpage-thumb";
      img.src = item.dataUrl;
      img.alt = `Trang ${item.page}`;
      img.style.transform = `rotate(${item.rotate}deg)`;
      thumbWrap.appendChild(img);

      const meta = document.createElement("div");
      meta.className = "vpage-meta";
      meta.textContent = `Trang ${item.page}${item.rotate ? ` (${item.rotate}°)` : ""}`;

      const btns = document.createElement("div");
      btns.className = "vpage-btns";

      const bLeft = document.createElement("button");
      bLeft.type = "button";
      bLeft.className = "vpage-btn";
      bLeft.textContent = "←";
      bLeft.title = "Đẩy sang trái";
      bLeft.setAttribute("aria-label", `Đẩy trang ${item.page} sang trái`);
      bLeft.disabled = idx === 0;
      bLeft.addEventListener("click", () => {
        if (idx <= 0) return;
        const [mv] = vpageState.items.splice(idx, 1);
        vpageState.items.splice(idx - 1, 0, mv);
        vpageState.dirty = true;
        renderVisualPageGrid();
      });

      const bRot = document.createElement("button");
      bRot.type = "button";
      bRot.className = "vpage-btn";
      bRot.textContent = "↻";
      bRot.title = "Xoay phải 90°";
      bRot.setAttribute("aria-label", `Xoay trang ${item.page} thêm 90 độ`);
      bRot.addEventListener("click", () => {
        item.rotate = (item.rotate + 90) % 360;
        vpageState.dirty = true;
        renderVisualPageGrid();
      });

      const bRight = document.createElement("button");
      bRight.type = "button";
      bRight.className = "vpage-btn";
      bRight.textContent = "→";
      bRight.title = "Đẩy sang phải";
      bRight.setAttribute("aria-label", `Đẩy trang ${item.page} sang phải`);
      bRight.disabled = idx === vpageState.items.length - 1;
      bRight.addEventListener("click", () => {
        if (idx >= vpageState.items.length - 1) return;
        const [mv] = vpageState.items.splice(idx, 1);
        vpageState.items.splice(idx + 1, 0, mv);
        vpageState.dirty = true;
        renderVisualPageGrid();
      });

      const bDel = document.createElement("button");
      bDel.type = "button";
      bDel.className = "vpage-btn danger";
      bDel.textContent = item.included ? "✕" : "+";
      bDel.title = item.included ? "Bỏ trang này" : "Giữ lại trang này";
      bDel.setAttribute("aria-label", item.included ? `Bỏ trang ${item.page}` : `Giữ lại trang ${item.page}`);
      bDel.addEventListener("click", () => {
        item.included = !item.included;
        vpageState.dirty = true;
        renderVisualPageGrid();
      });

      btns.append(bLeft, bRot, bRight, bDel);
      card.append(thumbWrap, meta, btns);
      els.vpageGrid.appendChild(card);
    });
  }

  async function syncVisualPageOrganizer(route) {
    if (!els.visualOrganizerBox) return;
    if (!route || !route.showSplitOpts || route.eligibleFiles.length !== 1) {
      els.visualOrganizerBox.hidden = true;
      return;
    }
    const pdfFile = route.eligibleFiles[0];
    if (getExt(pdfFile.name) !== ".pdf" || !state.user) {
      els.visualOrganizerBox.hidden = true;
      return;
    }
    const key = `${pdfFile.name}:${pdfFile.size}:${pdfFile.lastModified}`;
    els.visualOrganizerBox.hidden = false;
    if (vpageState.fileKey === key && (vpageState.items.length > 0 || vpageState.loading)) {
      return;
    }
    vpageState.fileKey = key;
    vpageState.items = [];
    vpageState.dirty = false;
    vpageState.loading = true;
    if (els.vpageGrid) els.vpageGrid.innerHTML = "";
    if (els.vpageLoading) els.vpageLoading.hidden = false;
    if (els.vpageStatus) els.vpageStatus.textContent = "";

    try {
      const fd = new FormData();
      fd.append("file", pdfFile, pdfFile.name);
      const res = await fetch("/api/pdf/thumbnails", { method: "POST", body: fd });
      if (vpageState.fileKey !== key) return;
      if (res.status === 401) {
        handleSessionExpired("Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.");
        return;
      }
      const data = await res.json();
      if (!res.ok || !Array.isArray(data.pages)) {
        if (els.vpageStatus) els.vpageStatus.textContent = data.error || "Không tạo được ảnh xem trước trang.";
        return;
      }
      vpageState.totalPages = data.total_pages || data.pages.length;
      vpageState.items = data.pages.map((p) => ({
        page: p.page,
        dataUrl: p.data_url,
        rotate: 0,
        included: true,
      }));
      renderVisualPageGrid();
    } catch (_) {
      if (els.vpageStatus) els.vpageStatus.textContent = "Không tải được ảnh xem trước — bạn vẫn có thể nhập khoảng trang ở trên.";
    } finally {
      vpageState.loading = false;
      if (els.vpageLoading) els.vpageLoading.hidden = true;
    }
  }

  function getVisualPagePlanJson() {
    if (!vpageState.dirty || !vpageState.items.length) return "";
    const kept = vpageState.items
      .filter((x) => x.included)
      .map((x) => ({ page: x.page, rotate: x.rotate || 0 }));
    // Preserve trailing pages beyond the 36-page thumbnail preview window automatically
    if (vpageState.totalPages > vpageState.items.length) {
      for (let p = vpageState.items.length + 1; p <= vpageState.totalPages; p++) {
        kept.push({ page: p, rotate: 0 });
      }
    }
    return JSON.stringify(kept);
  }

  if (els.inputPageRanges) {
    els.inputPageRanges.addEventListener("input", () => {
      if (vpageState.dirty && els.inputPageRanges.value.trim()) {
        vpageState.dirty = false;
        renderVisualPageGrid();
      }
    });
  }
  if (els.selectRotation) {
    els.selectRotation.addEventListener("change", () => {
      if (vpageState.dirty) {
        vpageState.dirty = false;
        renderVisualPageGrid();
      }
    });
  }

  if (els.btnVpageSelectAll) {
    els.btnVpageSelectAll.addEventListener("click", () => {
      vpageState.items.forEach((x) => { x.included = true; });
      vpageState.dirty = true;
      renderVisualPageGrid();
    });
  }
  if (els.btnVpageReset) {
    els.btnVpageReset.addEventListener("click", () => {
      vpageState.items.sort((a, b) => a.page - b.page);
      vpageState.items.forEach((x) => {
        x.included = true;
        x.rotate = 0;
      });
      vpageState.dirty = false;
      renderVisualPageGrid();
    });
  }

  // Electronic Signature Studio Controller (HiDPI Retina Canvas + Auto-fit Type + Safe Upload)
  const SIGN_LOGICAL_W = 520;
  const SIGN_LOGICAL_H = 150;
  const signState = {
    tab: "draw", // draw | type | upload
    ink: "#0f172a",
    hasDrawing: false,
    drawing: false,
    strokes: [], // [{ color, points: [{x, y}] }] in logical 520x150 coords
    activeStroke: null,
    uploadedDataUrl: "",
    dpr: Math.min(window.devicePixelRatio || 1, 3),
  };

  function ensureSignCanvasBacking() {
    if (!els.signCanvas) return null;
    const dpr = Math.min(window.devicePixelRatio || 1, 3);
    signState.dpr = dpr;
    const targetW = Math.round(SIGN_LOGICAL_W * dpr);
    const targetH = Math.round(SIGN_LOGICAL_H * dpr);
    if (els.signCanvas.width !== targetW || els.signCanvas.height !== targetH) {
      els.signCanvas.width = targetW;
      els.signCanvas.height = targetH;
    }
    const ctx = els.signCanvas.getContext("2d");
    if (ctx) ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    return ctx;
  }

  function redrawSignCanvas() {
    const ctx = ensureSignCanvasBacking();
    if (!ctx) return;
    ctx.clearRect(0, 0, SIGN_LOGICAL_W, SIGN_LOGICAL_H);
    for (const stroke of signState.strokes) {
      if (!stroke.points || stroke.points.length === 0) continue;
      ctx.beginPath();
      ctx.strokeStyle = stroke.color || "#0f172a";
      ctx.lineWidth = 3.2;
      ctx.lineCap = "round";
      ctx.lineJoin = "round";
      ctx.moveTo(stroke.points[0].x, stroke.points[0].y);
      if (stroke.points.length === 1) {
        ctx.lineTo(stroke.points[0].x + 0.5, stroke.points[0].y + 0.5);
      } else {
        for (let i = 1; i < stroke.points.length; i++) {
          ctx.lineTo(stroke.points[i].x, stroke.points[i].y);
        }
      }
      ctx.stroke();
    }
    signState.hasDrawing = signState.strokes.length > 0;
    if (els.btnSignUndo) {
      els.btnSignUndo.disabled = signState.strokes.length === 0;
    }
  }

  function updateSignLivePreview() {
    if (els.signPreviewPage && els.selectSignPos) {
      const pos = els.selectSignPos.value || "bottom_right";
      els.signPreviewPage.className = `sign-preview-page pos-${pos}`;
    }
    if (els.signPreviewSlot && els.selectSignScale) {
      const scale = Math.max(14, Math.min(48, parseInt(els.selectSignScale.value || "24", 10) || 24));
      els.signPreviewSlot.style.width = `${scale}%`;
    }
    if (!els.signPreviewImg || !els.signPreviewPlaceholder) return;
    const url = exportCurrentSignatureDataUrl();
    if (url) {
      els.signPreviewImg.src = url;
      els.signPreviewImg.hidden = false;
      els.signPreviewPlaceholder.hidden = true;
    } else {
      els.signPreviewImg.removeAttribute("src");
      els.signPreviewImg.hidden = true;
      els.signPreviewPlaceholder.hidden = false;
    }
  }

  function clearSignCanvas() {
    signState.strokes = [];
    signState.activeStroke = null;
    signState.drawing = false;
    redrawSignCanvas();
    updateSignLivePreview();
  }

  function exportCurrentSignatureDataUrl() {
    if (signState.tab === "upload") {
      return signState.uploadedDataUrl || "";
    }
    if (signState.tab === "type") {
      const txt = ((els.inputSignTyped && els.inputSignTyped.value) || "").trim();
      if (!txt) return "";
      const c = document.createElement("canvas");
      c.width = 720;
      c.height = 180;
      const ctx = c.getContext("2d");
      if (!ctx) return "";
      ctx.clearRect(0, 0, c.width, c.height);
      ctx.fillStyle = signState.ink;
      let fontSize = 64;
      const maxTextWidth = c.width - 44;
      while (fontSize > 24) {
        ctx.font = `italic 600 ${fontSize}px "Segoe Script", "Brush Script MT", Georgia, serif`;
        if (ctx.measureText(txt).width <= maxTextWidth) break;
        fontSize -= 4;
      }
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(txt, c.width / 2, c.height / 2);
      return c.toDataURL("image/png");
    }
    if (!signState.hasDrawing || !els.signCanvas) return "";
    return els.signCanvas.toDataURL("image/png");
  }

  if (els.signCanvas) {
    ensureSignCanvasBacking();
    const getPos = (ev) => {
      const r = els.signCanvas.getBoundingClientRect();
      const sx = SIGN_LOGICAL_W / Math.max(r.width, 1);
      const sy = SIGN_LOGICAL_H / Math.max(r.height, 1);
      return { x: (ev.clientX - r.left) * sx, y: (ev.clientY - r.top) * sy };
    };
    els.signCanvas.addEventListener("pointerdown", (ev) => {
      const ctx = ensureSignCanvasBacking();
      if (!ctx) return;
      ev.preventDefault();
      els.signCanvas.setPointerCapture(ev.pointerId);
      signState.drawing = true;
      signState.hasDrawing = true;
      const p = getPos(ev);
      const stroke = { color: signState.ink, points: [p] };
      signState.activeStroke = stroke;
      signState.strokes.push(stroke);
      if (els.btnSignUndo) els.btnSignUndo.disabled = false;
      ctx.beginPath();
      ctx.moveTo(p.x, p.y);
      ctx.strokeStyle = signState.ink;
      ctx.lineWidth = 3.2;
      ctx.lineCap = "round";
      ctx.lineJoin = "round";
      ctx.lineTo(p.x + 0.5, p.y + 0.5);
      ctx.stroke();
    });
    els.signCanvas.addEventListener("pointermove", (ev) => {
      if (!signState.drawing) return;
      const ctx = els.signCanvas.getContext("2d");
      if (!ctx) return;
      ev.preventDefault();
      const p = getPos(ev);
      if (signState.activeStroke) signState.activeStroke.points.push(p);
      ctx.lineTo(p.x, p.y);
      ctx.stroke();
    });
    const endDraw = () => {
      if (!signState.drawing) return;
      signState.drawing = false;
      signState.activeStroke = null;
      updateSignLivePreview();
    };
    els.signCanvas.addEventListener("pointerup", endDraw);
    els.signCanvas.addEventListener("pointercancel", endDraw);
  }

  document.querySelectorAll("[data-sign-tab]").forEach((btn) => {
    btn.addEventListener("click", () => {
      signState.tab = btn.dataset.signTab || "draw";
      document.querySelectorAll("[data-sign-tab]").forEach((b) => {
        b.classList.toggle("active", b === btn);
      });
      if (els.signPanelDraw) els.signPanelDraw.hidden = signState.tab !== "draw";
      if (els.signPanelType) els.signPanelType.hidden = signState.tab !== "type";
      if (els.signPanelUpload) els.signPanelUpload.hidden = signState.tab !== "upload";
      if (els.signInkGroup) els.signInkGroup.hidden = signState.tab === "upload";
      if (els.btnSignUndo) els.btnSignUndo.hidden = signState.tab !== "draw";
      if (els.btnSignClear) els.btnSignClear.hidden = signState.tab !== "draw";
      updateSignLivePreview();
    });
  });

  document.querySelectorAll(".ink-dot[data-ink]").forEach((dot) => {
    dot.addEventListener("click", () => {
      signState.ink = dot.dataset.ink || "#0f172a";
      document.querySelectorAll(".ink-dot[data-ink]").forEach((d) => {
        d.classList.toggle("active", d === dot);
      });
      updateSignLivePreview();
    });
  });

  if (els.btnSignUndo) {
    els.btnSignUndo.addEventListener("click", () => {
      if (!signState.strokes.length) return;
      signState.strokes.pop();
      redrawSignCanvas();
      updateSignLivePreview();
    });
  }
  if (els.btnSignClear) {
    els.btnSignClear.addEventListener("click", clearSignCanvas);
  }
  if (els.inputSignTyped) {
    els.inputSignTyped.addEventListener("input", updateSignLivePreview);
  }
  if (els.selectSignPos) {
    els.selectSignPos.addEventListener("change", updateSignLivePreview);
  }
  if (els.selectSignScale) {
    els.selectSignScale.addEventListener("change", updateSignLivePreview);
  }
  if (els.selectSignPage && els.signCustomPageWrap) {
    els.selectSignPage.addEventListener("change", () => {
      els.signCustomPageWrap.hidden = els.selectSignPage.value !== "custom";
    });
  }
  if (els.inputSignFile) {
    els.inputSignFile.addEventListener("change", () => {
      const f = els.inputSignFile.files && els.inputSignFile.files[0];
      if (!f) return;
      if (!f.type.startsWith("image/") && ![".png", ".jpg", ".jpeg", ".webp"].includes(getExt(f.name))) {
        showToast("Vui lòng chọn tệp ảnh chữ ký/con dấu (.png, .jpg, .webp).", true);
        els.inputSignFile.value = "";
        return;
      }
      if (f.size > 3 * 1024 * 1024) {
        showToast("Ảnh chữ ký/con dấu cần nhỏ hơn 3 MB.", true);
        els.inputSignFile.value = "";
        return;
      }
      const reader = new FileReader();
      reader.onload = () => {
        const rawUrl = String(reader.result || "");
        const tmpImg = new Image();
        tmpImg.onload = () => {
          const maxDim = 900;
          let w = tmpImg.naturalWidth || 400;
          let h = tmpImg.naturalHeight || 160;
          let finalUrl = rawUrl;
          if (w > maxDim || h > maxDim || rawUrl.length > 2_000_000) {
            const scale = Math.min(maxDim / Math.max(w, 1), maxDim / Math.max(h, 1), 1);
            const c = document.createElement("canvas");
            c.width = Math.max(1, Math.round(w * scale));
            c.height = Math.max(1, Math.round(h * scale));
            const ctx = c.getContext("2d");
            if (ctx) {
              ctx.drawImage(tmpImg, 0, 0, c.width, c.height);
              finalUrl = c.toDataURL("image/png");
            }
          }
          signState.uploadedDataUrl = finalUrl;
          if (els.signUploadPreview) {
            els.signUploadPreview.innerHTML = "";
            const im = document.createElement("img");
            im.src = signState.uploadedDataUrl;
            im.alt = "Chữ ký đã tải lên";
            els.signUploadPreview.appendChild(im);
            els.signUploadPreview.hidden = false;
          }
          updateSignLivePreview();
        };
        tmpImg.onerror = () => {
          showToast("Không đọc được tệp ảnh chữ ký này.", true);
          els.inputSignFile.value = "";
        };
        tmpImg.src = rawUrl;
      };
      reader.readAsDataURL(f);
    });
  }
  updateSignLivePreview();
  updatePrivacyChipCopy();
  restoreFloatingChatSession();

  window.addEventListener("hashchange", syncFromLocationHash);
  Promise.all([syncCapabilities(), refreshCurrentUser()]).then(() => {
    syncFloatingChatCloudConsentVisibility();
    syncFromLocationHash();
  });
})();
