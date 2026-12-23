document.addEventListener("DOMContentLoaded", () => {
  /* ========================================================================
     1. Theme Toggle (Dark Obsidian Hardware <-> Daylight Studio)
     ======================================================================== */
  const themeToggle = document.querySelector("[data-theme-toggle]");
  const themeLabel = document.querySelector("[data-theme-label]");
  const syncThemeLabel = () => {
    const current = document.documentElement.getAttribute("data-theme") || "dark";
    if (themeLabel) {
      themeLabel.textContent = current === "dark" ? "Daylight mode" : "Obsidian mode";
    }
  };
  syncThemeLabel();
  if (themeToggle) {
    themeToggle.addEventListener("click", () => {
      const current = document.documentElement.getAttribute("data-theme") || "dark";
      const next = current === "dark" ? "light" : "dark";
      document.documentElement.setAttribute("data-theme", next);
      try {
        localStorage.setItem("soundmask-theme", next);
      } catch (_err) {}
      syncThemeLabel();
    });
  }

  /* ========================================================================
     2. Responsive Sidebar Accordion
     ======================================================================== */
  const sidebarAccordion = document.querySelector("[data-sidebar-accordion]");
  if (sidebarAccordion) {
    const compactQuery = window.matchMedia("(max-width: 1120px)");
    let wasCompact = compactQuery.matches;
    const syncAccordion = () => {
      const isCompact = compactQuery.matches;
      if (isCompact) {
        if (!sidebarAccordion.hasAttribute("data-ready") || !wasCompact) {
          sidebarAccordion.open = false;
        }
      } else {
        sidebarAccordion.open = true;
      }
      sidebarAccordion.setAttribute("data-ready", "true");
      sidebarAccordion.setAttribute("data-mobile", isCompact ? "true" : "false");
      wasCompact = isCompact;
    };
    const onResize = () => window.requestAnimationFrame(syncAccordion);
    syncAccordion();
    if (typeof compactQuery.addEventListener === "function") {
      compactQuery.addEventListener("change", onResize);
    } else if (typeof compactQuery.addListener === "function") {
      compactQuery.addListener(onResize);
    }
    window.addEventListener("resize", onResize);
  }

  /* ========================================================================
     3. Gentle Confirmation Prompts
     ======================================================================== */
  document.querySelectorAll("form[data-confirm]").forEach((form) => {
    form.addEventListener("submit", (event) => {
      const message = form.dataset.confirm || "Are you sure?";
      if (!window.confirm(message)) {
        event.preventDefault();
      }
    });
  });

  document.querySelectorAll("[data-autofocus]").forEach((el) => el.focus());

  /* ========================================================================
     4. Live Sidebar & Dashboard Status Sync + Clock / Countdown
     ======================================================================== */
  const sidebarChip = document.querySelector("[data-sidebar-status]");
  const sidebarChipText = document.querySelector("[data-sidebar-status-text]");
  const dashboardRoot = document.querySelector("[data-dashboard-root]");

  const deriveVisualState = (payload) => {
    if (payload.state === "error") {
      return { key: "error", badge: "Attention needed", title: "Attention needed", sidebar: "Audio error" };
    }
    if (payload.muted) {
      return {
        key: "muted",
        badge: "Session muted",
        title: "Muted",
        sidebar: payload.mute_until_label ? `Muted until ${payload.mute_until_label}` : "Muted",
      };
    }
    if (payload.state === "playing" && payload.manual_active) {
      return { key: "manual", badge: "Manual override", title: "Playing now", sidebar: "Manual play" };
    }
    if (payload.state === "playing") {
      return { key: "playing", badge: "Live session", title: "Playing now", sidebar: "Masking active" };
    }
    return { key: "idle", badge: "Standing by", title: "Idle, ready", sidebar: "Standing by" };
  };

  const applyStatusPayload = (payload) => {
    const visual = deriveVisualState(payload);
    if (sidebarChip && sidebarChipText) {
      sidebarChip.setAttribute("data-state", visual.key);
      sidebarChipText.textContent = visual.sidebar;
    }
    if (!dashboardRoot) {
      return;
    }
    if (payload.accent_color) {
      dashboardRoot.style.setProperty("--state-accent", payload.accent_color);
    }
    const panel = dashboardRoot.querySelector("[data-console-panel]");
    if (panel) {
      panel.setAttribute("data-state", visual.key);
      panel.setAttribute("data-playing", payload.state === "playing" ? "true" : "false");
      panel.setAttribute("data-muted", payload.muted ? "true" : "false");
    }
    const badgeText = dashboardRoot.querySelector("[data-console-badge-text]");
    if (badgeText) badgeText.textContent = visual.badge;
    const titleEl = dashboardRoot.querySelector("[data-console-title]");
    if (titleEl) titleEl.textContent = visual.title;
    const mixEl = dashboardRoot.querySelector("[data-console-mix]");
    if (mixEl && payload.active_sound) mixEl.textContent = payload.active_sound;

    const countdownEl = dashboardRoot.querySelector("[data-next-play-countdown]");
    if (countdownEl) {
      countdownEl.dataset.targetIso = payload.next_block_iso || "";
      countdownEl.dataset.activeEndIso = payload.active_block_end_iso || "";
    }
    const nextLabelEl = dashboardRoot.querySelector("[data-next-play-label]");
    if (nextLabelEl) {
      if (payload.next_block_label) {
        nextLabelEl.textContent = payload.next_block_label;
      } else if (payload.active_block_end_iso) {
        nextLabelEl.textContent = "In session now";
      } else {
        nextLabelEl.textContent = "Clear schedule";
      }
    }
  };

  const formatDuration = (ms) => {
    const totalMinutes = Math.max(0, Math.round(ms / 60000));
    if (totalMinutes < 1) return "Less than a minute";
    if (totalMinutes < 60) return `${totalMinutes} min`;
    const hours = Math.floor(totalMinutes / 60);
    const mins = totalMinutes % 60;
    return mins ? `${hours}h ${mins}m` : `${hours}h`;
  };

  const countdownNode = document.querySelector("[data-next-play-countdown]");
  const updateCountdown = () => {
    if (!countdownNode) return;
    const now = Date.now();
    const activeEndIso = countdownNode.dataset.activeEndIso;
    const targetIso = countdownNode.dataset.targetIso;
    if (activeEndIso) {
      const endMs = Date.parse(activeEndIso);
      if (!Number.isNaN(endMs) && endMs > now) {
        countdownNode.textContent = `Current window ends in ${formatDuration(endMs - now)}`;
        return;
      }
    }
    if (targetIso) {
      const targetMs = Date.parse(targetIso);
      if (!Number.isNaN(targetMs) && targetMs > now) {
        countdownNode.textContent = `Starts in ${formatDuration(targetMs - now)}`;
        return;
      }
    }
  };
  updateCountdown();

  const pollStatus = async () => {
    try {
      const response = await fetch("/actions/status", {
        headers: { Accept: "application/json" },
      });
      if (!response.ok) return;
      const payload = await response.json();
      applyStatusPayload(payload);
      updateCountdown();
    } catch (_err) {}
  };

  if (sidebarChip) {
    pollStatus();
    if (dashboardRoot) {
      window.setInterval(pollStatus, 10000);
      window.setInterval(updateCountdown, 15000);
    }
  }

  /* ========================================================================
     5. Rotary Volume Dial + Precision Fader Controls
     ======================================================================== */
  document.querySelectorAll("[data-volume-form]").forEach((form) => {
    const slider = form.querySelector("[data-volume-slider]");
    const output = form.querySelector("[data-volume-output]");
    const zoneLabel = form.querySelector("[data-volume-zone]");
    const dial = form.querySelector("[data-rotary-dial]");
    const dialProgress = form.querySelector("[data-rotary-progress]");
    const dialPointer = form.querySelector("[data-rotary-pointer]");
    const dialTicks = form.querySelector("[data-rotary-ticks]");
    const boostArc = form.querySelector("[data-rotary-boost-zone]");

    if (!(slider instanceof HTMLInputElement) || !(output instanceof HTMLOutputElement)) {
      return;
    }

    const min = Number(slider.min || "0");
    const max = Number(slider.max || "150");
    const liveUpdates = form.dataset.volumeLive === "true";
    let submitTimer = null;
    let requestSeq = 0;

    // Build SVG radial tick marks once around the dial (mirroring the physical Volbox knob)
    if (dialTicks && dialTicks.childElementCount === 0) {
      const ns = "http://www.w3.org/2000/svg";
      const totalTicks = 25;
      for (let i = 0; i < totalTicks; i += 1) {
        const frac = i / (totalTicks - 1);
        const angleDeg = -135 + frac * 270;
        const rad = ((angleDeg - 90) * Math.PI) / 180;
        const isMajor = i % 4 === 0;
        const rInner = isMajor ? 89 : 91;
        const rOuter = isMajor ? 97 : 95;
        const line = document.createElementNS(ns, "line");
        line.setAttribute("x1", String(100 + rInner * Math.cos(rad)));
        line.setAttribute("y1", String(100 + rInner * Math.sin(rad)));
        line.setAttribute("x2", String(100 + rOuter * Math.cos(rad)));
        line.setAttribute("y2", String(100 + rOuter * Math.sin(rad)));
        line.setAttribute("stroke", frac > 100 / Math.max(1, max) ? "rgba(251,191,36,0.55)" : "rgba(148,179,219,0.34)");
        line.setAttribute("stroke-width", isMajor ? "2" : "1.2");
        line.setAttribute("stroke-linecap", "round");
        dialTicks.appendChild(line);
      }
    }

    let progressTotalLen = 0;
    if (dialProgress instanceof SVGPathElement && typeof dialProgress.getTotalLength === "function") {
      progressTotalLen = dialProgress.getTotalLength();
      dialProgress.style.strokeDasharray = `${progressTotalLen} ${progressTotalLen}`;
    }

    if (boostArc instanceof SVGPathElement && max > 100 && typeof boostArc.getTotalLength === "function") {
      const startAngle = -135 + (100 / max) * 270;
      const toXY = (deg) => {
        const rad = ((deg - 90) * Math.PI) / 180;
        return [100 + 80 * Math.cos(rad), 100 + 80 * Math.sin(rad)];
      };
      const [sx, sy] = toXY(startAngle);
      const [ex, ey] = toXY(135);
      boostArc.setAttribute("d", `M ${sx.toFixed(1)} ${sy.toFixed(1)} A 80 80 0 0 1 ${ex.toFixed(1)} ${ey.toFixed(1)}`);
    } else if (boostArc) {
      boostArc.style.display = "none";
    }

    const syncUI = () => {
      const value = Math.max(min, Math.min(max, Math.round(Number(slider.value || "0"))));
      const ratio = max <= min ? 0 : (value - min) / (max - min);
      const pct = Math.max(0, Math.min(100, ratio * 100));

      slider.value = String(value);
      slider.style.setProperty("--fill", `${pct}%`);
      slider.classList.toggle("boost-active", value > 100 && max > 100);
      output.textContent = `${value}%`;
      if (zoneLabel) {
        zoneLabel.textContent = value > 100 ? "Boost" : "Master";
      }

      if (dial) {
        dial.setAttribute("aria-valuenow", String(value));
      }
      if (dialProgress instanceof SVGPathElement && progressTotalLen > 0) {
        dialProgress.style.strokeDashoffset = String(progressTotalLen * (1 - ratio));
        dialProgress.style.stroke = value > 100 ? "var(--amber)" : "var(--state-accent)";
      }
      if (dialPointer instanceof HTMLElement) {
        const deg = -135 + ratio * 270;
        dialPointer.style.transform = `rotate(${deg}deg)`;
      }
    };

    const submitVolume = async () => {
      requestSeq += 1;
      const currentSeq = requestSeq;
      const payload = new URLSearchParams({ volume_percent: slider.value });
      try {
        const response = await fetch(form.action, {
          method: "POST",
          headers: {
            Accept: "application/json",
            "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8",
            "X-Requested-With": "XMLHttpRequest",
          },
          body: payload.toString(),
        });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const result = await response.json();
        if (currentSeq !== requestSeq) return;
        slider.value = String(result.volume_percent);
        syncUI();
      } catch (_err) {
        if (currentSeq !== requestSeq) return;
        form.submit();
      }
    };

    const scheduleLive = () => {
      if (!liveUpdates) return;
      if (submitTimer) window.clearTimeout(submitTimer);
      submitTimer = window.setTimeout(() => {
        submitTimer = null;
        submitVolume().catch(() => {});
      }, 120);
    };

    const flushSubmit = () => {
      if (submitTimer) {
        window.clearTimeout(submitTimer);
        submitTimer = null;
      }
      syncUI();
      submitVolume().catch(() => {});
    };

    slider.addEventListener("input", () => {
      syncUI();
      scheduleLive();
    });
    slider.addEventListener("change", flushSubmit);

    if (dial instanceof HTMLElement) {
      let dragging = false;
      let startY = 0;
      let startValue = Number(slider.value || "0");

      dial.addEventListener("pointerdown", (event) => {
        dragging = true;
        startY = event.clientY;
        startValue = Number(slider.value || "0");
        dial.setPointerCapture(event.pointerId);
        event.preventDefault();
      });
      dial.addEventListener("pointermove", (event) => {
        if (!dragging) return;
        const delta = Math.round((startY - event.clientY) * 0.75);
        slider.value = String(Math.max(min, Math.min(max, startValue + delta)));
        syncUI();
        scheduleLive();
      });
      const stopDrag = () => {
        if (!dragging) return;
        dragging = false;
        flushSubmit();
      };
      dial.addEventListener("pointerup", stopDrag);
      dial.addEventListener("pointercancel", stopDrag);
      dial.addEventListener("wheel", (event) => {
        event.preventDefault();
        const step = event.shiftKey ? 5 : 2;
        const delta = event.deltaY < 0 ? step : -step;
        slider.value = String(Math.max(min, Math.min(max, Number(slider.value || "0") + delta)));
        syncUI();
        scheduleLive();
      }, { passive: false });
      dial.addEventListener("keydown", (event) => {
        const step = event.shiftKey ? 5 : 1;
        let next = Number(slider.value || "0");
        if (event.key === "ArrowUp" || event.key === "ArrowRight") next += step;
        else if (event.key === "ArrowDown" || event.key === "ArrowLeft") next -= step;
        else if (event.key === "Home") next = min;
        else if (event.key === "End") next = max;
        else return;
        event.preventDefault();
        slider.value = String(Math.max(min, Math.min(max, next)));
        flushSubmit();
      });
    }

    syncUI();
  });

  /* ========================================================================
     6. Sounds Studio: Layer Faders, Preview Gain, Search/Filter & Sticky Bar
     ======================================================================== */
  const mixForm = document.querySelector("[data-mix-form]");
  const stickyBar = document.querySelector("[data-sticky-mix-bar]");
  const stickyCountEl = document.querySelector("[data-sticky-layer-count]");
  const selectedFilterCount = document.querySelector("[data-selected-count]");

  const readMixSignature = () => {
    if (!mixForm) return "";
    const entries = [];
    mixForm.querySelectorAll("[data-layer-card]").forEach((card) => {
      const toggle = card.querySelector("[data-layer-toggle]");
      const slider = card.querySelector("[data-layer-slider]");
      if (toggle instanceof HTMLInputElement && toggle.checked && slider instanceof HTMLInputElement) {
        entries.push(`${toggle.value}:${slider.value}`);
      }
    });
    return entries.sort().join("|");
  };

  const initialMixSignature = readMixSignature();
  const updateMixDirtyState = () => {
    if (!mixForm) return;
    const count = mixForm.querySelectorAll("[data-layer-toggle]:checked").length;
    if (selectedFilterCount) selectedFilterCount.textContent = String(count);
    if (stickyCountEl) stickyCountEl.textContent = String(count);
    if (stickyBar) {
      const dirty = readMixSignature() !== initialMixSignature;
      stickyBar.classList.toggle("is-visible", dirty);
    }
  };

  document.querySelectorAll("[data-layer-card]").forEach((card) => {
    const toggle = card.querySelector("[data-layer-toggle]");
    const slider = card.querySelector("[data-layer-slider]");
    const output = card.querySelector("[data-layer-output]");
    const preview = card.querySelector("[data-layer-preview]");
    const AudioContextCtor = window.AudioContext || window.webkitAudioContext;
    if (
      !(toggle instanceof HTMLInputElement)
      || !(slider instanceof HTMLInputElement)
      || !(output instanceof HTMLElement)
      || !(preview instanceof HTMLMediaElement)
    ) {
      return;
    }

    let audioCtx = null;
    let gainNode = null;

    const ensureGraph = async () => {
      if (!AudioContextCtor) return false;
      if (gainNode && audioCtx) {
        if (audioCtx.state === "suspended") {
          try { await audioCtx.resume(); } catch (_err) { return false; }
        }
        return true;
      }
      try {
        audioCtx = audioCtx || new AudioContextCtor();
        const src = audioCtx.createMediaElementSource(preview);
        gainNode = audioCtx.createGain();
        src.connect(gainNode);
        gainNode.connect(audioCtx.destination);
        if (audioCtx.state === "suspended") await audioCtx.resume();
        return true;
      } catch (_err) {
        audioCtx = null;
        gainNode = null;
        return false;
      }
    };

    const syncVolume = () => {
      const vol = Math.max(0, Math.min(1, Number(slider.value || "0") / 100));
      if (gainNode && audioCtx) {
        preview.volume = 1;
        gainNode.gain.setValueAtTime(vol, audioCtx.currentTime);
      } else {
        preview.volume = vol;
      }
    };

    const syncCard = () => {
      const min = Number(slider.min || "0");
      const max = Number(slider.max || "100");
      const val = Number(slider.value || "0");
      const pct = max <= min ? 0 : ((val - min) / (max - min)) * 100;
      slider.style.setProperty("--fill", `${Math.max(0, Math.min(100, pct))}%`);
      output.textContent = `${val}%`;
      syncVolume();
      card.classList.toggle("is-selected", toggle.checked);
      updateMixDirtyState();
    };

    toggle.addEventListener("change", syncCard);
    slider.addEventListener("input", syncCard);
    slider.addEventListener("change", syncCard);
    preview.addEventListener("play", () => {
      ensureGraph().then(syncVolume).catch(syncVolume);
    });
    preview.addEventListener("loadedmetadata", syncCard);
    syncCard();
  });

  // Search & category filter pills on /sounds
  const filterWrap = document.querySelector("[data-sound-filters]");
  if (filterWrap && mixForm) {
    const pills = Array.from(filterWrap.querySelectorAll("[data-filter-category]"));
    const searchInput = filterWrap.querySelector("[data-sound-search]");
    const sections = Array.from(mixForm.querySelectorAll("[data-sound-category-section]"));
    const noResults = mixForm.querySelector("[data-sound-no-results]");
    let activeCategory = "all";

    const applyFilters = () => {
      const query = searchInput instanceof HTMLInputElement ? searchInput.value.trim().toLowerCase() : "";
      let visibleTotal = 0;
      sections.forEach((section) => {
        const cards = Array.from(section.querySelectorAll("[data-layer-card]"));
        let sectionVisible = 0;
        cards.forEach((card) => {
          const cat = card.getAttribute("data-category") || "";
          const name = card.getAttribute("data-name") || "";
          const isSelected = card.classList.contains("is-selected");
          const catMatch =
            activeCategory === "all"
            || (activeCategory === "__selected__" && isSelected)
            || cat === activeCategory;
          const queryMatch = !query || name.includes(query) || cat.toLowerCase().includes(query);
          const show = catMatch && queryMatch;
          card.hidden = !show;
          if (show) {
            sectionVisible += 1;
            visibleTotal += 1;
          }
        });
        section.hidden = sectionVisible === 0;
      });
      if (noResults instanceof HTMLElement) {
        noResults.hidden = visibleTotal > 0;
      }
    };

    pills.forEach((pill) => {
      pill.addEventListener("click", () => {
        activeCategory = pill.getAttribute("data-filter-category") || "all";
        pills.forEach((p) => p.classList.toggle("active", p === pill));
        applyFilters();
      });
    });
    if (searchInput instanceof HTMLInputElement) {
      searchInput.addEventListener("input", applyFilters);
    }
  }

  document.querySelectorAll("[data-clear-layer-selection]").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("[data-layer-toggle]").forEach((toggle) => {
        if (toggle instanceof HTMLInputElement && toggle.checked) {
          toggle.checked = false;
          toggle.dispatchEvent(new Event("change", { bubbles: true }));
        }
      });
    });
  });

  // Draft browser preview mix button(s)
  document.querySelectorAll("[data-builder-preview-button]").forEach((button) => {
    const form = document.querySelector("#sound-mix-form");
    const player = document.querySelector("[data-builder-preview-player]");
    const status = document.querySelector("[data-builder-preview-status]");
    if (
      !(button instanceof HTMLButtonElement)
      || !(form instanceof HTMLFormElement)
      || !(player instanceof HTMLAudioElement)
      || !(status instanceof HTMLElement)
    ) {
      return;
    }

    let objectUrl = null;
    button.addEventListener("click", async () => {
      button.disabled = true;
      status.textContent = "Rendering browser preview...";
      try {
        const formData = new FormData(form);
        const response = await fetch("/sounds/preview-builder", {
          method: "POST",
          body: new URLSearchParams(formData),
          headers: { Accept: "audio/wav,audio/flac,text/plain" },
        });
        if (!response.ok) {
          const detail = await response.text();
          throw new Error(detail || `Preview failed (${response.status})`);
        }
        const blob = await response.blob();
        if (objectUrl) URL.revokeObjectURL(objectUrl);
        objectUrl = URL.createObjectURL(blob);
        player.src = objectUrl;
        player.dataset.ready = "true";
        await player.play();
        status.textContent = "Playing draft preview locally (live speaker output is untouched).";
      } catch (error) {
        status.textContent = error instanceof Error ? error.message : "Could not prepare browser preview.";
      } finally {
        button.disabled = false;
      }
    });
  });

  /* ========================================================================
     7. Lights Designer: Live Virtual v4 Enclosure Faceplate Preview
     ======================================================================== */
  const faceplate = document.querySelector("[data-faceplate-unit]");
  const faceplateCaption = document.querySelector("[data-faceplate-caption]");
  if (faceplate instanceof HTMLElement) {
    const sceneCards = Array.from(document.querySelectorAll("[data-light-scene-card]"));
    const brightnessInput = document.querySelector("[data-lights-brightness]");
    const transitionInput = document.querySelector("[data-lights-transition]");
    const countInput = document.querySelector("[data-lights-count]");
    const baudInput = document.querySelector("[data-lights-baud]");
    const v4PresetBtn = document.querySelector("[data-lights-preset-v4]");
    let activeSceneCard = sceneCards[0] || null;

    const syncFaceplate = () => {
      if (!activeSceneCard) return;
      const colorInput = activeSceneCard.querySelector("[data-scene-color]");
      const effectSelect = activeSceneCard.querySelector("[data-scene-effect]");
      const hexOut = activeSceneCard.querySelector("[data-scene-hex]");
      const color = colorInput instanceof HTMLInputElement ? colorInput.value.toUpperCase() : "#2D9BF0";
      const effect = effectSelect instanceof HTMLSelectElement ? effectSelect.value : "solid";
      const brightness = brightnessInput instanceof HTMLInputElement
        ? Math.max(0, Math.min(100, Number(brightnessInput.value || "60")))
        : 60;
      const transitionMs = transitionInput instanceof HTMLInputElement
        ? Math.max(100, Math.min(5000, Number(transitionInput.value || "700")))
        : 700;

      if (hexOut) hexOut.textContent = color;
      faceplate.style.setProperty("--fp-color", color);
      faceplate.style.setProperty("--fp-brightness", String(brightness / 100));
      faceplate.style.setProperty("--fp-speed", `${(transitionMs * 2) / 1000}s`);
      faceplate.setAttribute("data-effect", effect);
      if (faceplateCaption) {
        const label = activeSceneCard.dataset.sceneLabel || "Scene";
        faceplateCaption.textContent = `Previewing: ${label} (${effect} · ${brightness}%)`;
      }
      sceneCards.forEach((c) => c.classList.toggle("is-previewing", c === activeSceneCard));
    };

    sceneCards.forEach((card) => {
      card.addEventListener("click", () => {
        activeSceneCard = card;
        syncFaceplate();
      });
      const colorInput = card.querySelector("[data-scene-color]");
      const effectSelect = card.querySelector("[data-scene-effect]");
      if (colorInput instanceof HTMLInputElement) {
        colorInput.addEventListener("input", () => {
          activeSceneCard = card;
          const hex = card.querySelector("[data-scene-hex]");
          if (hex) hex.textContent = colorInput.value.toUpperCase();
          syncFaceplate();
        });
      }
      if (effectSelect instanceof HTMLSelectElement) {
        effectSelect.addEventListener("change", () => {
          activeSceneCard = card;
          syncFaceplate();
        });
      }
    });

    if (brightnessInput) brightnessInput.addEventListener("input", syncFaceplate);
    if (transitionInput) transitionInput.addEventListener("input", syncFaceplate);
    if (v4PresetBtn) {
      v4PresetBtn.addEventListener("click", () => {
        if (countInput instanceof HTMLInputElement) countInput.value = "109";
        if (baudInput instanceof HTMLInputElement) baudInput.value = "115200";
        v4PresetBtn.textContent = "Applied v4 Preset (109 LEDs · 115200)";
      });
    }
    syncFaceplate();
  }

  /* ========================================================================
     8. Settings: Live SVG Frequency Response / EQ Curve Visualizer
     ======================================================================== */
  const dspSelect = document.querySelector("[data-audio-profile-select]");
  const spkSelect = document.querySelector("[data-speaker-profile-select]");
  const eqSvg = document.querySelector("[data-eq-svg]");
  if (dspSelect instanceof HTMLSelectElement && eqSvg instanceof SVGElement) {
    let dspMap = {};
    let spkMap = {};
    try { dspMap = JSON.parse(dspSelect.dataset.audioProfileMap || "{}"); } catch (_err) {}
    try {
      if (spkSelect instanceof HTMLSelectElement) {
        spkMap = JSON.parse(spkSelect.dataset.speakerProfileMap || "{}");
      }
    } catch (_err) {}

    const nameOut = document.querySelector("[data-audio-profile-name]");
    const spkOut = document.querySelector("[data-speaker-profile-name]");
    const descOut = document.querySelector("[data-audio-profile-description]");
    const limiterOut = document.querySelector("[data-eq-limiter-badge]");
    const gridGroup = eqSvg.querySelector("[data-eq-grid]");
    const fillPath = eqSvg.querySelector("[data-eq-fill]");
    const strokePath = eqSvg.querySelector("[data-eq-stroke]");

    const advEnabled = document.querySelector("[data-adv-enabled]");
    const advUnsafeHp = document.querySelector("[data-adv-unsafe-hp]");
    const advHp = document.querySelector("[data-adv-hp]");
    const advLimiter = document.querySelector("[data-adv-limiter]");
    const advLsFreq = document.querySelector("[data-adv-ls-freq]");
    const advLsGain = document.querySelector("[data-adv-ls-gain]");
    const advHsFreq = document.querySelector("[data-adv-hs-freq]");
    const advHsGain = document.querySelector("[data-adv-hs-gain]");
    const advEq = document.querySelector("[data-adv-eq]");

    const W = 460;
    const H = 150;
    const PAD_L = 32;
    const PAD_R = 12;
    const PAD_T = 14;
    const PAD_B = 22;
    const plotW = W - PAD_L - PAD_R;
    const plotH = H - PAD_T - PAD_B;
    const F_MIN = 20;
    const F_MAX = 20000;
    const DB_MIN = -12;
    const DB_MAX = 6;

    const xForFreq = (f) => PAD_L + (Math.log10(f / F_MIN) / Math.log10(F_MAX / F_MIN)) * plotW;
    const yForDb = (db) => {
      const clamped = Math.max(DB_MIN, Math.min(DB_MAX, db));
      return PAD_T + ((DB_MAX - clamped) / (DB_MAX - DB_MIN)) * plotH;
    };

    const optNum = (el) => {
      if (!(el instanceof HTMLInputElement)) return null;
      const raw = el.value.trim();
      if (!raw) return null;
      const parsed = Number(raw);
      return Number.isFinite(parsed) ? parsed : null;
    };

    const highpassDb = (f, fc) => {
      const ratio = fc / Math.max(1, f);
      return -10 * Math.log10(1 + Math.pow(ratio, 4));
    };

    const shelfDb = (f, fc, gain, isHigh) => {
      if (!fc || !gain) return 0;
      const ratio = isHigh ? f / fc : fc / Math.max(1, f);
      return gain / (1 + Math.pow(ratio, -2));
    };

    const peakDb = (f, fc, gain, q) => {
      if (!fc || !gain) return 0;
      const safeQ = Math.max(0.2, q || 1);
      const octDist = Math.log2(f / fc);
      const width = 1 / safeQ;
      return gain * Math.exp(-0.5 * Math.pow(octDist / (width * 0.65), 2));
    };

    const renderEq = () => {
      const dsp = dspMap[dspSelect.value];
      const spk = spkSelect instanceof HTMLSelectElement ? spkMap[spkSelect.value] : null;
      if (!dsp) return;

      let hp = Number(dsp.highpass_hz || 80);
      let lowShelf = dsp.low_shelf;
      let highShelf = dsp.high_shelf;
      let bands = [...(dsp.eq_bands || [])];
      let limiter = Number(dsp.limiter_ceiling_db ?? -1);

      if (spk) {
        bands = bands.concat(spk.eq_correction || []);
        if (spk.limiter_ceiling_db != null) limiter = Math.min(limiter, Number(spk.limiter_ceiling_db));
      }

      if (advEnabled instanceof HTMLInputElement && advEnabled.checked) {
        const hpO = optNum(advHp);
        if (hpO != null) hp = hpO;
        const lsF = optNum(advLsFreq);
        const lsG = optNum(advLsGain);
        if (lsF != null && lsG != null) lowShelf = { freq_hz: lsF, gain_db: lsG };
        const hsF = optNum(advHsFreq);
        const hsG = optNum(advHsGain);
        if (hsF != null && hsG != null) highShelf = { freq_hz: hsF, gain_db: hsG };
        const limO = optNum(advLimiter);
        if (limO != null) limiter = limO;
        if (advEq instanceof HTMLTextAreaElement && advEq.value.trim()) {
          try {
            const extra = JSON.parse(advEq.value);
            if (Array.isArray(extra)) bands = bands.concat(extra);
          } catch (_err) {}
        }
      }

      const unsafeHp = advUnsafeHp instanceof HTMLInputElement && advUnsafeHp.checked;
      if (spk && hp < Number(spk.min_highpass_hz || 0) && !unsafeHp) {
        hp = Number(spk.min_highpass_hz);
      }
      if (spk && spk.limiter_ceiling_db != null) {
        limiter = Math.min(limiter, Number(spk.limiter_ceiling_db));
      }

      if (nameOut) nameOut.textContent = dsp.name;
      if (spkOut && spk) spkOut.textContent = spk.name;
      if (descOut) descOut.textContent = dsp.description;
      if (limiterOut) limiterOut.textContent = `Ceiling ${limiter.toFixed(1)} dB · HP ${hp} Hz`;

      if (gridGroup) {
        while (gridGroup.firstChild) gridGroup.removeChild(gridGroup.firstChild);
        const ns = "http://www.w3.org/2000/svg";
        const freqMarks = [50, 100, 250, 500, 1000, 2500, 5000, 10000, 20000];
        freqMarks.forEach((f) => {
          const x = xForFreq(f);
          const line = document.createElementNS(ns, "line");
          line.setAttribute("x1", x.toFixed(1));
          line.setAttribute("y1", String(PAD_T));
          line.setAttribute("x2", x.toFixed(1));
          line.setAttribute("y2", String(H - PAD_B));
          line.setAttribute("class", "eq-grid-line");
          gridGroup.appendChild(line);

          const label = document.createElementNS(ns, "text");
          label.setAttribute("x", x.toFixed(1));
          label.setAttribute("y", String(H - 6));
          label.setAttribute("text-anchor", f >= 20000 ? "end" : "middle");
          label.setAttribute("class", "eq-axis-label");
          label.textContent = f >= 1000 ? `${f / 1000}k` : `${f}`;
          gridGroup.appendChild(label);
        });

        [-12, -6, 0, 6].forEach((db) => {
          const y = yForDb(db);
          const line = document.createElementNS(ns, "line");
          line.setAttribute("x1", String(PAD_L));
          line.setAttribute("y1", y.toFixed(1));
          line.setAttribute("x2", String(W - PAD_R));
          line.setAttribute("y2", y.toFixed(1));
          line.setAttribute("class", db === 0 ? "eq-zero-line" : "eq-grid-line");
          gridGroup.appendChild(line);

          const label = document.createElementNS(ns, "text");
          label.setAttribute("x", String(PAD_L - 6));
          label.setAttribute("y", (y + 3).toFixed(1));
          label.setAttribute("text-anchor", "end");
          label.setAttribute("class", "eq-axis-label");
          label.textContent = db > 0 ? `+${db}` : String(db);
          gridGroup.appendChild(label);
        });

        if (spk && spk.min_highpass_hz) {
          const hx = xForFreq(spk.min_highpass_hz);
          const hline = document.createElementNS(ns, "line");
          hline.setAttribute("x1", hx.toFixed(1));
          hline.setAttribute("y1", String(PAD_T));
          hline.setAttribute("x2", hx.toFixed(1));
          hline.setAttribute("y2", String(H - PAD_B));
          hline.setAttribute("class", "eq-min-hp-line");
          gridGroup.appendChild(hline);
        }
      }

      const samples = 96;
      const pts = [];
      for (let i = 0; i <= samples; i += 1) {
        const f = F_MIN * Math.pow(F_MAX / F_MIN, i / samples);
        let db = highpassDb(f, hp);
        if (lowShelf) db += shelfDb(f, Number(lowShelf.freq_hz), Number(lowShelf.gain_db), false);
        if (highShelf) db += shelfDb(f, Number(highShelf.freq_hz), Number(highShelf.gain_db), true);
        bands.forEach((b) => {
          const bf = Number(b.freq_hz ?? b.freq ?? 0);
          const bg = Number(b.gain_db ?? b.gain ?? 0);
          const bq = Number(b.q ?? 1);
          db += peakDb(f, bf, bg, bq);
        });
        pts.push([xForFreq(f), yForDb(db)]);
      }

      const lineD = pts
        .map(([x, y], idx) => `${idx === 0 ? "M" : "L"} ${x.toFixed(1)} ${y.toFixed(1)}`)
        .join(" ");
      const areaD = `${lineD} L ${pts[pts.length - 1][0].toFixed(1)} ${(H - PAD_B).toFixed(1)} L ${pts[0][0].toFixed(1)} ${(H - PAD_B).toFixed(1)} Z`;

      if (strokePath) strokePath.setAttribute("d", lineD);
      if (fillPath) fillPath.setAttribute("d", areaD);
    };

    dspSelect.addEventListener("change", renderEq);
    if (spkSelect) spkSelect.addEventListener("change", renderEq);
    [advEnabled, advUnsafeHp, advHp, advLimiter, advLsFreq, advLsGain, advHsFreq, advHsGain, advEq].forEach((el) => {
      if (el) el.addEventListener("input", renderEq);
      if (el) el.addEventListener("change", renderEq);
    });
    renderEq();
  }

  /* ========================================================================
     9. Syntax-Tinted Safe Log Viewer (textContent only, zero innerHTML)
     ======================================================================== */
  const renderTintedLogs = (container, rawText) => {
    while (container.firstChild) container.removeChild(container.firstChild);
    const lines = String(rawText || "").split("\n");
    const frag = document.createDocumentFragment();
    lines.forEach((line) => {
      const span = document.createElement("span");
      span.className = "log-line";
      if (/\b(ERROR|CRITICAL|TRACEBACK|Exception)\b/i.test(line)) {
        span.classList.add("log-line-error");
      } else if (/\bWARNING\b|\bWARN\b/i.test(line)) {
        span.classList.add("log-line-warn");
      } else if (/\bINFO\b/i.test(line)) {
        span.classList.add("log-line-info");
      } else if (!line.trim()) {
        span.classList.add("log-line-dim");
      }
      span.textContent = `${line}\n`;
      frag.appendChild(span);
    });
    container.appendChild(frag);
  };

  document.querySelectorAll("[data-log-viewer]").forEach((viewer) => {
    const endpoint = viewer.dataset.endpoint;
    const sourceSelect = viewer.querySelector("[data-log-source]");
    const linesSelect = viewer.querySelector("[data-log-lines]");
    const autoToggle = viewer.querySelector("[data-log-auto]");
    const refreshButton = viewer.querySelector("[data-log-refresh]");
    const label = viewer.querySelector("[data-log-label]");
    const path = viewer.querySelector("[data-log-path]");
    const modified = viewer.querySelector("[data-log-modified]");
    const updated = viewer.querySelector("[data-log-updated]");
    const description = viewer.querySelector("[data-log-description]");
    const content = viewer.querySelector("[data-log-content]");
    let refreshTimer = null;

    if (content) renderTintedLogs(content, content.textContent || "");

    const renderPayload = (payload) => {
      if (label) label.textContent = payload.label;
      if (path) path.textContent = payload.path;
      if (modified) modified.textContent = payload.modified_at || "Not available yet";
      if (updated) updated.textContent = payload.updated_at;
      if (description) description.textContent = payload.description;
      if (content) renderTintedLogs(content, payload.content);
    };

    const fetchLogs = async () => {
      const params = new URLSearchParams({
        source: sourceSelect.value,
        lines: linesSelect.value,
      });
      const response = await fetch(`${endpoint}?${params.toString()}`, {
        headers: { Accept: "application/json" },
      });
      if (!response.ok) throw new Error(`Log refresh failed (${response.status})`);
      renderPayload(await response.json());
    };

    const updateTimer = () => {
      if (refreshTimer) {
        window.clearInterval(refreshTimer);
        refreshTimer = null;
      }
      if (autoToggle.checked) {
        refreshTimer = window.setInterval(() => fetchLogs().catch(() => {}), 3000);
      }
    };

    sourceSelect.addEventListener("change", () => fetchLogs().catch(() => {}));
    linesSelect.addEventListener("change", () => fetchLogs().catch(() => {}));
    autoToggle.addEventListener("change", updateTimer);
    refreshButton.addEventListener("click", () => fetchLogs().catch(() => {}));
    updateTimer();
  });

  /* ========================================================================
     10. Live Update Install Monitor
     ======================================================================== */
  document.querySelectorAll("[data-update-monitor]").forEach((monitor) => {
    const endpoint = monitor.dataset.statusEndpoint;
    const monitorEnabled = monitor.dataset.monitorEnabled === "true";
    if (!endpoint || !monitorEnabled) return;

    const badge = monitor.querySelector("[data-update-badge]");
    const summary = document.querySelector("[data-update-summary]");
    const heading = document.querySelector("[data-update-monitor-heading]");
    const message = document.querySelector("[data-update-monitor-message]");
    const baselineVersion = monitor.dataset.currentVersion || "";
    const baselineCommit = monitor.dataset.currentCommit || "";
    const baselineLastInstall = monitor.dataset.lastInstallAt || "";
    let pollTimer = null;

    const setBadge = (state, text) => {
      if (!(badge instanceof HTMLElement)) return;
      badge.classList.remove("ok", "warning", "pending", "error");
      badge.classList.add(state);
      badge.textContent = text;
    };

    const renderUpdateState = (status) => {
      if (summary instanceof HTMLElement) {
        summary.textContent = status.status_message || "Checking update status...";
      }
      if (status.last_error) {
        if (heading instanceof HTMLElement) heading.textContent = "Update issue";
        if (message instanceof HTMLElement) message.textContent = status.last_error;
        setBadge("error", "Attention needed");
        return;
      }
      if (status.install_in_progress) {
        if (heading instanceof HTMLElement) heading.textContent = "Installing update";
        if (message instanceof HTMLElement) {
          message.textContent = "SoundMask is installing the update now. This page will refresh automatically once it returns online.";
        }
        setBadge("pending", "Installing update");
        return;
      }
      if (status.install_requested) {
        if (heading instanceof HTMLElement) heading.textContent = "Update install requested";
        if (message instanceof HTMLElement) {
          message.textContent = "Waiting for the Linux installer to apply and restart SoundMask.";
        }
        setBadge("pending", "Install queued");
        return;
      }
      if (status.update_available) {
        setBadge("warning", "Update available");
        return;
      }
      setBadge("ok", "Up to date");
    };

    const installCompleted = (status) => {
      if (status.install_requested || status.install_in_progress || status.last_error) return false;
      return Boolean(
        (status.last_install_at && status.last_install_at !== baselineLastInstall)
        || (baselineCommit && status.current_commit && status.current_commit !== baselineCommit)
        || (baselineVersion && status.current_version && status.current_version !== baselineVersion)
        || status.status_message === "Update installed successfully.",
      );
    };

    const schedulePoll = (delayMs) => {
      if (pollTimer) window.clearTimeout(pollTimer);
      pollTimer = window.setTimeout(() => pollUpdateStatus().catch(() => {}), delayMs);
    };

    const pollUpdateStatus = async () => {
      try {
        const response = await fetch(endpoint, { headers: { Accept: "application/json" } });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const status = await response.json();
        renderUpdateState(status);
        if (installCompleted(status)) {
          if (message instanceof HTMLElement) {
            message.textContent = "Update installed successfully. Refreshing now.";
          }
          window.location.reload();
          return;
        }
        schedulePoll(3000);
      } catch (_err) {
        if (heading instanceof HTMLElement) heading.textContent = "Restarting SoundMask";
        if (message instanceof HTMLElement) {
          message.textContent = "Waiting for the appliance to come back online...";
        }
        setBadge("pending", "Restarting");
        schedulePoll(2000);
      }
    };

    schedulePoll(1500);
  });

  /* ========================================================================
     11. Real-Time Client-Side Mix Audition (Web Audio Multi-Layer Engine)
     ======================================================================== */
  const liveMixBtn = document.querySelector("[data-live-mix-toggle]");
  const liveMixLabel = document.querySelector("[data-live-mix-label]");
  if (liveMixBtn instanceof HTMLButtonElement) {
    let livePlaying = false;
    const playAllSelected = () => {
      const cards = Array.from(document.querySelectorAll("[data-layer-card].is-selected"));
      if (cards.length === 0) {
        const status = document.querySelector("[data-builder-preview-status]");
        if (status) status.textContent = "Check at least one sound layer first to audition live.";
        return false;
      }
      cards.forEach((card) => {
        const audioEl = card.querySelector("[data-layer-preview]");
        const slider = card.querySelector("[data-layer-slider]");
        if (audioEl instanceof HTMLMediaElement) {
          audioEl.loop = true;
          if (slider instanceof HTMLInputElement) {
            audioEl.volume = Math.max(0, Math.min(1, Number(slider.value || "0") / 100));
          }
          audioEl.play().catch(() => {});
        }
      });
      return true;
    };
    const pauseAllLayers = () => {
      document.querySelectorAll("[data-layer-preview]").forEach((audioEl) => {
        if (audioEl instanceof HTMLMediaElement && !audioEl.paused) {
          audioEl.pause();
        }
      });
    };
    liveMixBtn.addEventListener("click", () => {
      if (!livePlaying) {
        if (!playAllSelected()) return;
        livePlaying = true;
        if (liveMixLabel) liveMixLabel.textContent = "Stop Live Mix";
        liveMixBtn.classList.remove("btn-play");
        liveMixBtn.classList.add("danger");
      } else {
        pauseAllLayers();
        livePlaying = false;
        if (liveMixLabel) liveMixLabel.textContent = "Play Mix Live";
        liveMixBtn.classList.remove("danger");
        liveMixBtn.classList.add("btn-play");
      }
    });
  }

  /* ========================================================================
     12. Procedural Web Audio Masking Noise Generator (White/Pink/Brown/Speech)
     ======================================================================== */
  const noiseToggleBtns = Array.from(document.querySelectorAll("[data-noise-preview-toggle]"));
  if (noiseToggleBtns.length > 0) {
    let noiseCtx = null;
    let noiseSrc = null;
    let noiseGain = null;
    let activeNoiseBtn = null;

    const stopNoise = () => {
      if (noiseSrc) {
        try { noiseSrc.stop(); } catch (_err) {}
        try { noiseSrc.disconnect(); } catch (_err) {}
        noiseSrc = null;
      }
      if (activeNoiseBtn) {
        activeNoiseBtn.textContent = activeNoiseBtn.dataset.origLabel || "Audition Live";
        activeNoiseBtn = null;
      }
    };

    const buildNoiseBuffer = (ctx, type) => {
      const sampleRate = ctx.sampleRate;
      const length = sampleRate * 4;
      const buffer = ctx.createBuffer(1, length, sampleRate);
      const data = buffer.getChannelData(0);
      if (type === "white") {
        for (let i = 0; i < length; i += 1) data[i] = (Math.random() * 2 - 1) * 0.25;
      } else if (type === "brown") {
        let last = 0;
        for (let i = 0; i < length; i += 1) {
          const w = Math.random() * 2 - 1;
          last = (last + 0.02 * w) / 1.02;
          data[i] = last * 1.4;
        }
      } else {
        let b0 = 0, b1 = 0, b2 = 0, b3 = 0, b4 = 0, b5 = 0, b6 = 0;
        for (let i = 0; i < length; i += 1) {
          const w = Math.random() * 2 - 1;
          b0 = 0.99886 * b0 + w * 0.0555179;
          b1 = 0.99332 * b1 + w * 0.0750759;
          b2 = 0.96900 * b2 + w * 0.1538520;
          b3 = 0.86650 * b3 + w * 0.3104856;
          b4 = 0.55000 * b4 + w * 0.5329522;
          b5 = -0.7616 * b5 - w * 0.0168980;
          data[i] = (b0 + b1 + b2 + b3 + b4 + b5 + b6 + w * 0.5362) * 0.05;
          b6 = w * 0.115926;
        }
      }
      return buffer;
    };

    const startNoise = async (btn) => {
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      if (!AudioCtx) return;
      stopNoise();
      const select = document.querySelector("[data-noise-type-select]");
      const levelEl = document.querySelector("[data-noise-level-slider]");
      const kind = btn.dataset.fixedNoise || (select instanceof HTMLSelectElement ? select.value : "speech_shaped");
      const level = levelEl instanceof HTMLInputElement ? Number(levelEl.value || "40") / 100 : 0.45;
      noiseCtx = noiseCtx || new AudioCtx();
      if (noiseCtx.state === "suspended") await noiseCtx.resume();
      noiseSrc = noiseCtx.createBufferSource();
      noiseSrc.buffer = buildNoiseBuffer(noiseCtx, kind);
      noiseSrc.loop = true;
      noiseGain = noiseCtx.createGain();
      noiseGain.gain.value = Math.max(0.02, Math.min(0.9, level));

      if (kind === "speech_shaped") {
        const hp = noiseCtx.createBiquadFilter();
        hp.type = "highpass";
        hp.frequency.value = 180;
        const peak = noiseCtx.createBiquadFilter();
        peak.type = "peaking";
        peak.frequency.value = 1250;
        peak.Q.value = 0.9;
        peak.gain.value = 3.5;
        const lp = noiseCtx.createBiquadFilter();
        lp.type = "lowpass";
        lp.frequency.value = 4600;
        noiseSrc.connect(hp);
        hp.connect(peak);
        peak.connect(lp);
        lp.connect(noiseGain);
      } else {
        noiseSrc.connect(noiseGain);
      }
      noiseGain.connect(noiseCtx.destination);
      noiseSrc.start();
      if (!btn.dataset.origLabel) btn.dataset.origLabel = btn.textContent || "Audition Live";
      btn.textContent = "Stop Preview";
      activeNoiseBtn = btn;
    };

    noiseToggleBtns.forEach((btn) => {
      btn.addEventListener("click", () => {
        if (activeNoiseBtn === btn) {
          stopNoise();
        } else {
          startNoise(btn).catch(() => {});
        }
      });
    });

    const levelSlider = document.querySelector("[data-noise-level-slider]");
    if (levelSlider instanceof HTMLInputElement) {
      levelSlider.addEventListener("input", () => {
        if (noiseGain && noiseCtx) {
          noiseGain.gain.setValueAtTime(
            Math.max(0, Math.min(0.9, Number(levelSlider.value || "40") / 100)),
            noiseCtx.currentTime,
          );
        }
      });
    }
  }

  /* ========================================================================
     13. Drag-and-Drop Multi-File Audio Upload
     ======================================================================== */
  const dropzone = document.querySelector("[data-dropzone]");
  const dropzoneInput = document.querySelector("[data-dropzone-input]");
  const dropzoneStatus = document.querySelector("[data-dropzone-status]");
  const dropzoneForm = document.querySelector("[data-dropzone-form]");
  if (dropzone instanceof HTMLElement && dropzoneInput instanceof HTMLInputElement && dropzoneForm instanceof HTMLFormElement) {
    const uploadFiles = async (files) => {
      if (!files || files.length === 0) return;
      const catEl = dropzoneForm.querySelector("[data-dropzone-category]");
      const newCatEl = dropzoneForm.querySelector("[data-dropzone-new-category]");
      const catVal = catEl instanceof HTMLSelectElement ? catEl.value : "Custom Uploads";
      const newCatVal = newCatEl instanceof HTMLInputElement ? newCatEl.value : "";
      if (dropzoneStatus instanceof HTMLElement) {
        dropzoneStatus.hidden = false;
        dropzoneStatus.textContent = `Uploading ${files.length} file(s)...`;
      }
      let okCount = 0;
      for (const file of files) {
        const fd = new FormData();
        fd.append("sound_file", file);
        fd.append("category_name", catVal);
        fd.append("new_category_name", newCatVal);
        try {
          const res = await fetch("/sounds/upload", {
            method: "POST",
            headers: { Accept: "application/json" },
            body: fd,
          });
          if (res.ok) okCount += 1;
        } catch (_err) {}
      }
      if (dropzoneStatus instanceof HTMLElement) {
        dropzoneStatus.textContent = `Uploaded ${okCount}/${files.length} file(s). Refreshing library...`;
      }
      window.setTimeout(() => window.location.reload(), 650);
    };

    ["dragenter", "dragover"].forEach((evt) => {
      dropzone.addEventListener(evt, (e) => {
        e.preventDefault();
        dropzone.classList.add("is-dragover");
      });
    });
    ["dragleave", "drop"].forEach((evt) => {
      dropzone.addEventListener(evt, (e) => {
        e.preventDefault();
        dropzone.classList.remove("is-dragover");
      });
    });
    dropzone.addEventListener("drop", (e) => {
      if (e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files.length > 0) {
        uploadFiles(Array.from(e.dataTransfer.files));
      }
    });
    dropzoneInput.addEventListener("change", () => {
      if (dropzoneInput.files && dropzoneInput.files.length > 1) {
        uploadFiles(Array.from(dropzoneInput.files));
      } else if (dropzoneInput.files && dropzoneInput.files.length === 1 && dropzoneStatus instanceof HTMLElement) {
        dropzoneStatus.hidden = false;
        dropzoneStatus.textContent = `Ready to upload: ${dropzoneInput.files[0].name}`;
      }
    });
  }

  /* ========================================================================
     14. Kiosk Wake Lock & Live Clock + Lightweight PWA Service Worker
     ======================================================================== */
  const wakeBtn = document.querySelector("[data-wakelock-toggle]");
  if (wakeBtn instanceof HTMLButtonElement) {
    let sentinel = null;
    wakeBtn.addEventListener("click", async () => {
      if (!("wakeLock" in navigator)) {
        wakeBtn.textContent = "Not supported";
        return;
      }
      try {
        if (sentinel) {
          await sentinel.release();
          sentinel = null;
          wakeBtn.textContent = "Keep Awake";
        } else {
          sentinel = await navigator.wakeLock.request("screen");
          wakeBtn.textContent = "Awake On";
        }
      } catch (_err) {
        wakeBtn.textContent = "Unavailable";
      }
    });
  }

  const kioskClock = document.querySelector("[data-kiosk-clock]");
  if (kioskClock instanceof HTMLElement) {
    const tick = () => {
      kioskClock.textContent = new Date().toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
    };
    tick();
    window.setInterval(tick, 15000);
  }

  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
  }

  /* ========================================================================
     15. Global Update-Available Prompt Banner
     ======================================================================== */
  const updatePrompt = document.querySelector("[data-update-prompt]");
  const updateDot = document.querySelector("[data-nav-update-dot]");
  const updateDotSub = document.querySelector("[data-nav-update-dot-sub]");
  if (updatePrompt || updateDot || updateDotSub) {
    fetch("/updates/status", { headers: { Accept: "application/json" } })
      .then((res) => (res.ok ? res.json() : null))
      .then((status) => {
        if (!status) return;
        if (updateDot instanceof HTMLElement) {
          updateDot.hidden = !status.update_available;
        }
        if (updateDotSub instanceof HTMLElement) {
          updateDotSub.hidden = !status.update_available;
        }
        if (updatePrompt instanceof HTMLElement && status.prompt_visible) {
          const shortSha = status.latest_commit ? String(status.latest_commit).slice(0, 7) : "";
          const titleEl = updatePrompt.querySelector("[data-update-prompt-title]");
          const detailEl = updatePrompt.querySelector("[data-update-prompt-detail]");
          const commitInput = updatePrompt.querySelector("[data-update-prompt-commit]");
          if (titleEl) {
            titleEl.textContent = shortSha
              ? `Update available (${shortSha}) — install now?`
              : "A new SoundMask Pro update is available — install now?";
          }
          if (detailEl && status.latest_commit_summary) {
            detailEl.textContent = `${status.latest_commit_summary} — Your settings, sounds, and calendars are preserved.`;
          }
          if (commitInput instanceof HTMLInputElement) {
            commitInput.value = status.latest_commit || "";
          }
          updatePrompt.hidden = false;
        }
      })
      .catch(() => {});
  }

  /* ========================================================================
     16. First-Run Setup Wizard (/welcome)
     ======================================================================== */
  const wizard = document.querySelector("[data-wizard]");
  if (wizard instanceof HTMLElement) {
    const steps = Array.from(wizard.querySelectorAll("[data-wizard-step]"));
    const dots = Array.from(wizard.querySelectorAll("[data-wizard-dot]"));
    const progressFill = wizard.querySelector("[data-wizard-progress]");
    const tzInput = wizard.querySelector("[data-wizard-tz]");
    const volSlider = wizard.querySelector("[data-wizard-vol]");
    const volOut = wizard.querySelector("[data-wizard-vol-out]");
    const icsBox = wizard.querySelector("[data-wizard-ics-box]");
    const fp = wizard.querySelector("[data-wizard-fp]");
    const lightsToggle = wizard.querySelector("[data-wizard-lights-toggle]");
    const ledColorInput = wizard.querySelector("[data-wizard-led-color]");
    const ledEffectInput = wizard.querySelector("[data-wizard-led-effect]");
    let currentStep = 0;

    // Auto-detect browser timezone if left empty
    if (tzInput instanceof HTMLInputElement && !tzInput.value.trim()) {
      try {
        const detected = Intl.DateTimeFormat().resolvedOptions().timeZone;
        if (detected) tzInput.value = detected;
      } catch (_err) {}
    }

    let activeAuditionAudios = [];
    let activeAuditionCtx = null;
    let activeAuditionSrc = null;
    let activeAuditionGain = null;
    let activePreviewBtn = null;

    const stopWizardAudio = () => {
      activeAuditionAudios.forEach(({ audio }) => { try { audio.pause(); audio.src = ""; } catch (_err) {} });
      activeAuditionAudios = [];
      if (activeAuditionSrc) { try { activeAuditionSrc.stop(); } catch (_err) {} activeAuditionSrc = null; }
      activeAuditionGain = null;
      if (activePreviewBtn) {
        activePreviewBtn.classList.remove("is-playing");
        const lbl = activePreviewBtn.querySelector("[data-preview-label]");
        if (lbl) lbl.textContent = "Listen";
        activePreviewBtn = null;
      }
    };

    const updateSummary = () => {
      const checkedSpace = wizard.querySelector('input[name="space_type"]:checked');
      const checkedSound = wizard.querySelector('input[name="sound_mood"]:checked');
      const checkedTrigger = wizard.querySelector('input[name="trigger_choice"]:checked');
      const sSpace = wizard.querySelector('[data-summary-out="space"]');
      const sSound = wizard.querySelector('[data-summary-out="sound"]');
      const sVol = wizard.querySelector('[data-summary-out="volume"]');
      const sTrig = wizard.querySelector('[data-summary-out="trigger"]');
      if (sSpace && checkedSpace) sSpace.textContent = checkedSpace.getAttribute("data-summary-space") || "";
      if (sSound && checkedSound) sSound.textContent = checkedSound.getAttribute("data-summary-sound") || "";
      if (sVol && volSlider instanceof HTMLInputElement) sVol.textContent = `${volSlider.value}%`;
      if (sTrig && checkedTrigger) sTrig.textContent = checkedTrigger.getAttribute("data-summary-trigger") || "";
    };

    const showStep = (idx) => {
      stopWizardAudio();
      currentStep = Math.max(0, Math.min(steps.length - 1, idx));
      steps.forEach((step, i) => { step.hidden = i !== currentStep; });
      dots.forEach((dot, i) => {
        dot.classList.toggle("is-active", i === currentStep);
        dot.classList.toggle("is-done", i < currentStep);
      });
      if (progressFill instanceof HTMLElement) {
        progressFill.style.width = `${((currentStep + 1) / Math.max(1, steps.length)) * 100}%`;
      }
      if (currentStep === steps.length - 1) updateSummary();
      window.scrollTo({ top: 0, behavior: "smooth" });
    };

    wizard.querySelectorAll("[data-wizard-next]").forEach((btn) => {
      btn.addEventListener("click", () => showStep(currentStep + 1));
    });
    wizard.querySelectorAll("[data-wizard-prev]").forEach((btn) => {
      btn.addEventListener("click", () => showStep(currentStep - 1));
    });

    if (volSlider instanceof HTMLInputElement && volOut) {
      const syncVol = () => {
        const vol = Number(volSlider.value || "60") / 100;
        volOut.textContent = `${volSlider.value}%`;
        const min = Number(volSlider.min || "0");
        const max = Number(volSlider.max || "100");
        volSlider.style.setProperty("--fill", `${((Number(volSlider.value) - min) / Math.max(1, max - min)) * 100}%`);
        activeAuditionAudios.forEach(({ audio, pct }) => {
          audio.volume = Math.max(0.05, Math.min(1, (pct / 100) * vol));
        });
        if (activeAuditionGain && activeAuditionCtx) {
          activeAuditionGain.gain.setValueAtTime(
            Math.max(0.05, Math.min(0.6, vol * 0.55)),
            activeAuditionCtx.currentTime,
          );
        }
      };
      volSlider.addEventListener("input", syncVol);
      syncVol();
    }

    const wizardForm = wizard.querySelector("[data-wizard-form]");
    if (wizardForm instanceof HTMLFormElement) {
      wizardForm.addEventListener("keydown", (event) => {
        if (
          event.key === "Enter"
          && currentStep < steps.length - 1
          && event.target instanceof HTMLInputElement
        ) {
          event.preventDefault();
          showStep(currentStep + 1);
        }
      });
    }

    wizard.querySelectorAll("[data-wizard-trigger]").forEach((radio) => {
      radio.addEventListener("change", () => {
        if (icsBox instanceof HTMLElement) {
          icsBox.hidden = !(radio instanceof HTMLInputElement && radio.value === "ics" && radio.checked);
        }
      });
    });

    const syncWizardFp = () => {
      if (!(fp instanceof HTMLElement)) return;
      const checkedSwatch = wizard.querySelector('input[name="led_theme_choice"]:checked');
      const color = checkedSwatch ? (checkedSwatch.getAttribute("data-color") || "#2D9BF0") : "#2D9BF0";
      const effect = checkedSwatch ? (checkedSwatch.getAttribute("data-effect") || "solid") : "solid";
      const enabled = lightsToggle instanceof HTMLInputElement ? lightsToggle.checked : true;
      fp.style.setProperty("--fp-color", color);
      fp.style.setProperty("--fp-brightness", enabled ? "0.9" : "0.18");
      fp.setAttribute("data-effect", enabled ? effect : "off");
      if (ledColorInput instanceof HTMLInputElement) ledColorInput.value = color;
      if (ledEffectInput instanceof HTMLInputElement) ledEffectInput.value = effect;
    };
    if (lightsToggle) lightsToggle.addEventListener("change", syncWizardFp);
    wizard.querySelectorAll('input[name="led_theme_choice"]').forEach((r) => {
      r.addEventListener("change", () => {
        if (lightsToggle instanceof HTMLInputElement) lightsToggle.checked = true;
        syncWizardFp();
      });
    });
    syncWizardFp();

    wizard.querySelectorAll("[data-wizard-sound-preview]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const wasSame = activePreviewBtn === btn;
        stopWizardAudio();
        if (wasSame) return;

        const vol = volSlider instanceof HTMLInputElement ? Number(volSlider.value || "60") / 100 : 0.6;
        const urlsRaw = (btn.getAttribute("data-preview-urls") || "").trim();
        const noiseOnly = btn.getAttribute("data-noise-only") === "true";

        if (noiseOnly || !urlsRaw) {
          const AudioCtx = window.AudioContext || window.webkitAudioContext;
          if (AudioCtx) {
            activeAuditionCtx = activeAuditionCtx || new AudioCtx();
            if (activeAuditionCtx.state === "suspended") await activeAuditionCtx.resume();
            const len = activeAuditionCtx.sampleRate * 3;
            const buf = activeAuditionCtx.createBuffer(1, len, activeAuditionCtx.sampleRate);
            const ch = buf.getChannelData(0);
            let b0 = 0, b1 = 0, b2 = 0;
            for (let i = 0; i < len; i += 1) {
              const w = Math.random() * 2 - 1;
              b0 = 0.997 * b0 + w * 0.029;
              b1 = 0.985 * b1 + w * 0.032;
              b2 = 0.950 * b2 + w * 0.048;
              ch[i] = (b0 + b1 + b2 + w * 0.015) * 0.65;
            }
            const src = activeAuditionCtx.createBufferSource();
            const gain = activeAuditionCtx.createGain();
            gain.gain.value = Math.max(0.05, Math.min(0.6, vol * 0.55));
            src.buffer = buf;
            src.loop = true;
            src.connect(gain);
            gain.connect(activeAuditionCtx.destination);
            src.start();
            activeAuditionSrc = src;
            activeAuditionGain = gain;
          }
        } else {
          urlsRaw.split(",").forEach((entry) => {
            const [url, pct] = entry.split(":");
            if (!url) return;
            const weight = Number(pct || "100");
            const audio = new Audio(url);
            audio.loop = true;
            audio.volume = Math.max(0.05, Math.min(1, (weight / 100) * vol));
            audio.play().catch(() => {});
            activeAuditionAudios.push({ audio, pct: weight });
          });
        }

        btn.classList.add("is-playing");
        const lbl = btn.querySelector("[data-preview-label]");
        if (lbl) lbl.textContent = "Stop";
        activePreviewBtn = btn;
      });
    });

    const chimeBtn = wizard.querySelector("[data-wizard-chime-preview]");
    if (chimeBtn) {
      chimeBtn.addEventListener("click", () => {
        const audio = new Audio("/sounds/chime-preview");
        audio.volume = 0.65;
        audio.play().catch(() => {});
      });
    }

    showStep(0);
  }
});
