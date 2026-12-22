document.addEventListener("DOMContentLoaded", () => {
  // Copy-to-clipboard buttons
  document.querySelectorAll("[data-copy]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const sel = btn.getAttribute("data-copy");
      const target = sel ? document.querySelector(sel) : null;
      if (!target) return;
      try {
        await navigator.clipboard.writeText(target.textContent.trim());
        const prev = btn.textContent;
        btn.textContent = "Copied!";
        setTimeout(() => { btn.textContent = prev; }, 1400);
      } catch (_err) {
        btn.textContent = "Select & Copy";
      }
    });
  });

  // Interactive LED faceplate demo
  const fp = document.getElementById("demo-fp");
  const bright = document.getElementById("demo-fp-bright");
  const pct = document.getElementById("demo-fp-pct");
  const pills = Array.from(document.querySelectorAll(".scene-pill"));
  if (fp) {
    pills.forEach((pill) => {
      pill.addEventListener("click", () => {
        pills.forEach((p) => p.classList.toggle("active", p === pill));
        fp.style.setProperty("--fp-color", pill.getAttribute("data-fp-color") || "#2d9bf0");
        fp.setAttribute("data-effect", pill.getAttribute("data-fp-effect") || "solid");
      });
    });
  }
  if (fp && bright && pct) {
    bright.addEventListener("input", () => {
      const val = Number(bright.value || "85");
      pct.textContent = `${val}%`;
      fp.style.setProperty("--fp-brightness", String(val / 100));
    });
  }

  // Zoomable gallery & render lightbox
  const lightbox = document.getElementById("lightbox");
  const lbImg = document.getElementById("lightbox-img");
  const lbCap = document.getElementById("lightbox-cap");
  const lbClose = document.getElementById("lightbox-close");
  const closeLb = () => {
    if (lightbox) lightbox.hidden = true;
    if (lbImg) lbImg.src = "";
  };
  document.querySelectorAll("[data-zoom]").forEach((img) => {
    img.addEventListener("click", () => {
      if (!lightbox || !lbImg) return;
      lbImg.src = img.getAttribute("src") || "";
      lbImg.alt = img.getAttribute("alt") || "";
      if (lbCap) lbCap.textContent = img.getAttribute("data-caption") || img.getAttribute("alt") || "";
      lightbox.hidden = false;
    });
  });
  if (lbClose) lbClose.addEventListener("click", closeLb);
  if (lightbox) lightbox.addEventListener("click", (e) => { if (e.target === lightbox) closeLb(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeLb(); });
});
