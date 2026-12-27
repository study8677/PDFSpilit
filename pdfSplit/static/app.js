"use strict";

function formatSize(bytes) {
  if (bytes < 1024) return bytes + " B";
  if (bytes < 1048576) return (bytes / 1024).toFixed(1) + " KiB";
  return (bytes / 1048576).toFixed(2) + " MiB";
}

function uploadValidation(form, showError) {
  const input = form.elements.pdf_file;
  const zone = document.getElementById("drop");
  const preview = document.getElementById("preview");
  const maxBytes = Number(form.dataset.maxBytes);

  function validate() {
    const file = input.files[0];
    preview.textContent = file ? file.name + " · " + formatSize(file.size) : "";
    if (!file || input.files.length !== 1) return showError(input, "请选择一份 PDF 文件。");
    // MIME labels vary by platform. The server validates the PDF itself.
    if (!/\.pdf$/i.test(file.name)) {
      return showError(input, "请上传 PDF 格式的文件。");
    }
    if (!file.size || file.size >= maxBytes) return showError(input, "文件为空或超过上传限制。");
    return true;
  }

  input.addEventListener("change", validate);
  for (const event of ["dragover", "dragleave", "drop"]) {
    zone.addEventListener(event, (e) => {
      e.preventDefault();
      zone.classList.toggle("dragging", event === "dragover");
      if (event === "drop" && !input.disabled) {
        const files = e.dataTransfer?.files;
        if (!files?.length) return;
        input.value = "";
        preview.textContent = "";
        if (files.length !== 1) {
          return showError(input, "一次只能上传一份 PDF 文件。");
        }
        try {
          input.files = files;
        } catch {
          return showError(input, "浏览器不支持拖放，请点击选择文件。");
        }
        if (!input.files.length) return showError(input, "拖放失败，请点击选择文件。");
        input.dispatchEvent(new Event("input", { bubbles: true }));
        validate();
      }
    });
  }
  return validate;
}

function splitValidation(form, showError) {
  const pages = Number(form.dataset.totalPages);
  const maxFiles = Number(form.dataset.maxFiles);
  const maxPages = Number(form.dataset.maxPages);
  const maxRanges = Math.min(maxFiles, Number(form.dataset.maxRanges));
  const fields = form.elements;

  function syncMode() {
    for (const panel of form.querySelectorAll("[data-mode]")) {
      panel.hidden = panel.dataset.mode !== fields.split_type.value;
      panel.querySelector("input").disabled = panel.hidden;
    }
  }
  form.addEventListener("change", syncMode);
  window.addEventListener("pageshow", () => {
    if (!form.classList.contains("completed")) syncMode();
  });
  syncMode();

  return () => {
    const mode = fields.split_type.value;
    if (mode === "custom") {
      const input = fields.page_ranges;
      const parts = input.value.split(",");
      if (input.value.length > 4096 || parts.length > maxRanges) {
        return showError(input, "范围过长，最多可填写 " + maxRanges + " 段、4096 个字符。");
      }
      let count = 0;
      for (const part of parts) {
        const match = /^([1-9][0-9]{0,8})(?:\s*-\s*([1-9][0-9]{0,8}))?$/.exec(part.trim());
        if (!match || Number(match[1]) > Number(match[2] || match[1]) ||
            Number(match[2] || match[1]) > pages) {
          return showError(input, "请按从小到大的顺序填写每段页码，不能留空或超过 " + pages + " 页。");
        }
        count += Number(match[2] || match[1]) - Number(match[1]) + 1;
      }
      if (count > maxPages) return showError(input, "累计输出不能超过 " + maxPages + " 页。");
    } else {
      const input = fields.interval;
      const step = mode === "single" ? "1" : input.value;
      if (!/^[1-9][0-9]{0,8}$/.test(step) || Number(step) > pages) {
        return showError(input, "间隔必须是 1 至 " + pages + " 之间的正整数。");
      }
      if (Math.ceil(pages / Number(step)) > maxFiles || pages > maxPages) {
        const field = mode === "interval" ? input : form.querySelector(":checked");
        return showError(field, "输出超过限制，请调整间隔或选择自定义范围。");
      }
    }
    return true;
  };
}

function enhance(form) {
  const button = form.querySelector("button");
  const feedback = document.getElementById("feedback");
  const status = document.getElementById("status");
  form.noValidate = true;

  function showError(input, message) {
    feedback.textContent = message;
    input.setAttribute("aria-invalid", "true");
    input.focus();
    return false;
  }

  form.addEventListener("input", () => {
    feedback.textContent = "";
    for (const field of form.querySelectorAll("[aria-invalid]")) field.removeAttribute("aria-invalid");
  });
  const validate = form.elements.pdf_file
    ? uploadValidation(form, showError)
    : splitValidation(form, showError);

  let pending;
  window.addEventListener("keydown", (event) => {
    if (event.key === "Escape") pending?.abort();
  });
  window.addEventListener("pagehide", (event) => {
    pending?.abort();
    const download = document.getElementById("download");
    if (!event.persisted && download?.href) URL.revokeObjectURL(download.href);
  });

  form.addEventListener("submit", async (event) => {
    if (pending || button.hidden || !validate()) {
      event.preventDefault();
      return;
    }
    // Native attachments do not navigate. Leave controls usable in this fallback.
    if (!window.fetch || !window.AbortController || !URL.createObjectURL) return;
    event.preventDefault();
    const body = new FormData(form);
    const inputs = form.querySelectorAll("input:enabled");
    pending = new AbortController();
    const timer = setTimeout(() => pending.abort(), 300000);
    feedback.textContent = "";
    form.setAttribute("aria-busy", "true");
    button.disabled = true;
    for (const input of inputs) input.disabled = true;
    status.textContent = form.dataset.busy + " 按 Esc 可取消。";
    try {
      const response = await fetch(form.action, {
        method: "POST", body, mode: "same-origin", credentials: "same-origin",
        headers: { Accept: "application/json" }, signal: pending.signal,
      });
      if (!response.ok) {
        const error = await response.json().catch(() => null);
        feedback.textContent = error?.message || "请求失败（" + response.status + "），请重试。";
        return;
      }
      if (form.elements.pdf_file) {
        const { location } = await response.json();
        window.location.assign(location);
        return;
      }
      if (response.headers.get("Content-Type") !== "application/zip") {
        feedback.textContent = "未收到 ZIP 文件，请重新上传。";
        return;
      }
      const download = document.getElementById("download");
      download.download = form.dataset.download;
      // Keep the Blob available for a cancelled save until the user leaves this page.
      download.href = URL.createObjectURL(await response.blob());
      download.hidden = false;
      download.click();
      button.hidden = true;
      form.classList.add("completed");
      status.textContent = "已开始下载，本次上传已用完。需要其他拆分方式时请重新上传。";
      form.querySelector(".back").focus();
    } catch {
      feedback.textContent = "请求已中断，请重试。若文件已处理，请重新上传。";
    } finally {
      clearTimeout(timer);
      pending = null;
      form.removeAttribute("aria-busy");
      button.disabled = false;
      if (!button.hidden) {
        status.textContent = "";
        for (const input of inputs) input.disabled = false;
      }
    }
  });
}

document.querySelectorAll("form").forEach(enhance);
