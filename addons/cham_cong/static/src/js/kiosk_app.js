(function () {
    const MODEL_URL = '/cham_cong/static/lib/face_api/model';
    const IS_MOBILE = /iPhone|iPad|iPod|Android/i.test(navigator.userAgent);
    const IS_INAPP = /Zalo|FBAN|FBAV|Messenger|Instagram|Line/i.test(navigator.userAgent);
    const INPUT_SIZE = IS_MOBILE ? 160 : 224;
    const SCORE_THRESHOLD = IS_MOBILE ? 0.35 : 0.45;

    const video = document.getElementById('video');
    const overlay = document.getElementById('overlay');
    const statusText = document.getElementById('statusText');
    const ovalGuide = document.getElementById('ovalGuide');
    const chipBlink = document.getElementById('chipBlink');
    const chipTurn = document.getElementById('chipTurn');
    const diagLine = document.getElementById('diagLine');
    const inappWarn = document.getElementById('inappWarn');
    if (IS_INAPP && inappWarn) inappWarn.classList.add('show');

    const workCanvas = document.createElement('canvas');
    const workCtx = workCanvas.getContext('2d', { willReadFrequently: true });

    let modelReady = false;
    let busy = false;
    let maxEAR = 0;
    let eyeSawClosed = false;
    let eyeClosedAt = 0;
    let minYaw = null;
    let maxYaw = null;
    let lastDetectedAt = 0;
    let frameCount = 0;
    let errCount = 0;

    function updateClock() {
        const now = new Date();
        document.getElementById('clockTime').textContent = now.toLocaleTimeString('vi-VN');
        document.getElementById('clockDate').textContent = now.toLocaleDateString('vi-VN');
    }
    setInterval(updateClock, 1000);
    updateClock();

    async function loadRecent() {
        try {
            const r = await fetch('/cham-cong/api/recent');
            const data = await r.json();
            const el = document.getElementById('recentList');
            if (!data.items || !data.items.length) {
                el.innerHTML = '<div class="muted-sm">Chưa có phiên nào.</div>';
                return;
            }
            el.innerHTML = data.items.map(it =>
                `<div class="recent-item">
                    <div><strong>${it.name}</strong> <span style="color:#94a3b8;">(${it.ma_nv})</span></div>
                    <div style="text-align:right;">
                        <span class="${it.action === 'check_in' ? 'tag-in' : 'tag-out'}">${it.action_label}</span>
                        <span style="color:#cbd5e1;margin-left:6px;">${it.time}</span>
                        <div style="font-size:11px;color:#64748b;">${it.liveness}</div>
                    </div>
                </div>`
            ).join('');
        } catch (e) {}
    }
    loadRecent();
    setInterval(loadRecent, 15000);

    function drawFrameToCanvas(maxW) {
        const vw = video.videoWidth || 480;
        const vh = video.videoHeight || 640;
        const scale = Math.min(1, maxW / vw);
        workCanvas.width = Math.round(vw * scale);
        workCanvas.height = Math.round(vh * scale);
        // Mirror horizontally to match preview
        workCtx.save();
        workCtx.translate(workCanvas.width, 0);
        workCtx.scale(-1, 1);
        workCtx.drawImage(video, 0, 0, workCanvas.width, workCanvas.height);
        workCtx.restore();
        return workCanvas;
    }

    function dist(a, b) { return Math.hypot(a.x - b.x, a.y - b.y); }
    function calcEAR(eye) {
        const v1 = dist(eye[1], eye[5]);
        const v2 = dist(eye[2], eye[4]);
        const h = dist(eye[0], eye[3]);
        return h > 0.001 ? (v1 + v2) / (2.0 * h) : 0.30;
    }
    function calcYawRatio(lm) {
        const jaw = lm.getJawOutline();
        const nose = lm.getNose();
        if (!jaw || jaw.length < 17 || !nose || nose.length < 4) return 0.5;
        const w = jaw[16].x - jaw[0].x;
        return w > 1 ? (nose[3].x - jaw[0].x) / w : 0.5;
    }
    function resetLiveness() {
        maxEAR = 0; eyeSawClosed = false; eyeClosedAt = 0; minYaw = null; maxYaw = null; frameCount = 0;
        chipBlink.classList.remove('ok'); chipTurn.classList.remove('ok');
        chipBlink.textContent = 'Chớp mắt'; chipTurn.textContent = 'Hoặc quay nhẹ đầu';
        ovalGuide.classList.remove('ready');
    }
    function showResult(res, snapshot) {
        const ov = document.getElementById('resultOverlay');
        const card = document.getElementById('resultCard');
        const img = document.getElementById('resPhoto');
        card.className = 'result-card ' + (!res.ok ? 'err' : (res.action === 'check_out' ? 'out' : ''));
        document.getElementById('resBadge').textContent = !res.ok ? 'THỬ LẠI' : (res.action_label || 'OK');
        if (snapshot) { img.src = snapshot; img.style.display = 'block'; } else { img.style.display = 'none'; }
        if (res.ok && res.employee) {
            document.getElementById('resName').textContent = res.employee.name;
            document.getElementById('resMeta').textContent = `${res.employee.ma_nv} • ${res.employee.department} • ${res.liveness_label} (${res.confidence}%)`;
            document.getElementById('resTime').textContent = res.time;
            document.getElementById('resMsg').textContent = res.message;
        } else {
            document.getElementById('resName').textContent = 'Không thể chấm công';
            document.getElementById('resMeta').textContent = '';
            document.getElementById('resTime').textContent = '';
            document.getElementById('resMsg').textContent = res.message || 'Vui lòng thử lại.';
        }
        ov.classList.add('show');
        setTimeout(() => {
            ov.classList.remove('show');
            resetLiveness();
            busy = false;
            statusText.textContent = 'Nhìn vào camera — chớp mắt hoặc quay nhẹ đầu';
        }, 3500);
    }

    async function captureAndVerify(livenessType) {
        busy = true;
        const snapCanvas = drawFrameToCanvas(480);
        const snap = snapCanvas.toDataURL('image/jpeg', 0.82);
        statusText.textContent = 'Đang so khớp khuôn mặt...';
        try {
            const opts = new faceapi.TinyFaceDetectorOptions({ inputSize: INPUT_SIZE, scoreThreshold: 0.30 });
            const detFull = await faceapi.detectSingleFace(snapCanvas, opts).withFaceLandmarks(true).withFaceDescriptor();
            if (!detFull) {
                showResult({ ok: false, message: 'Giữ mặt rõ trong khung rồi thử lại nhé.' }, snap);
                return;
            }
            const r = await fetch('/cham-cong/api/verify', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ descriptor: Array.from(detFull.descriptor), liveness_type: livenessType, snapshot: snap }),
            });
            const res = await r.json();
            showResult(res, snap);
            if (res.ok) loadRecent();
        } catch (e) {
            showResult({ ok: false, message: 'Lỗi: ' + (e.message || 'Không kết nối được máy chủ.') }, snap);
        }
    }

    async function detectLoop() {
        if (!modelReady || busy || !video.videoWidth || video.readyState < 2) {
            if (diagLine && !busy && modelReady) diagLine.textContent = `Chờ hình từ camera (readyState=${video.readyState}, ${video.videoWidth}x${video.videoHeight})`;
            return setTimeout(detectLoop, 220);
        }
        try {
            // Draw into 2D canvas first -> eliminates iOS Safari WebGL video texture bugs!
            const frame = drawFrameToCanvas(320);
            const options = new faceapi.TinyFaceDetectorOptions({ inputSize: INPUT_SIZE, scoreThreshold: SCORE_THRESHOLD });
            const det = await faceapi.detectSingleFace(frame, options).withFaceLandmarks(true);

            overlay.width = frame.width;
            overlay.height = frame.height;
            const ctx = overlay.getContext('2d');
            ctx.clearRect(0, 0, overlay.width, overlay.height);

            if (!det) {
                if (Date.now() - lastDetectedAt > 2500) resetLiveness();
                statusText.textContent = 'Đưa khuôn mặt vào khung oval';
                if (diagLine) diagLine.textContent = `Cam: ${video.videoWidth}x${video.videoHeight} • Mặt: chưa thấy`;
                return setTimeout(detectLoop, IS_MOBILE ? 180 : 160);
            }

            lastDetectedAt = Date.now();
            frameCount += 1;
            ovalGuide.classList.add('ready');

            // Draw box (note: overlay is mirrored by CSS, frame is already mirrored so draw inverted x)
            const box = det.detection.box;
            ctx.strokeStyle = '#10b981';
            ctx.lineWidth = 3;
            ctx.strokeRect(frame.width - box.x - box.width, box.y, box.width, box.height);

            const lm = det.landmarks;
            const ear = (calcEAR(lm.getLeftEye()) + calcEAR(lm.getRightEye())) / 2.0;
            const yaw = calcYawRatio(lm);

            maxEAR = maxEAR === 0 ? ear : Math.max(maxEAR * 0.992, ear);
            if (minYaw === null || yaw < minYaw) minYaw = yaw;
            if (maxYaw === null || yaw > maxYaw) maxYaw = yaw;
            const yawSpread = maxYaw - minYaw;
            const yawTarget = 0.070;
            const yawPct = Math.min(100, Math.round((yawSpread / yawTarget) * 100));

            chipTurn.textContent = yawPct > 10 ? `Quay đầu: ${yawPct}%` : 'Hoặc quay nhẹ đầu';
            if (diagLine) diagLine.textContent = `Cam: ${video.videoWidth}x${video.videoHeight} • Mặt: OK • Mắt: ${ear.toFixed(2)}/${maxEAR.toFixed(2)} • Quay: ${yawPct}%`;

            if (frameCount >= 2) {
                if (yawSpread >= yawTarget) {
                    chipTurn.classList.add('ok');
                    chipTurn.textContent = 'Quay đầu ✓';
                    statusText.textContent = 'Đã xác thực cử động đầu!';
                    await captureAndVerify('head_turn');
                    return setTimeout(detectLoop, 260);
                }
                const dipThreshold = Math.min(0.24, maxEAR * 0.80);
                if (ear < dipThreshold) {
                    eyeSawClosed = true;
                    eyeClosedAt = eyeClosedAt || Date.now();
                    chipBlink.textContent = 'Đang nhắm mắt...';
                } else if (eyeSawClosed && (ear >= maxEAR * 0.86 || Date.now() - eyeClosedAt > 150)) {
                    chipBlink.classList.add('ok');
                    chipBlink.textContent = 'Chớp mắt ✓';
                    statusText.textContent = 'Đã xác thực chớp mắt!';
                    await captureAndVerify('blink');
                    return setTimeout(detectLoop, 260);
                } else {
                    chipBlink.textContent = 'Chớp mắt';
                }
            }
            statusText.textContent = `Chớp mắt hoặc quay nhẹ đầu (${yawPct}%)`;
        } catch (err) {
            errCount += 1;
            const msg = err?.message || String(err);
            if (diagLine) diagLine.textContent = `Lỗi AI #${errCount}: ${msg.slice(0, 80)}`;
            // Automatic fallback from WebGL to CPU backend if WebGL fails on mobile
            if (errCount === 3 && faceapi.tf && faceapi.tf.setBackend) {
                try { await faceapi.tf.setBackend('cpu'); await faceapi.tf.ready(); } catch (e2) {}
            }
        }
        setTimeout(detectLoop, IS_MOBILE ? 150 : 140);
    }

    async function init() {
        try {
            statusText.textContent = 'Đang bật camera...';
            const stream = await navigator.mediaDevices.getUserMedia({
                video: { facingMode: 'user', width: { ideal: 640 }, height: { ideal: 480 } },
                audio: false,
            });
            video.setAttribute('playsinline', '');
            video.setAttribute('muted', '');
            video.srcObject = stream;
            await new Promise((resolve) => {
                if (video.readyState >= 1) return resolve();
                video.onloadedmetadata = resolve;
                setTimeout(resolve, 1500);
            });
            await video.play().catch(() => {});

            if (faceapi.tf && faceapi.tf.setBackend) {
                try { await faceapi.tf.setBackend('webgl'); await faceapi.tf.ready(); }
                catch (e) { try { await faceapi.tf.setBackend('cpu'); await faceapi.tf.ready(); } catch (e2) {} }
            }

            statusText.textContent = 'Đang tải AI phát hiện mặt (1/3)...';
            await faceapi.nets.tinyFaceDetector.loadFromUri(MODEL_URL);
            statusText.textContent = 'Đang tải AI mắt & mũi (2/3)...';
            await faceapi.nets.faceLandmark68TinyNet.loadFromUri(MODEL_URL);
            statusText.textContent = 'Đang tải AI nhận diện (3/3)...';
            await faceapi.nets.faceRecognitionNet.loadFromUri(MODEL_URL);

            modelReady = true;
            statusText.textContent = 'Sẵn sàng! Chớp mắt hoặc quay nhẹ đầu';
            if (diagLine) diagLine.textContent = `AI sẵn sàng (${faceapi.tf?.getBackend ? faceapi.tf.getBackend() : 'ok'}) • Cam: ${video.videoWidth}x${video.videoHeight}`;
            detectLoop();
        } catch (e) {
            statusText.textContent = 'Không mở được camera. Hãy mở bằng Safari/Chrome qua HTTPS hoặc dùng Mã NV + PIN.';
            if (diagLine) diagLine.textContent = 'Lỗi khởi tạo: ' + (e.message || e);
        }
    }

    document.getElementById('btnOpenPin').onclick = () => document.getElementById('pinModal').classList.add('show');
    document.getElementById('btnClosePin').onclick = () => document.getElementById('pinModal').classList.remove('show');
    document.getElementById('btnSubmitPin').onclick = async () => {
        const ma_nv = document.getElementById('pinCode').value.trim();
        const pin = document.getElementById('pinValue').value.trim();
        const snap = video.videoWidth ? drawFrameToCanvas(480).toDataURL('image/jpeg', 0.80) : '';
        document.getElementById('pinModal').classList.remove('show');
        try {
            const r = await fetch('/cham-cong/api/verify-pin', {
                method: 'POST', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ ma_nv, pin, snapshot: snap }),
            });
            const res = await r.json();
            showResult(res, snap);
            if (res.ok) { document.getElementById('pinValue').value = ''; loadRecent(); }
        } catch (e) { showResult({ ok: false, message: 'Lỗi kết nối máy chủ.' }, snap); }
    };

    init();
})();
