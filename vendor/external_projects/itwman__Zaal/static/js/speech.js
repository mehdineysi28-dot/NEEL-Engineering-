/* متن به گفتار — پروژهٔ زال (بدون وابستگی) */
(function () {
    "use strict";
    const card = document.getElementById("tts-card");
    if (!card) return;
    const fa = (s) => String(s).replace(/\d/g, (d) => "۰۱۲۳۴۵۶۷۸۹"[d]).replace(".", "٫");
    const csrf = document.querySelector('meta[name="csrf-token"]').content;
    const $ = (id) => document.getElementById(id);
    const text = $("tts-text"), voice = $("tts-voice"), speed = $("tts-speed"), go = $("tts-go");
    const errorBox = $("error-box");

    const showError = (msg) => { errorBox.textContent = msg; errorBox.classList.remove("d-none"); };
    const hideError = () => errorBox.classList.add("d-none");

    speed.addEventListener("input", () => { $("speed-label").textContent = fa(Number(speed.value).toFixed(1)); });
    text.addEventListener("input", () => { $("char-count").textContent = fa(text.value.length); });

    function setBar(pct, label) {
        const bar = $("tts-bar");
        bar.style.width = pct + "%";
        bar.textContent = fa(Math.round(pct)) + "٪";
        $("tts-status").textContent = label || "";
    }

    function poll(id) {
        const url = card.dataset.statusUrlTemplate.replace("/0/", "/" + id + "/");
        fetch(url).then((r) => r.json()).then((d) => {
            if (d.status === "done") {
                setBar(100, "آماده شد");
                const audio = $("tts-audio");
                audio.src = d.audio_url;
                $("tts-download").href = card.dataset.detailUrlTemplate.replace("/0/", "/" + id + "/") + "audio/?download=1";
                $("tts-detail").href = card.dataset.detailUrlTemplate.replace("/0/", "/" + id + "/");
                $("tts-info").textContent = "مدت " + fa(d.duration.toFixed(1)) + " ثانیه — ساخته‌شده در "
                    + fa(d.processing_time.toFixed(1)) + " ثانیه";
                $("tts-result").classList.remove("d-none");
                audio.play().catch(() => {});
                go.disabled = false;
            } else if (d.status === "failed") {
                showError(d.error || "خطا در ساخت صدا");
                $("tts-progress").classList.add("d-none");
                go.disabled = false;
            } else {
                setBar(d.progress || 0, d.status_display);
                setTimeout(() => poll(id), 700);
            }
        }).catch(() => setTimeout(() => poll(id), 1500));
    }

    go.addEventListener("click", () => {
        hideError();
        if (!text.value.trim()) { showError("متنی برای خواندن وارد کنید."); return; }
        go.disabled = true;
        $("tts-result").classList.add("d-none");
        $("tts-progress").classList.remove("d-none");
        setBar(0, "در صف…");
        const form = new FormData();
        form.append("text", text.value);
        form.append("voice", voice.value);
        form.append("speed", speed.value);
        fetch(card.dataset.createUrl, { method: "POST", body: form, headers: { "X-CSRFToken": csrf } })
            .then((r) => r.json())
            .then((d) => {
                if (!d.ok) { showError(d.error); go.disabled = false; $("tts-progress").classList.add("d-none"); return; }
                poll(d.id);
            })
            .catch(() => { showError("ارتباط با سرور برقرار نشد."); go.disabled = false; });
    });
})();
