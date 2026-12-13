(() => {
  const DAYS_ID = ["Minggu", "Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu"];
  const MONTHS_ID = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"];

  function formatJakartaParts(date) {
    try {
      const formatter = new Intl.DateTimeFormat("en-US", {
        timeZone: "Asia/Jakarta",
        weekday: "short",
        year: "numeric",
        month: "numeric",
        day: "numeric",
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit",
        hour12: false,
      });
      const map = {};
      formatter.formatToParts(date).forEach((part) => {
        if (part.type !== "literal") map[part.type] = part.value;
      });
      const weekdayMap = { Sun: 0, Mon: 1, Tue: 2, Wed: 3, Thu: 4, Fri: 5, Sat: 6 };
      const dayName = DAYS_ID[weekdayMap[map.weekday] ?? date.getDay()];
      const monthName = MONTHS_ID[(Number(map.month) || 1) - 1];
      const hh = map.hour === "24" ? "00" : String(map.hour).padStart(2, "0");
      const mm = String(map.minute).padStart(2, "0");
      const ss = String(map.second).padStart(2, "0");
      return {
        dateLabel: `${dayName}, ${Number(map.day)} ${monthName} ${map.year}`,
        timeLabel: `${hh}:${mm}:${ss} WIB`,
      };
    } catch (_) {
      const dayName = DAYS_ID[date.getDay()];
      const monthName = MONTHS_ID[date.getMonth()];
      const hh = String(date.getHours()).padStart(2, "0");
      const mm = String(date.getMinutes()).padStart(2, "0");
      const ss = String(date.getSeconds()).padStart(2, "0");
      return {
        dateLabel: `${dayName}, ${date.getDate()} ${monthName} ${date.getFullYear()}`,
        timeLabel: `${hh}:${mm}:${ss} WIB`,
      };
    }
  }

  // 1. Jam Real-Time (tersinkronisasi dengan waktu server Asia/Jakarta)
  const clockNodes = [...document.querySelectorAll("[data-realtime-clock]")];
  let serverOffsetMs = 0;
  const seedNode = clockNodes.find((el) => el.dataset.serverTime);
  if (seedNode) {
    const parsed = Date.parse(seedNode.dataset.serverTime);
    if (!Number.isNaN(parsed)) {
      serverOffsetMs = parsed - Date.now();
    }
  }

  function updateClocks() {
    if (!clockNodes.length) return;
    const now = new Date(Date.now() + serverOffsetMs);
    const { dateLabel, timeLabel } = formatJakartaParts(now);
    clockNodes.forEach((node) => {
      const dateTarget = node.querySelector("[data-clock-date]");
      const timeTarget = node.querySelector("[data-clock-time]");
      if (dateTarget && timeTarget) {
        dateTarget.textContent = dateLabel;
        timeTarget.textContent = timeLabel;
      } else {
        node.textContent = `${dateLabel} · ${timeLabel}`;
      }
    });
  }

  if (clockNodes.length) {
    updateClocks();
    window.setInterval(updateClocks, 1000);
  }

  // 2. Photo Lightbox Viewer (tampilkan foto tanpa unduhan)
  function ensureLightbox() {
    let modal = document.getElementById("photo-lightbox");
    if (modal) return modal;
    modal = document.createElement("div");
    modal.id = "photo-lightbox";
    modal.className = "photo-lightbox";
    modal.hidden = true;
    modal.setAttribute("role", "dialog");
    modal.setAttribute("aria-modal", "true");
    modal.setAttribute("aria-labelledby", "photo-lightbox-title");

    const dialog = document.createElement("div");
    dialog.className = "photo-lightbox-dialog";

    const header = document.createElement("div");
    header.className = "photo-lightbox-head";

    const title = document.createElement("strong");
    title.id = "photo-lightbox-title";
    title.textContent = "Pratinjau Foto";

    const closeBtn = document.createElement("button");
    closeBtn.type = "button";
    closeBtn.className = "photo-lightbox-close";
    closeBtn.setAttribute("aria-label", "Tutup pratinjau foto");
    closeBtn.textContent = "✕ Tutup";

    const stage = document.createElement("div");
    stage.className = "photo-lightbox-stage";

    const img = document.createElement("img");
    img.id = "photo-lightbox-img";
    img.alt = "Pratinjau foto barang";

    const note = document.createElement("p");
    note.className = "photo-lightbox-note";
    note.textContent = "Foto ditampilkan langsung di aplikasi tanpa perlu mengunduh berkas.";

    header.append(title, closeBtn);
    stage.append(img);
    dialog.append(header, stage, note);
    modal.append(dialog);
    document.body.append(modal);

    const close = () => {
      modal.hidden = true;
      img.removeAttribute("src");
      document.body.classList.remove("lightbox-open");
    };

    closeBtn.addEventListener("click", close);
    modal.addEventListener("click", (event) => {
      if (event.target === modal) close();
    });
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && !modal.hidden) close();
    });

    return modal;
  }

  document.addEventListener("click", (event) => {
    const trigger = event.target.closest("[data-photo-viewer]");
    if (!trigger) return;
    event.preventDefault();
    const src = trigger.dataset.photoSrc || trigger.getAttribute("href");
    if (!src) return;
    const modal = ensureLightbox();
    const img = modal.querySelector("#photo-lightbox-img");
    const title = modal.querySelector("#photo-lightbox-title");
    title.textContent = trigger.dataset.photoTitle || "Foto Barang";
    img.src = src;
    img.alt = title.textContent;
    modal.hidden = false;
    document.body.classList.add("lightbox-open");
    modal.querySelector(".photo-lightbox-close")?.focus();
  });

  // 3. Helper aman membuat elemen teks
  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function applyStatusBadge(badge, status, label) {
    if (!badge) return;
    const classes = [...badge.classList].filter((c) => !c.startsWith("status-"));
    badge.className = [...classes, `status-${status}`].join(" ");
    badge.textContent = label;
  }

  // 4. Real-Time Procedure Timeline Polling (halaman detail laporan / pencocokan)
  const timelineRoot = document.querySelector("[data-realtime-timeline]");
  if (timelineRoot) {
    const url = timelineRoot.dataset.timelineUrl;
    const statusBadges = [...timelineRoot.querySelectorAll("[data-timeline-status]")];
    const progressFill = timelineRoot.querySelector("[data-timeline-progress]");
    const progressText = timelineRoot.querySelector("[data-timeline-progress-text]");
    const stepsList = timelineRoot.querySelector("[data-timeline-steps]");
    const eventsList = timelineRoot.querySelector("[data-timeline-events]");
    const eventCountBadge = timelineRoot.querySelector("[data-timeline-event-count]");
    const guidanceBox = timelineRoot.querySelector("[data-timeline-guidance]");
    const syncLabel = timelineRoot.querySelector("[data-timeline-sync]");
    const refreshBtn = timelineRoot.querySelector("[data-timeline-refresh]");
    let lastSignature = timelineRoot.dataset.initialSignature || "";

    function renderTimeline(data) {
      statusBadges.forEach((badge) => applyStatusBadge(badge, data.status, data.status_display));

      if (progressFill) {
        progressFill.style.width = `${data.progress_percent}%`;
      }
      if (progressText) {
        progressText.textContent = `Tahap ${data.current_step_index} dari 4 · ${data.progress_percent}%`;
      }

      if (guidanceBox && data.panduan) {
        guidanceBox.replaceChildren();
        const badge = el("span", "guidance-kicker", "PANDUAN SAAT INI");
        const title = el("strong", "", data.panduan.judul);
        const msg = el("p", "", data.panduan.pesan);
        guidanceBox.append(badge, title, msg);
        if (data.panduan.aksi_url && data.panduan.aksi_label) {
          const link = el("a", "workspace-button guidance-cta", data.panduan.aksi_label);
          link.href = data.panduan.aksi_url;
          guidanceBox.append(link);
        }
      }

      if (stepsList && Array.isArray(data.steps)) {
        stepsList.replaceChildren();
        data.steps.forEach((step) => {
          const li = el("li", `procedure-step is-${step.state}`);
          const num = el("span", "procedure-step-num", step.state === "done" ? "✓" : String(step.nomor));
          num.setAttribute("aria-hidden", "true");
          const body = el("div", "procedure-step-body");
          const head = el("div", "procedure-step-head");
          head.append(el("strong", "", step.judul), el("time", "", step.waktu_label));
          body.append(head, el("p", "", step.detail));
          li.append(num, body);
          stepsList.append(li);
        });
      }

      if (eventCountBadge && Array.isArray(data.events)) {
        eventCountBadge.textContent = `${data.events.length} aktivitas`;
      }

      if (eventsList && Array.isArray(data.events)) {
        eventsList.replaceChildren();
        data.events.forEach((ev, index) => {
          const li = el("li", `timeline-feed-item${index === 0 ? " is-latest" : ""}`);
          const dot = el("span", "timeline-feed-dot");
          dot.setAttribute("aria-hidden", "true");
          const content = el("div", "timeline-feed-content");
          const top = el("div", "timeline-feed-top");
          top.append(el("strong", "", ev.judul), el("span", "timeline-feed-rel", ev.relatif_label));
          content.append(top);
          if (ev.keterangan) {
            content.append(el("p", "", ev.keterangan));
          }
          const meta = el("small", "timeline-feed-meta", `${ev.waktu_label} · ${ev.aktor_nama} (${ev.aktor_peran})`);
          content.append(meta);
          li.append(dot, content);
          eventsList.append(li);
        });
      }

      if (syncLabel) {
        const { timeLabel } = formatJakartaParts(new Date(Date.now() + serverOffsetMs));
        syncLabel.textContent = `Live · Terakhir sinkron ${timeLabel}`;
      }

      const nextSignature = `${data.status}|${data.event_count}|${data.claim_summary?.status || ""}`;
      if (lastSignature && lastSignature !== nextSignature) {
        const liveNotice = timelineRoot.querySelector("[data-timeline-notice]");
        if (liveNotice) {
          liveNotice.hidden = false;
          liveNotice.textContent = `Pembaruan real-time diterima: status sekarang ${data.status_display}.`;
        }
      }
      lastSignature = nextSignature;
    }

    async function pollTimeline() {
      if (!url) return;
      try {
        const res = await fetch(url, {
          credentials: "same-origin",
          headers: { "X-Requested-With": "XMLHttpRequest" },
          cache: "no-store",
        });
        if (!res.ok) return;
        const data = await res.json();
        renderTimeline(data);
      } catch (_) {
        if (syncLabel) syncLabel.textContent = "Menunggu koneksi...";
      }
    }

    if (refreshBtn) {
      refreshBtn.addEventListener("click", () => pollTimeline());
    }
    window.setInterval(() => {
      if (!document.hidden) pollTimeline();
    }, 5000);
    document.addEventListener("visibilitychange", () => {
      if (!document.hidden) pollTimeline();
    });
  }

  // 5. Real-Time Dashboard Sync (Dasbor Mahasiswa & Dasbor Security)
  const dashboardRoot = document.querySelector("[data-realtime-dashboard]");
  if (dashboardRoot) {
    const url = dashboardRoot.dataset.dashboardUrl;
    const syncLabel = dashboardRoot.querySelector("[data-dashboard-sync]");
    const refreshBtn = dashboardRoot.querySelector("[data-dashboard-refresh]");
    const alertBanner = dashboardRoot.querySelector("[data-dashboard-live-alert]");
    let prevFingerprint = "";

    function updateStudentDashboard(data) {
      const activeCount = dashboardRoot.querySelector("[data-active-count]");
      if (activeCount) activeCount.textContent = String(data.laporan_aktif);

      const fingerprintParts = [];
      (data.laporan || []).forEach((item) => {
        fingerprintParts.push(`${item.id}:${item.status}:${item.latest_event?.id || ""}`);
        const card = dashboardRoot.querySelector(`[data-report-id="${item.id}"]`);
        if (!card) return;
        const badge = card.querySelector("[data-report-status]");
        applyStatusBadge(badge, item.status, item.status_display);

        const miniFill = card.querySelector("[data-mini-progress]");
        if (miniFill) miniFill.style.width = `${item.progress_percent}%`;

        const miniSteps = card.querySelector("[data-mini-steps]");
        if (miniSteps && Array.isArray(item.steps)) {
          miniSteps.replaceChildren();
          item.steps.forEach((step) => {
            const chip = el("span", `mini-step is-${step.state}`);
            chip.append(el("i", "", step.state === "done" ? "✓" : String(step.nomor)), document.createTextNode(` ${step.judul}`));
            miniSteps.append(chip);
          });
        }

        const guidanceText = card.querySelector("[data-report-guidance]");
        if (guidanceText && item.panduan) {
          guidanceText.textContent = `${item.panduan.judul}: ${item.panduan.pesan}`;
        }

        const latestTime = card.querySelector("[data-report-latest-time]");
        if (latestTime && item.latest_event) {
          latestTime.textContent = `Pembaruan terakhir: ${item.latest_event.relatif_label} (${item.latest_event.waktu_label})`;
        }
      });

      const nextFingerprint = fingerprintParts.join("|");
      if (prevFingerprint && prevFingerprint !== nextFingerprint && alertBanner) {
        alertBanner.hidden = false;
      }
      prevFingerprint = nextFingerprint;
    }

    function updateSecurityDashboard(data) {
      const metrics = data.metrics || {};
      const nextFingerprint = JSON.stringify(metrics);
      Object.entries(metrics).forEach(([key, val]) => {
        dashboardRoot.querySelectorAll(`[data-metric="${key}"]`).forEach((node) => {
          node.textContent = String(val);
        });
      });
      if (prevFingerprint && prevFingerprint !== nextFingerprint && alertBanner) {
        alertBanner.hidden = false;
      }
      prevFingerprint = nextFingerprint;
    }

    async function pollDashboard() {
      if (!url) return;
      try {
        const res = await fetch(url, {
          credentials: "same-origin",
          headers: { "X-Requested-With": "XMLHttpRequest" },
          cache: "no-store",
        });
        if (!res.ok) return;
        const data = await res.json();
        if (data.role === "mahasiswa") updateStudentDashboard(data);
        else if (data.role === "security") updateSecurityDashboard(data);
        if (syncLabel) {
          const { timeLabel } = formatJakartaParts(new Date(Date.now() + serverOffsetMs));
          syncLabel.textContent = `Live · Terakhir sinkron ${timeLabel}`;
        }
      } catch (_) {
        if (syncLabel) syncLabel.textContent = "Menunggu koneksi...";
      }
    }

    if (refreshBtn) {
      refreshBtn.addEventListener("click", () => pollDashboard());
    }
    window.setInterval(() => {
      if (!document.hidden) pollDashboard();
    }, 6000);
    document.addEventListener("visibilitychange", () => {
      if (!document.hidden) pollDashboard();
    });
  }
})();
