/* منطق سمت کاربر زال — آپلود، نمایش پیشرفت و دریافت زندهٔ متن */
"use strict";

(function () {
    const dropzone = document.getElementById("dropzone");
    if (!dropzone) return; // این صفحه فرم آپلود ندارد

    const fileInput = document.getElementById("file-input");
    const uploadCard = document.getElementById("upload-card");
    const progressCard = document.getElementById("progress-card");
    const progressBar = document.getElementById("progress-bar");
    const statusLabel = document.getElementById("status-label");
    const liveText = document.getElementById("live-text");
    const errorBox = document.getElementById("error-box");
    const fileNameEl = document.getElementById("current-file-name");

    const csrfToken = document.querySelector('meta[name="csrf-token"]').content;
    const uploadUrl = dropzone.dataset.uploadUrl;
    const statusUrlTemplate = dropzone.dataset.statusUrlTemplate; // .../api/status/0/
    const detailUrlTemplate = dropzone.dataset.detailUrlTemplate; // /t/0/

    // ---------------- رویدادهای انتخاب فایل ----------------
    dropzone.addEventListener("click", () => fileInput.click());
    fileInput.addEventListener("change", () => {
        if (fileInput.files.length) startUpload(fileInput.files[0]);
    });

    ["dragenter", "dragover"].forEach((ev) =>
        dropzone.addEventListener(ev, (e) => {
            e.preventDefault();
            dropzone.classList.add("dragover");
        })
    );
    ["dragleave", "drop"].forEach((ev) =>
        dropzone.addEventListener(ev, (e) => {
            e.preventDefault();
            dropzone.classList.remove("dragover");
        })
    );
    dropzone.addEventListener("drop", (e) => {
        if (e.dataTransfer.files.length) startUpload(e.dataTransfer.files[0]);
    });

    // ---------------- آپلود ----------------
    function startUpload(file) {
        hideError();
        fileNameEl.textContent = file.name;
        uploadCard.classList.add("d-none");
        progressCard.classList.remove("d-none");
        setProgress(0, "در حال بارگذاری فایل…");

        const form = new FormData();
        form.append("audio_file", file);
        const model = document.querySelector('input[name="model"]:checked');
        if (model) form.append("model", model.value);

        const xhr = new XMLHttpRequest();
        xhr.open("POST", uploadUrl);
        xhr.setRequestHeader("X-CSRFToken", csrfToken);

        xhr.upload.addEventListener("progress", (e) => {
            if (e.lengthComputable) {
                // بارگذاری = ۰ تا ۱۰٪ نوار پیشرفت
                setProgress((e.loaded / e.total) * 10, "در حال بارگذاری فایل…");
            }
        });

        xhr.addEventListener("load", () => {
            let data = {};
            try { data = JSON.parse(xhr.responseText); } catch (_) {}
            if (xhr.status === 200 && data.ok) {
                poll(data.id);
            } else {
                showError(data.error || "خطا در بارگذاری فایل.");
            }
        });
        xhr.addEventListener("error", () => showError("ارتباط با سرور برقرار نشد."));
        xhr.send(form);
    }

    // ---------------- polling وضعیت ----------------
    function poll(id) {
        const url = statusUrlTemplate.replace("/0/", "/" + id + "/");
        const timer = setInterval(async () => {
            let data;
            try {
                const res = await fetch(url);
                data = await res.json();
            } catch (_) {
                return; // تلاش بعدی
            }

            if (data.status === "processing" || data.status === "pending") {
                if (data.status === "pending") {
                    setProgress(10, "در صف پردازش…");
                } else if (data.progress < 0) {
                    // مرحلهٔ آماده‌سازی مدل (در اولین اجرا: دانلود مدل)
                    setProgress(10, "در حال آماده‌سازی مدل… (در اولین اجرا، مدل دانلود می‌شود و بسته به سرعت اینترنت ممکن است طول بکشد)");
                } else {
                    const pct = 10 + (data.progress || 0) * 0.9; // ۱۰ تا ۱۰۰
                    setProgress(pct, "در حال تبدیل گفتار به متن…");
                }
                if (data.text) liveText.textContent = data.text;
            } else if (data.status === "done") {
                clearInterval(timer);
                setProgress(100, "انجام شد! در حال انتقال به صفحهٔ نتیجه…");
                window.location.href = detailUrlTemplate.replace("/0/", "/" + id + "/");
            } else if (data.status === "failed") {
                clearInterval(timer);
                showError(data.error || "خطای ناشناخته در پردازش.");
            }
        }, 1500);
    }

    // ---------------- کمکی ----------------
    function setProgress(pct, label) {
        const v = Math.min(100, Math.round(pct));
        progressBar.style.width = v + "%";
        progressBar.textContent = v + "٪";
        progressBar.setAttribute("aria-valuenow", v);
        statusLabel.textContent = label;
    }

    function showError(msg) {
        errorBox.textContent = msg;
        errorBox.classList.remove("d-none");
        progressCard.classList.add("d-none");
        uploadCard.classList.remove("d-none");
        fileInput.value = "";
    }

    function hideError() {
        errorBox.classList.add("d-none");
    }
})();

/* دکمهٔ کپی متن در صفحهٔ نتیجه */
function zaalCopyText(btn) {
    const box = document.getElementById("transcript-text");
    if (!box) return;
    navigator.clipboard.writeText(box.innerText).then(() => {
        const old = btn.textContent;
        btn.textContent = "کپی شد ✓";
        setTimeout(() => (btn.textContent = old), 2000);
    });
}
