(function () {
    const MODEL_URL = '/cham_cong/static/lib/face_api/model';
    const ANGLES = [
        { key: 'chinh_dien', label: 'Chính diện' },
        { key: 'trai', label: 'Hơi quay trái' },
        { key: 'phai', label: 'Hơi quay phải' },
    ];
    const video = document.getElementById('video');
    const hint = document.getElementById('hintText');
    const empSelect = document.getElementById('empSelect');
    const btnSave = document.getElementById('btnSave');
    let samples = [];
    let ready = false;
    const defaultEmpId = new URLSearchParams(window.location.search).get('employee_id') || '';

    function makeFrameCanvas(maxW) {
        const c = document.createElement('canvas');
        const vw = video.videoWidth || 480;
        const vh = video.videoHeight || 360;
        const r = Math.min(1, maxW / vw);
        c.width = Math.round(vw * r);
        c.height = Math.round(vh * r);
        const ctx = c.getContext('2d');
        ctx.translate(c.width, 0); ctx.scale(-1, 1);
        ctx.drawImage(video, 0, 0, c.width, c.height);
        return c;
    }

    function setHint(text, isErr) {
        hint.textContent = text;
        hint.style.background = isErr ? '#fef2f2' : '#eff6ff';
        hint.style.borderColor = isErr ? '#fecaca' : '#bfdbfe';
        hint.style.color = isErr ? '#b91c1c' : '#1d4ed8';
    }

    function resetSlots() {
        samples = [];
        ANGLES.forEach((a, i) => {
            document.getElementById('slot' + i).textContent = `${i + 1}. ${a.label}`;
        });
        btnSave.disabled = true;
    }

    async function init() {
        if (/Zalo|FBAN|FBAV|Messenger|Instagram/i.test(navigator.userAgent)) {
            setHint('Bạn đang mở trong trình duyệt Zalo/App. Hãy bấm menu ⋯ → "Mở bằng Safari / Chrome" để chụp tốt nhất!', true);
        }
        try {
            const empRes = await fetch('/cham-cong/api/employees');
            const empData = await empRes.json();
            if (!empData.ok) {
                setHint(empData.message || 'Chỉ Admin mới được đăng ký khuôn mặt.', true);
                empSelect.innerHTML = '<option value="">Không có quyền</option>';
                return;
            }
            empSelect.innerHTML = (empData.items || []).map(e =>
                `<option value="${e.id}" ${String(e.id) === String(defaultEmpId) ? 'selected' : ''}>${e.ma_nv} — ${e.name} (${e.so_mau} mẫu)</option>`
            ).join('');
        } catch (e) {
            empSelect.innerHTML = '<option value="">Cần đăng nhập Admin để tải danh sách</option>';
        }
        try {
            const stream = await navigator.mediaDevices.getUserMedia({
                video: { facingMode: 'user', width: { ideal: 640 }, height: { ideal: 480 } },
                audio: false,
            });
            video.setAttribute('playsinline', '');
            video.setAttribute('muted', '');
            video.srcObject = stream;
            await video.play().catch(() => {});
            setHint('Đang tải mô hình nhận diện (1/3)...');
            await faceapi.nets.tinyFaceDetector.loadFromUri(MODEL_URL);
            setHint('Đang tải mô hình mắt & mũi (2/3)...');
            await faceapi.nets.faceLandmark68TinyNet.loadFromUri(MODEL_URL);
            setHint('Đang tải mô hình nhận diện (3/3)...');
            await faceapi.nets.faceRecognitionNet.loadFromUri(MODEL_URL);
            ready = true;
            setHint('Bước 1/3: Nhìn thẳng camera và bấm "Chụp mẫu hiện tại"');
        } catch (e) {
            setHint('Không mở được camera. Hãy kiểm tra quyền camera hoặc mở bằng HTTPS.', true);
        }
    }

    document.getElementById('btnCapture').onclick = async () => {
        if (!ready) return;
        if (samples.length >= 3) resetSlots();
        setHint('Đang phân tích khuôn mặt...');
        const frame = makeFrameCanvas(420);
        const options = new faceapi.TinyFaceDetectorOptions({ inputSize: 224, scoreThreshold: 0.40 });
        const det = await faceapi.detectSingleFace(frame, options).withFaceLandmarks(true).withFaceDescriptor();
        if (!det) {
            setHint('Chưa thấy rõ khuôn mặt. Hãy giữ sáng và nhìn thẳng camera.', true);
            return;
        }
        const idx = samples.length;
        const snap = frame.toDataURL('image/jpeg', 0.80);
        samples.push({ goc_chup: ANGLES[idx].key, descriptor: Array.from(det.descriptor), snapshot: snap });
        document.getElementById('slot' + idx).innerHTML = `<img src="${snap}"/><span>${idx + 1}. ${ANGLES[idx].label} ✓</span>`;
        btnSave.disabled = false;
        setHint(samples.length < 3 ? `Bước ${samples.length + 1}/3: ${ANGLES[samples.length].label} rồi bấm chụp` : 'Đã đủ 3 góc mặt! Bấm "Lưu mẫu khuôn mặt".');
    };

    btnSave.onclick = async () => {
        const employee_id = parseInt(empSelect.value || '0', 10);
        if (!employee_id || !samples.length) return;
        btnSave.disabled = true;
        setHint('Đang kiểm tra trùng lặp & lưu mẫu...');
        try {
            const r = await fetch('/cham-cong/api/enroll', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ employee_id, samples, replace: true }),
            });
            const res = await r.json();
            if (!res.ok) {
                setHint(res.message || 'Lưu thất bại.', true);
                if (res.code === 'duplicate_face') resetSlots();
                else btnSave.disabled = false;
                return;
            }
            setHint(res.message || 'Đã lưu!');
            btnSave.disabled = false;
        } catch (e) {
            setHint('Lỗi kết nối khi lưu.', true);
            btnSave.disabled = false;
        }
    };

    init();
})();
