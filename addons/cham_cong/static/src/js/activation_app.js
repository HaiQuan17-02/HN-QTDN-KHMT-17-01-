(function () {
    const body = document.body;
    const TOKEN = body.dataset.token || '';
    const INITIAL_STATUS = body.dataset.status || 'invalid';
    let currentStep = parseInt(body.dataset.step || '1', 10);

    const MODEL_URL = '/cham_cong/static/lib/face_api/model';
    const ANGLES = [
        { key: 'chinh_dien', label: 'Nhìn thẳng' },
        { key: 'trai', label: 'Nghiêng nhẹ trái' },
        { key: 'phai', label: 'Nghiêng nhẹ phải' },
    ];

    // Show in-app browser warning on Zalo/FB/Messenger
    const inapp = document.getElementById('inappWarn');
    if (inapp && /Zalo|FBAN|FBAV|Messenger|Instagram|Line/i.test(navigator.userAgent)) {
        inapp.classList.add('show');
    }

    async function postJson(url, payload) {
        const r = await fetch(url, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload || {}),
        });
        let data = {};
        try { data = await r.json(); } catch (e) {}
        return { ok: r.ok && data.ok !== false, status: r.status, data };
    }

    function setMsg(id, text, type) {
        const el = document.getElementById(id);
        if (!el) return;
        el.textContent = text || '';
        el.className = 'act-msg' + (type ? ' ' + type : '');
    }

    // Resend expired / revoked link
    const btnResend = document.getElementById('btnResend');
    if (btnResend) {
        btnResend.onclick = async () => {
            btnResend.disabled = true;
            setMsg('resendMsg', 'Đang gửi email kích hoạt mới...', '');
            try {
                const res = await postJson('/cham-cong/api/kich-hoat/gui-lai', { token: TOKEN });
                setMsg('resendMsg', res.data.message || (res.ok ? 'Đã gửi email mới!' : 'Không gửi được.'), res.ok ? 'ok' : 'err');
                if (!res.ok) btnResend.disabled = false;
            } catch (e) {
                setMsg('resendMsg', 'Lỗi kết nối máy chủ.', 'err');
                btnResend.disabled = false;
            }
        };
    }

    if (INITIAL_STATUS !== 'ok') return;

    function showPanel(stepName) {
        document.querySelectorAll('[data-panel]').forEach((el) => {
            el.hidden = el.dataset.panel !== String(stepName);
        });
        const stepper = document.getElementById('stepper');
        const num = parseInt(stepName, 10);
        if (stepper) {
            stepper.hidden = isNaN(num);
            if (!isNaN(num)) {
                stepper.querySelectorAll('[data-dot]').forEach((dot) => {
                    const n = parseInt(dot.dataset.dot, 10);
                    dot.classList.toggle('done', n < num);
                    dot.classList.toggle('active', n === num);
                });
            }
        }
        if (String(stepName) === '3') initFaceStep();
    }

    // Password show/hide toggles
    document.querySelectorAll('[data-eye]').forEach((btn) => {
        btn.onclick = () => {
            const inp = document.getElementById(btn.dataset.eye);
            if (!inp) return;
            const show = inp.type === 'password';
            inp.type = show ? 'text' : 'password';
            btn.textContent = show ? 'Ẩn' : 'Hiện';
        };
    });

    // Step 1: Confirm & inline-edit personal info directly (no need to wait for Admin)
    const btnInfoOk = document.getElementById('btnInfoOk');

    if (btnInfoOk) {
        btnInfoOk.onclick = async () => {
            const name = (document.getElementById('fEmpName')?.value || '').trim();
            if (!name) {
                setMsg('msg1', 'Vui lòng nhập Họ và tên.', 'err');
                return;
            }
            btnInfoOk.disabled = true;
            setMsg('msg1', 'Đang lưu thông tin...', '');
            const payload = {
                token: TOKEN,
                dung: true,
                name,
                phone: (document.getElementById('fEmpPhone')?.value || '').trim(),
                birthday: (document.getElementById('fEmpBirthday')?.value || '').trim(),
                private_email: (document.getElementById('fEmpPrivateEmail')?.value || '').trim(),
                place_of_birth: (document.getElementById('fEmpPlace')?.value || '').trim(),
                department_id: document.getElementById('fEmpDept')?.value || '',
                job_title: (document.getElementById('fEmpJob')?.value || '').trim(),
            };
            const res = await postJson('/cham-cong/api/kich-hoat/xac-nhan', payload);
            if (res.ok) {
                setMsg('msg1', '', '');
                currentStep = 2;
                showPanel(2);
            } else {
                setMsg('msg1', res.data.message || 'Không thể lưu thông tin.', 'err');
                btnInfoOk.disabled = false;
            }
        };
    }

    // Step 2: Set password & PIN
    const btnPassword = document.getElementById('btnPassword');
    if (btnPassword) {
        btnPassword.onclick = async () => {
            const password = document.getElementById('fPass').value || '';
            const confirm = document.getElementById('fConfirm').value || '';
            const pin = (document.getElementById('fPin').value || '').trim();
            setMsg('msg2', '', '');
            btnPassword.disabled = true;
            const res = await postJson('/cham-cong/api/kich-hoat/mat-khau', { token: TOKEN, password, confirm, pin });
            if (res.ok) {
                currentStep = 3;
                showPanel(3);
            } else {
                setMsg('msg2', res.data.message || 'Không lưu được mật khẩu.', 'err');
                btnPassword.disabled = false;
            }
        };
    }

    // Step 3: Face enrollment (lazy-load face-api.js only when reaching Step 3!)
    let faceInitialized = false;
    let faceReady = false;
    let samples = [];
    let cameraStream = null;

    function loadScript(src) {
        return new Promise((resolve, reject) => {
            if (window.faceapi) return resolve();
            const s = document.createElement('script');
            s.src = src;
            s.onload = resolve;
            s.onerror = () => reject(new Error('Không tải được thư viện AI nhận diện.'));
            document.head.appendChild(s);
        });
    }

    function stopCamera() {
        if (cameraStream) {
            cameraStream.getTracks().forEach((t) => t.stop());
            cameraStream = null;
        }
    }

    function setFaceHint(text, isErr) {
        const el = document.getElementById('faceHint');
        if (!el) return;
        el.textContent = text;
        el.className = 'act-hint' + (isErr ? ' err' : '');
    }

    function resetFaceSlots() {
        samples = [];
        ANGLES.forEach((a, i) => {
            const slot = document.getElementById('slot' + i);
            if (slot) { slot.className = 'act-slot'; slot.textContent = `${i + 1}. ${a.label}`; }
        });
        const btnCap = document.getElementById('btnCapture');
        const btnSave = document.getElementById('btnSaveFace');
        if (btnCap) btnCap.textContent = 'Chụp mẫu 1/3';
        if (btnSave) btnSave.disabled = true;
    }

    function makeFrameCanvas(video, maxW) {
        const c = document.createElement('canvas');
        const vw = video.videoWidth || 480;
        const vh = video.videoHeight || 640;
        const r = Math.min(1, maxW / vw);
        c.width = Math.round(vw * r);
        c.height = Math.round(vh * r);
        const ctx = c.getContext('2d');
        ctx.translate(c.width, 0);
        ctx.scale(-1, 1);
        ctx.drawImage(video, 0, 0, c.width, c.height);
        return c;
    }

    async function initFaceStep() {
        if (faceInitialized) return;
        faceInitialized = true;
        const video = document.getElementById('video');
        const badge = document.getElementById('camBadge');
        const btnCap = document.getElementById('btnCapture');
        const btnSave = document.getElementById('btnSaveFace');
        const btnSkip = document.getElementById('btnSkipFace');

        try {
            badge.textContent = 'Đang bật camera trước…';
            cameraStream = await navigator.mediaDevices.getUserMedia({
                video: { facingMode: 'user', width: { ideal: 640 }, height: { ideal: 480 } },
                audio: false,
            });
            video.setAttribute('playsinline', '');
            video.setAttribute('muted', '');
            video.srcObject = cameraStream;
            await new Promise((resolve) => {
                if (video.readyState >= 1) return resolve();
                video.onloadedmetadata = resolve;
                setTimeout(resolve, 1500);
            });
            await video.play().catch(() => {});

            badge.textContent = 'Đang tải AI nhận diện…';
            setFaceHint('Đang tải mô hình AI (lần đầu mất vài giây)…', false);
            await loadScript('/cham_cong/static/lib/face_api/face-api.js');

            if (faceapi.tf && faceapi.tf.setBackend) {
                try { await faceapi.tf.setBackend('webgl'); await faceapi.tf.ready(); }
                catch (e) { try { await faceapi.tf.setBackend('cpu'); await faceapi.tf.ready(); } catch (e2) {} }
            }

            await faceapi.nets.tinyFaceDetector.loadFromUri(MODEL_URL);
            await faceapi.nets.faceLandmark68TinyNet.loadFromUri(MODEL_URL);
            await faceapi.nets.faceRecognitionNet.loadFromUri(MODEL_URL);

            faceReady = true;
            badge.textContent = 'Camera & AI sẵn sàng ✓';
            badge.classList.add('ok');
            btnCap.disabled = false;
            setFaceHint('Bước 1/3: Nhìn thẳng vào camera rồi bấm "Chụp mẫu 1/3"', false);
        } catch (err) {
            badge.textContent = 'Không bật được camera';
            setFaceHint('Không mở được camera (hãy dùng Safari/Chrome và cấp quyền Camera), hoặc bấm "Bỏ qua" bên dưới.', true);
            postJson('/cham-cong/api/client-log', { page: 'activation', ev: 'init_err', data: { msg: String(err?.message || err) } }).catch(() => {});
        }

        btnCap.onclick = async () => {
            if (!faceReady) return;
            if (samples.length >= 3) resetFaceSlots();
            btnCap.disabled = true;
            setMsg('msg3', '', '');
            setFaceHint('Đang phân tích khuôn mặt…', false);
            try {
                const frame = makeFrameCanvas(video, 400);
                const opts = new faceapi.TinyFaceDetectorOptions({ inputSize: 224, scoreThreshold: 0.35 });
                const det = await faceapi.detectSingleFace(frame, opts).withFaceLandmarks(true).withFaceDescriptor();
                if (!det) {
                    setFaceHint('Chưa thấy rõ khuôn mặt. Hãy giữ đủ sáng và đưa mặt vào giữa khung.', true);
                    btnCap.disabled = false;
                    return;
                }
                const idx = samples.length;
                const snap = frame.toDataURL('image/jpeg', 0.80);
                samples.push({ goc_chup: ANGLES[idx].key, descriptor: Array.from(det.descriptor), snapshot: snap });
                const slot = document.getElementById('slot' + idx);
                slot.className = 'act-slot filled';
                slot.innerHTML = `<img src="${snap}"/><span>${idx + 1}. ${ANGLES[idx].label} ✓</span>`;
                btnSave.disabled = false;
                if (samples.length < 3) {
                    btnCap.textContent = `Chụp mẫu ${samples.length + 1}/3`;
                    setFaceHint(`Bước ${samples.length + 1}/3: ${ANGLES[samples.length].label} rồi bấm chụp`, false);
                } else {
                    btnCap.textContent = 'Chụp lại từ đầu';
                    setFaceHint('Đã đủ 3 góc mặt! Bấm "Lưu khuôn mặt & hoàn tất".', false);
                }
            } catch (e) {
                setFaceHint('Lỗi khi phân tích ảnh: ' + (e.message || e), true);
            }
            btnCap.disabled = false;
        };

        btnSave.onclick = async () => {
            if (!samples.length) return;
            btnSave.disabled = true;
            setMsg('msg3', 'Đang kiểm tra trùng lặp & lưu khuôn mặt…', '');
            const res = await postJson('/cham-cong/api/kich-hoat/khuon-mat', { token: TOKEN, samples });
            if (res.ok) {
                stopCamera();
                showPanel('done');
            } else {
                setMsg('msg3', res.data.message || 'Không lưu được khuôn mặt.', 'err');
                if (res.data.code === 'duplicate_face') resetFaceSlots();
                else btnSave.disabled = false;
            }
        };

        btnSkip.onclick = async () => {
            btnSkip.disabled = true;
            const res = await postJson('/cham-cong/api/kich-hoat/bo-qua', { token: TOKEN });
            if (res.ok) {
                stopCamera();
                showPanel('done');
            } else {
                setMsg('msg3', res.data.message || 'Không bỏ qua được.', 'err');
                btnSkip.disabled = false;
            }
        };
    }

    showPanel(currentStep);
})();
