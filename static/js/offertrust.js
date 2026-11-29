document.addEventListener("DOMContentLoaded", () => {

  // ============================================================
  // TOAST NOTIFICATION SYSTEM
  // Usage: OT.toast("Title", "Message", "success" | "error" | "info" | "warning")
  // ============================================================
  const OT = window.OT = {};

  (function initToasts() {
    const container = document.createElement("div");
    container.className = "ot-toast-container";
    container.setAttribute("role", "status");
    container.setAttribute("aria-live", "polite");
    document.body.appendChild(container);

    const ICONS = {
      success: "bi-check-circle-fill",
      error:   "bi-x-circle-fill",
      warning: "bi-exclamation-triangle-fill",
      info:    "bi-info-circle-fill",
    };

    OT.toast = function(title, message, type, duration) {
      type = type || "info";
      duration = (duration === undefined) ? 4000 : duration;
      const toast = document.createElement("div");
      toast.className = "ot-toast ot-toast-" + type;
      toast.innerHTML =
        '<span class="ot-toast-icon"><i class="bi ' + (ICONS[type] || ICONS.info) + '"></i></span>' +
        '<div class="ot-toast-body">' +
          '<div class="ot-toast-title">' + title + '</div>' +
          (message ? '<div class="ot-toast-message">' + message + '</div>' : '') +
        '</div>' +
        '<button class="ot-toast-dismiss" aria-label="Dismiss notification"><i class="bi bi-x"></i></button>';
      container.appendChild(toast);

      function dismiss() {
        toast.classList.add("is-hiding");
        toast.addEventListener("animationend", function() { toast.remove(); }, { once: true });
      }
      toast.querySelector(".ot-toast-dismiss").addEventListener("click", dismiss);
      if (duration > 0) setTimeout(dismiss, duration);
    };
  })();

  // ============================================================
  // SMOOTH REVEAL ANIMATION (IntersectionObserver)
  // ============================================================
  if ("IntersectionObserver" in window && !window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
    document.querySelectorAll(".ot-card, .ot-kpi-card").forEach(function(element) {
      element.classList.add("ot-reveal");
    });
    var revealObserver = new IntersectionObserver(function(entries, observer) {
      entries.forEach(function(entry) {
        if (entry.isIntersecting) {
          entry.target.classList.add("is-visible");
          observer.unobserve(entry.target);
        }
      });
    }, { threshold: 0.08 });
    document.querySelectorAll(".ot-reveal").forEach(function(element) {
      revealObserver.observe(element);
    });
  }

  // ============================================================
  // OFFER TABLE SEARCH + FILTER
  // BUG FIX: data-search/data-status must be on <tbody> rows, not <thead>
  // ============================================================
  var offerSearch = document.getElementById("offerTableSearch");
  var statusFilter = document.getElementById("offerStatusFilter");
  var offerTable = document.getElementById("candidateOffersTable");

  if (offerSearch && statusFilter && offerTable) {
    var filterOffers = function() {
      var query = offerSearch.value.trim().toLowerCase();
      var status = statusFilter.value;
      var visible = 0;
      offerTable.querySelectorAll("tbody tr[data-search]").forEach(function(row) {
        var matchesQuery = !query || row.dataset.search.toLowerCase().includes(query);
        var matchesStatus = !status || row.dataset.status === status;
        row.hidden = !(matchesQuery && matchesStatus);
        if (!row.hidden) visible += 1;
      });
      var emptyRow = offerTable.querySelector("tbody tr:not([data-search])");
      if (emptyRow) emptyRow.hidden = visible !== 0;
    };
    offerSearch.addEventListener("input", filterOffers);
    statusFilter.addEventListener("change", filterOffers);
  }

  // ============================================================
  // BACK-TO-TOP BUTTON
  // ============================================================
  var backToTop = document.getElementById("backToTop");
  if (backToTop) {
    var updateBackToTop = function() {
      backToTop.classList.toggle("is-visible", window.scrollY > 500);
    };
    window.addEventListener("scroll", updateBackToTop, { passive: true });
    backToTop.addEventListener("click", function() {
      window.scrollTo({ top: 0, behavior: "smooth" });
    });
    updateBackToTop();
  }

  // ============================================================
  // PASSPORT QR SCANNER (native browser BarcodeDetector)
  // ============================================================
  var scannerStart = document.getElementById("startPassportScanner");
  var scannerStop = document.getElementById("stopPassportScanner");
  var scannerPanel = document.getElementById("passportScanner");
  var scannerVideo = document.getElementById("passportScannerVideo");
  var scannerStatus = document.getElementById("passportScannerStatus");
  var passportQuery = document.getElementById("passportQuery");
  var qrImageInput = document.getElementById("passportQrImage");
  var scannerStream = null;
  var scannerFrame = null;
  var scannerActive = false;
  var scannerDetecting = false;

  function stopPassportScanner() {
    scannerActive = false;
    if (scannerFrame !== null) window.cancelAnimationFrame(scannerFrame);
    scannerFrame = null;
    if (scannerStream) {
      scannerStream.getTracks().forEach(function(track) { track.stop(); });
      scannerStream = null;
    }
    if (scannerVideo) scannerVideo.srcObject = null;
    if (scannerPanel) scannerPanel.hidden = true;
  }

  function passportValueFromQr(value) {
    var raw = String(value || "").trim();
    if (/^[A-Za-z0-9_-]{8,}$/.test(raw)) return raw;
    try {
      var parsed = new URL(raw, window.location.origin);
      var pathMatch = parsed.pathname.match(/\/verify\/([A-Za-z0-9_-]+)\/?$/);
      if (pathMatch) return pathMatch[1];
      var queryValue = parsed.searchParams.get("q");
      if (queryValue && /^[A-Za-z0-9_-]{8,}$/.test(queryValue)) return queryValue;
    } catch (error) {
      return "";
    }
    return "";
  }

  function verifyScannedPassportValue(value) {
    var scannedValue = passportValueFromQr(value);
    if (!scannedValue) {
      scannerStatus.textContent = "This QR code does not contain a recognized Offer Trust Passport link or token.";
      scannerStatus.className = "small mt-2 text-danger";
      return false;
    }

    stopPassportScanner();
    passportQuery.value = scannedValue;
    scannerStatus.textContent = "Passport QR scanned. Checking the official verification record…";
    scannerStatus.className = "small mt-2 text-success";
    var verifyForm = document.getElementById("passportVerifyForm");
    if (typeof verifyForm.requestSubmit === "function") {
      verifyForm.requestSubmit();
    } else {
      verifyForm.submit();
    }
    return true;
  }

  if (qrImageInput && scannerStatus) {
    qrImageInput.addEventListener("change", async function() {
      var image = qrImageInput.files && qrImageInput.files[0];
      if (!image) return;
      if (!image.type.startsWith("image/")) {
        scannerStatus.textContent = "Choose an image containing the Digital Offer Passport QR code.";
        scannerStatus.className = "small mt-2 text-danger";
        return;
      }
      if (!("BarcodeDetector" in window)) {
        scannerStatus.textContent = "QR image scanning is not supported by this browser. Enter the Passport ID or token above instead.";
        scannerStatus.className = "small mt-2 text-warning";
        qrImageInput.value = "";
        return;
      }
      try {
        var imageDetector = new window.BarcodeDetector({ formats: ["qr_code"] });
        var bitmap = await createImageBitmap(image);
        try {
          var imageCodes = await imageDetector.detect(bitmap);
          if (!imageCodes.length || !imageCodes[0].rawValue) {
            scannerStatus.textContent = "No QR code was found in that image. Try a clearer image or enter the Passport ID manually.";
            scannerStatus.className = "small mt-2 text-warning";
            return;
          }
          verifyScannedPassportValue(imageCodes[0].rawValue);
        } finally {
          bitmap.close();
        }
      } catch (error) {
        scannerStatus.textContent = "Could not read the QR image. Try a clearer image or enter the Passport ID manually.";
        scannerStatus.className = "small mt-2 text-warning";
      } finally {
        qrImageInput.value = "";
      }
    });
  }

  if (scannerStart && scannerPanel && scannerVideo && scannerStatus && passportQuery) {
    scannerStart.addEventListener("click", async function() {
      if (!("BarcodeDetector" in window)) {
        scannerStatus.textContent = "QR scanning is not supported by this browser. Enter the Passport ID or token above instead.";
        scannerStatus.className = "small mt-2 text-warning";
        return;
      }
      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        scannerStatus.textContent = "Camera access is unavailable. Use a secure browser context or enter the Passport ID manually.";
        scannerStatus.className = "small mt-2 text-warning";
        return;
      }

      try {
        var supportedFormats = await window.BarcodeDetector.getSupportedFormats();
        if (supportedFormats.indexOf("qr_code") === -1) {
          scannerStatus.textContent = "QR decoding is not supported by this browser. Enter the Passport ID or token above instead.";
          scannerStatus.className = "small mt-2 text-warning";
          return;
        }
        var detector = new window.BarcodeDetector({ formats: ["qr_code"] });
        scannerStream = await navigator.mediaDevices.getUserMedia({
          audio: false,
          video: { facingMode: { ideal: "environment" } },
        });
        scannerVideo.srcObject = scannerStream;
        scannerPanel.hidden = false;
        scannerStatus.textContent = "Camera is active. Point it at a Digital Offer Passport QR code.";
        scannerStatus.className = "small mt-2 text-primary";
        scannerActive = true;
        await scannerVideo.play();

        var scanFrame = async function() {
          if (!scannerActive || scannerDetecting) return;
          scannerDetecting = true;
          try {
            var codes = await detector.detect(scannerVideo);
            if (codes.length && codes[0].rawValue) {
              if (verifyScannedPassportValue(codes[0].rawValue)) return;
            }
          } catch (error) {
            scannerStatus.textContent = "Could not read the QR code. Adjust the camera and try again.";
            scannerStatus.className = "small mt-2 text-warning";
          } finally {
            scannerDetecting = false;
          }
          if (scannerActive) scannerFrame = window.requestAnimationFrame(scanFrame);
        };
        scannerFrame = window.requestAnimationFrame(scanFrame);
      } catch (error) {
        stopPassportScanner();
        var reason = error && error.name === "NotAllowedError"
          ? "Camera permission was denied. Allow camera access or enter the Passport ID manually."
          : "The camera could not be started. Check browser permissions or enter the Passport ID manually.";
        scannerStatus.textContent = reason;
        scannerStatus.className = "small mt-2 text-danger";
      }
    });

    if (scannerStop) scannerStop.addEventListener("click", function() {
      stopPassportScanner();
      scannerStatus.textContent = "Camera stopped.";
      scannerStatus.className = "small mt-2 text-muted";
    });
    document.addEventListener("visibilitychange", function() {
      if (document.hidden && scannerActive) {
        stopPassportScanner();
        scannerStatus.textContent = "Camera stopped while the page is hidden.";
        scannerStatus.className = "small mt-2 text-muted";
      }
    });
    window.addEventListener("pagehide", stopPassportScanner);
  }

  // ============================================================
  // FLOATING OFFER TRUST ASSISTANT CHATBOX
  // Improvements:
  //   - Renders quick_replies from API as clickable chips
  //   - Shows loading spinner on submit button
  //   - Shows unread badge when panel is closed and bot replies
  //   - Timestamps on messages
  //   - Basic markdown bold rendering (**text**)
  //   - Clipboard fallback for older browsers
  // ============================================================
  var chat = document.getElementById("offerTrustChat");
  var chatLauncher = document.getElementById("chatLauncher");
  var chatPanel = document.getElementById("chatPanel");
  var chatClose = document.getElementById("chatClose");
  var chatForm = document.getElementById("chatForm");
  var chatInput = document.getElementById("chatInput");
  var chatMessages = document.getElementById("chatMessages");
  var chatSuggestions = document.getElementById("chatSuggestions");
  var submitBtn = chatForm ? chatForm.querySelector("button[type='submit']") : null;
  var chatMic = document.getElementById("chatMic");
  var chatVoiceToggle = document.getElementById("chatVoiceToggle");
  var chatVoiceStatus = document.getElementById("chatVoiceStatus");
  var voiceOutputEnabled = false;
  var speechRecognition = null;
  var speechRecognitionActive = false;
  var RecognitionConstructor = window.SpeechRecognition || window.webkitSpeechRecognition;

  function setVoiceStatus(message, visible) {
    if (!chatVoiceStatus) return;
    chatVoiceStatus.textContent = message;
    chatVoiceStatus.hidden = !visible;
  }

  function speakAssistantReply(text) {
    if (!voiceOutputEnabled || !("speechSynthesis" in window) || !text || !chatPanel || chatPanel.hidden) return;
    window.speechSynthesis.cancel();
    var utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = "en-IN";
    window.speechSynthesis.speak(utterance);
  }

  if (chatMic) {
    if (!RecognitionConstructor) {
      chatMic.disabled = true;
      chatMic.title = "Voice input is not supported by this browser.";
      chatMic.setAttribute("aria-label", "Voice input is not supported");
    } else {
      speechRecognition = new RecognitionConstructor();
      speechRecognition.lang = "en-IN";
      speechRecognition.continuous = false;
      speechRecognition.interimResults = false;
      speechRecognition.onstart = function() {
        speechRecognitionActive = true;
        chatMic.classList.add("is-listening");
        chatMic.setAttribute("aria-label", "Stop voice input");
        chatMic.title = "Listening — click to stop";
        setVoiceStatus("Listening for one message. Your browser's speech service transcribes audio; Offer Trust does not save it.", true);
      };
      speechRecognition.onresult = function(event) {
        var transcript = event.results && event.results[0] && event.results[0][0]
          ? event.results[0][0].transcript.trim()
          : "";
        if (transcript && chatPanel && !chatPanel.hidden && chatInput && !chatInput.disabled) {
          chatInput.value = transcript;
          chatForm.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
        }
      };
      speechRecognition.onerror = function(event) {
        var message = event.error === "not-allowed"
          ? "Microphone permission was denied. Allow access in browser settings to use voice input."
          : event.error === "no-speech"
            ? "No speech detected. Click the microphone and try again."
            : "Voice input could not start. You can type your message instead.";
        setVoiceStatus(message, true);
      };
      speechRecognition.onend = function() {
        speechRecognitionActive = false;
        chatMic.classList.remove("is-listening");
        chatMic.setAttribute("aria-label", "Start voice input");
        chatMic.title = "Start voice input";
      };
      chatMic.addEventListener("click", function() {
        if (speechRecognitionActive) {
          speechRecognition.stop();
          setVoiceStatus("Voice input stopped.", true);
        } else if (window.isSecureContext) {
          try {
            speechRecognition.start();
          } catch (error) {
            setVoiceStatus("Voice input is already starting. Please wait a moment.", true);
          }
        } else {
          setVoiceStatus("Voice input requires HTTPS or localhost.", true);
        }
      });
    }
  }

  if (chatVoiceToggle) {
    if (!("speechSynthesis" in window) || typeof window.SpeechSynthesisUtterance !== "function") {
      chatVoiceToggle.disabled = true;
      chatVoiceToggle.title = "Spoken replies are not supported by this browser.";
      chatVoiceToggle.setAttribute("aria-label", "Spoken replies are not supported");
    } else {
      chatVoiceToggle.addEventListener("click", function() {
        voiceOutputEnabled = !voiceOutputEnabled;
        chatVoiceToggle.setAttribute("aria-pressed", String(voiceOutputEnabled));
        chatVoiceToggle.setAttribute(
          "aria-label",
          voiceOutputEnabled ? "Turn spoken replies off" : "Turn spoken replies on"
        );
        chatVoiceToggle.title = voiceOutputEnabled ? "Turn spoken replies off" : "Turn spoken replies on";
        chatVoiceToggle.innerHTML = voiceOutputEnabled
          ? '<i class="bi bi-volume-up-fill"></i>'
          : '<i class="bi bi-volume-mute-fill"></i>';
        if (!voiceOutputEnabled) window.speechSynthesis.cancel();
        setVoiceStatus(voiceOutputEnabled ? "Spoken replies are on." : "Spoken replies are off.", true);
      });
    }
  }

  // Unread count management
  var unreadCount = 0;
  var unreadBadge = null;

  if (chat && chatLauncher) {
    // Create and inject unread badge into launcher
    unreadBadge = document.createElement("span");
    unreadBadge.className = "ot-chat-unread";
    unreadBadge.setAttribute("aria-label", "unread messages");
    chatLauncher.style.position = "relative";
    chatLauncher.appendChild(unreadBadge);
  }

  function updateUnread(n) {
    if (!unreadBadge) return;
    unreadCount = n;
    unreadBadge.textContent = n > 9 ? "9+" : String(n);
    unreadBadge.classList.toggle("has-unread", n > 0);
  }

  function isChatOpen() {
    return chatPanel && !chatPanel.hidden;
  }

  if (chat && chatLauncher && chatPanel && chatForm && chatInput && chatMessages && submitBtn) {

    function setChatOpen(open) {
      chatPanel.hidden = !open;
      chatLauncher.setAttribute("aria-expanded", String(open));
      chat.classList.toggle("is-open", open);
      if (open) {
        window.setTimeout(function() { chatInput.focus(); }, 120);
        updateUnread(0);
      } else {
        if (speechRecognitionActive && speechRecognition) speechRecognition.stop();
        if ("speechSynthesis" in window) window.speechSynthesis.cancel();
        setVoiceStatus("", false);
        chatLauncher.focus();
      }
    }

    chatLauncher.addEventListener("click", function() { setChatOpen(true); });
    if (chatClose) {
      chatClose.addEventListener("click", function() { setChatOpen(false); });
    }
    document.addEventListener("keydown", function(event) {
      if (event.key === "Escape" && !chatPanel.hidden) setChatOpen(false);
    });

    function scrollChat() {
      requestAnimationFrame(function() {
        chatMessages.scrollTop = chatMessages.scrollHeight;
      });
    }

    function formatTime() {
      var now = new Date();
      return now.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
    }

    function appendTimestamp(label) {
      var ts = document.createElement("span");
      ts.className = "ot-chat-timestamp";
      ts.textContent = label || formatTime();
      chatMessages.appendChild(ts);
    }

    // Simple markdown renderer: **bold** and `code`
    function renderMarkdown(text) {
      // Escape HTML first
      var escaped = text
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;");
      // Bold: **text**
      escaped = escaped.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
      // Inline code: `text`
      escaped = escaped.replace(/`(.+?)`/g, "<code style='background:#f1f5f9;padding:1px 4px;border-radius:3px;font-size:0.82em;color:#0f172a'>$1</code>");
      return escaped;
    }

    function appendMessage(text, role, actions, quickReplies) {
      role = role || "bot";
      actions = actions || [];
      quickReplies = quickReplies || [];

      var row = document.createElement("div");
      row.className = "ot-chat-message ot-chat-message-" + role;

      var bubble = document.createElement("div");
      bubble.className = "ot-chat-bubble";

      // Use a <p> element for the main text so spans remain inline
      var content = document.createElement("p");
      content.style.cssText = "margin:0; white-space:pre-wrap; overflow-wrap:break-word; word-break:break-word;";
      content.innerHTML = renderMarkdown(text);
      bubble.appendChild(content);

      // Action links from API
      if (actions.length) {
        var actionRow = document.createElement("div");
        actionRow.className = "ot-chat-actions";
        actions.forEach(function(action) {
          if (!action.url || !action.label) return;
          var link = document.createElement("a");
          link.href = action.url;
          link.textContent = action.label;
          actionRow.appendChild(link);
        });
        bubble.appendChild(actionRow);
      }

      // Quick reply chips (from API quick_replies field)
      if (quickReplies.length && role === "bot") {
        var qrRow = document.createElement("div");
        qrRow.className = "ot-chat-quick-replies";
        quickReplies.forEach(function(qr) {
          var btn = document.createElement("button");
          btn.type = "button";
          btn.className = "ot-chat-quick-reply-btn";
          btn.textContent = qr;
          btn.addEventListener("click", function() {
            qrRow.remove();
            sendMessage(qr);
          });
          qrRow.appendChild(btn);
        });
        bubble.appendChild(qrRow);
      }

      row.appendChild(bubble);
      chatMessages.appendChild(row);
      scrollChat();

      // If panel closed, increment unread for bot messages
      if (role === "bot" && !isChatOpen()) {
        updateUnread(unreadCount + 1);
      }
    }

    function setLoading(loading) {
      chatInput.disabled = loading;
      submitBtn.disabled = loading;
      submitBtn.classList.toggle("is-loading", loading);
    }

    function sendMessage(message) {
      var cleaned = message.trim();
      if (!cleaned) return;

      appendTimestamp(formatTime());
      appendMessage(cleaned, "user");
      chatInput.value = "";
      setLoading(true);
      if (chatSuggestions) chatSuggestions.hidden = true;

      // Typing indicator
      var typingRow = document.createElement("div");
      typingRow.className = "ot-chat-message ot-chat-message-bot";
      typingRow.innerHTML = '<div class="ot-chat-bubble ot-chat-typing" aria-label="Assistant is typing"><i></i><i></i><i></i></div>';
      chatMessages.appendChild(typingRow);
      scrollChat();

      var csrfInput = chatForm.querySelector("[name='csrfmiddlewaretoken']");

      fetch(chat.dataset.chatApi, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": csrfInput ? csrfInput.value : "",
          "X-Requested-With": "XMLHttpRequest",
        },
        body: JSON.stringify({ message: cleaned }),
      })
      .then(function(response) {
        if (!response.ok) throw new Error("Server error " + response.status);
        return response.json();
      })
      .then(function(data) {
        typingRow.remove();
        var replyText = data.reply || "I could not process that request.";
        var actions = data.suggested_actions || data.actions || [];
        var quickReplies = data.quick_replies || [];
        appendMessage(replyText, "bot", actions, quickReplies);
        speakAssistantReply(replyText);
      })
      .catch(function() {
        typingRow.remove();
        appendMessage(
          "The assistant is temporarily unavailable. Please use the verification and dashboard links directly.",
          "bot",
          [
            { label: "Upload Offer", url: "/offers/upload/" },
            { label: "Verify Passport", url: "/verify/" },
          ]
        );
        OT.toast("Assistant Unavailable", "Chat service is temporarily down.", "warning", 5000);
      })
      .finally(function() {
        setLoading(false);
        if (!chatPanel.hidden && !speechRecognitionActive) chatInput.focus();
      });
    }

    chatForm.addEventListener("submit", function(event) {
      event.preventDefault();
      sendMessage(chatInput.value);
    });

    if (chatSuggestions) {
      chatSuggestions.addEventListener("click", function(event) {
        var button = event.target.closest("[data-chat-message]");
        if (button) sendMessage(button.dataset.chatMessage);
      });
    }

    // Enter to send, Shift+Enter for newline (future textarea)
    chatInput.addEventListener("keydown", function(e) {
      if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();
        chatForm.dispatchEvent(new Event("submit"));
      }
    });
  }

  // ============================================================
  // COPY-TO-CLIPBOARD with toast feedback
  // ============================================================
  document.querySelectorAll("[data-copy-text]").forEach(function(btn) {
    btn.addEventListener("click", function() {
      var value = btn.getAttribute("data-copy-text");
      if (!value) return;

      function onCopied() {
        var orig = btn.innerHTML;
        btn.innerHTML = '<i class="bi bi-check2"></i> Copied';
        OT.toast("Copied!", "Text copied to clipboard.", "success", 2000);
        setTimeout(function() { btn.innerHTML = orig; }, 1600);
      }

      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(value).then(onCopied).catch(function() {
          window.prompt("Copy this link:", value);
        });
      } else {
        // Fallback execCommand
        try {
          var ta = document.createElement("textarea");
          ta.value = value;
          ta.style.cssText = "position:fixed;opacity:0;top:0;left:0;";
          document.body.appendChild(ta);
          ta.select();
          document.execCommand("copy");
          ta.remove();
          onCopied();
        } catch (_) {
          window.prompt("Copy this link:", value);
        }
      }
    });
  });

  // ============================================================
  // PDF UPLOAD DROPZONE
  // ============================================================
  var dropzone = document.getElementById("offer-dropzone");
  var fileInput = document.getElementById("id_offer_pdf");
  var fileLabel = document.getElementById("selected-file-label");

  if (dropzone && fileInput) {
    ["dragenter", "dragover"].forEach(function(ev) {
      dropzone.addEventListener(ev, function(e) {
        e.preventDefault();
        dropzone.classList.add("dragover");
      });
    });
    ["dragleave", "drop"].forEach(function(ev) {
      dropzone.addEventListener(ev, function(e) {
        e.preventDefault();
        dropzone.classList.remove("dragover");
      });
    });
    dropzone.addEventListener("drop", function(e) {
      if (e.dataTransfer && e.dataTransfer.files.length > 0) {
        fileInput.files = e.dataTransfer.files;
        var name = e.dataTransfer.files[0].name;
        if (fileLabel) fileLabel.textContent = name;
        OT.toast("File Selected", name, "info", 3000);
      }
    });
    fileInput.addEventListener("change", function() {
      if (fileLabel && fileInput.files.length > 0) {
        fileLabel.textContent = fileInput.files[0].name;
      }
    });
  }

  // ============================================================
  // QUICK RISK PRE-CHECK ANALYZER (inline widget)
  // Calls the /api/v1/risk-precheck/ endpoint
  // ============================================================
  var quickRiskForm = document.getElementById("quickRiskForm");
  var quickRiskResult = document.getElementById("quickRiskResult");
  var quickRiskMeta = document.getElementById("quickRiskApiMeta");
  var quickRiskApiUrl = quickRiskMeta ? quickRiskMeta.dataset.url : null;

  if (quickRiskForm && quickRiskResult && quickRiskApiUrl) {
    quickRiskForm.addEventListener("submit", function(e) {
      e.preventDefault();
      var submitEl = quickRiskForm.querySelector("button[type='submit']");
      if (submitEl) { submitEl.disabled = true; submitEl.textContent = "Checking\u2026"; }

      var fd = new FormData(quickRiskForm);
      var payload = {
        recruiter_email: fd.get("recruiter_email") || "",
        company_name:    fd.get("company_name") || "",
        demands_fee:     fd.get("demands_fee") === "on",
        interview_mode:  fd.get("interview_mode") || "",
      };

      var csrfInput = quickRiskForm.querySelector("[name='csrfmiddlewaretoken']");

      fetch(quickRiskApiUrl, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": csrfInput ? csrfInput.value : "",
        },
        body: JSON.stringify(payload),
      })
      .then(function(res) {
        if (!res.ok) throw new Error("API error");
        return res.json();
      })
      .then(function(data) {
        var badgeMap = { danger: "bg-danger", warning: "bg-warning text-dark", success: "bg-success", info: "bg-info text-dark" };
        var cls = badgeMap[data.badge] || "bg-secondary";
        var meterCls = cls.split(" ")[0];

        var signalsHtml = "";
        (data.signals || []).forEach(function(s) {
          var sc = { danger: "border-danger bg-danger-subtle", warning: "border-warning bg-warning-subtle", success: "border-success bg-success-subtle", info: "border-info bg-info-subtle" }[s.severity] || "";
          signalsHtml +=
            '<div class="border rounded-3 p-2 mb-2 ' + sc + '">' +
              '<div class="fw-semibold small">' + s.label + ' <span class="badge bg-dark ms-1">+' + s.points + ' pts</span></div>' +
              '<div class="small text-muted">' + s.explanation + '</div>' +
            '</div>';
        });

        quickRiskResult.innerHTML =
          '<div class="ot-risk-result">' +
            '<div class="d-flex justify-content-between align-items-center mb-2">' +
              '<span class="fw-bold">Risk Score</span>' +
              '<span class="badge ' + cls + ' fs-6">' + data.risk_score + '/100 &mdash; ' + data.risk_band + '</span>' +
            '</div>' +
            '<div class="ot-risk-meter mb-3">' +
              '<div class="h-100 ' + meterCls + '" style="width:' + data.risk_score + '%"></div>' +
            '</div>' +
            '<div class="small fw-semibold mb-2">' + data.risk_band_label + '</div>' +
            signalsHtml +
            '<div class="alert alert-light border small mt-2 mb-0">' + data.recommendation + '</div>' +
          '</div>';
        quickRiskResult.hidden = false;
      })
      .catch(function() {
        OT.toast("Check Failed", "Could not perform risk pre-check. Try again.", "error");
      })
      .finally(function() {
        if (submitEl) { submitEl.disabled = false; submitEl.textContent = "Check Now"; }
      });
    });
  }

});
