(() => {
  "use strict";

  const FRAME_MAGIC = 0x5053324b; // "PS2K"
  const RANGE_LIST = ["50mV", "100mV", "200mV", "500mV", "1V", "2V", "5V", "10V", "20V"];
  const $ = (id) => document.getElementById(id);

  // State
  let ws = null;
  let serverState = null;
  let lastFrame = null;
  let frameCount = 0;
  let fps = 0;
  let lastFpsTime = performance.now();

  let showFFT = false;
  let showCursors = false;
  let showTriggerOverlay = true;
  let recording = false;
  let recordedFrames = [];
  let awgMode = "builtin";
  let customAwgSamples = null;
  let theme = localStorage.getItem("ps2k_theme") || "dark";

  const cursors = { t1: 0.25, t2: 0.75, v1: 0.25, v2: 0.75, dragging: null };
  const displayOffset = { A: 0.0, B: 0.0 };

  function applyTheme(t) {
    theme = t === "light" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", theme);
    localStorage.setItem("ps2k_theme", theme);
    $("btnTheme").textContent = theme === "dark" ? "☀ Light" : "🌙 Dark";
    renderAll();
    drawAwgPreview();
  }

  function themeColors() {
    if (theme === "light") {
      return {
        grid: "#e2e8f0",
        axis: "#94a3b8",
        chA: "#0284c7",
        chB: "#d97706",
        trig: "rgba(22, 163, 74, 0.75)",
        cursor: "#9333ea",
      };
    }
    return {
      grid: "#182235",
      axis: "#2b3b57",
      chA: "#38bdf8",
      chB: "#f59e0b",
      trig: "rgba(34, 197, 94, 0.65)",
      cursor: "#c084fc",
    };
  }

  function fmtSI(val, unit) {
    const a = Math.abs(val);
    if (a === 0) return `0.00 ${unit}`;
    if (a >= 1e6) return `${(val / 1e6).toFixed(2)} M${unit}`;
    if (a >= 1e3) return `${(val / 1e3).toFixed(2)} k${unit}`;
    if (a >= 1) return `${val.toFixed(2)} ${unit}`;
    if (a >= 1e-3) return `${(val * 1e3).toFixed(2)} m${unit}`;
    if (a >= 1e-6) return `${(val * 1e6).toFixed(2)} µ${unit}`;
    return `${(val * 1e9).toFixed(1)} n${unit}`;
  }

  function fmtVoltFixed(v) {
    const sign = v < 0 ? "-" : "+";
    return `${sign}${Math.abs(v).toFixed(3)}V`;
  }

  function sendCmd(obj) {
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify(obj));
    }
  }

  function connect() {
    const proto = location.protocol === "https:" ? "wss" : "ws";
    ws = new WebSocket(`${proto}://${location.host}/ws`);
    ws.binaryType = "arraybuffer";

    ws.onopen = () => {
      $("statusDot").classList.add("connected");
    };

    ws.onclose = () => {
      $("statusDot").classList.remove("connected");
      $("deviceBadge").textContent = "Disconnected — retrying…";
      setTimeout(connect, 1500);
    };

    ws.onmessage = (ev) => {
      if (typeof ev.data === "string") {
        const msg = JSON.parse(ev.data);
        if (msg.type === "state") {
          serverState = msg;
          syncControlsFromState(msg);
        } else if (msg.type === "error") {
          console.error("Bridge error:", msg.message);
        }
        return;
      }
      parseBinaryFrame(ev.data);
    };
  }

  function parseBinaryFrame(buf) {
    const dv = new DataView(buf);
    if (dv.byteLength < 28 || dv.getUint32(0, true) !== FRAME_MAGIC) return;
    const flags = dv.getUint32(4, true);
    const dt = dv.getFloat64(8, true);
    const n = dv.getUint32(16, true);
    const rangeA = dv.getFloat32(20, true);
    const rangeB = dv.getFloat32(24, true);

    let offset = 28;
    let chA = null;
    let chB = null;
    if (flags & 1) {
      chA = new Float32Array(buf, offset, n);
      offset += n * 4;
    }
    if (flags & 2) {
      chB = new Float32Array(buf, offset, n);
    }

    lastFrame = { dt, n, chA, chB, rangeA, rangeB, overflow: (flags & 4) !== 0 };

    if (recording) {
      recordedFrames.push({
        t: Date.now(),
        dt,
        n,
        chA: chA ? new Float32Array(chA) : null,
        chB: chB ? new Float32Array(chB) : null,
      });
      $("btnRecord").textContent = `Stop Rec (${recordedFrames.length})`;
    }

    frameCount++;
    const now = performance.now();
    if (now - lastFpsTime >= 500) {
      fps = (frameCount * 1000) / (now - lastFpsTime);
      frameCount = 0;
      lastFpsTime = now;
    }

    renderAll();
  }

  function updateTimebaseWarning(tbInfo, numSamples) {
    const warn = $("tbWarn");
    if (!tbInfo) {
      warn.classList.add("hidden");
      return;
    }
    const span = tbInfo.dt_seconds * numSamples;
    if (span >= 1.0) {
      warn.textContent = `⚠ Slow capture: ~${span.toFixed(1)} s/frame`;
      warn.classList.remove("hidden");
    } else {
      warn.classList.add("hidden");
    }
  }

  function syncControlsFromState(st) {
    const info = st.info || {};
    $("deviceBadge").textContent = `${info.variant || "PS2000"} · ${info.batch_and_serial || ""}`;
    $("adcBadge").textContent = `${info.adc_bits || "8"}-bit ADC`;
    $("btnRun").classList.toggle("active", st.running);
    $("btnStop").classList.toggle("active", !st.running);

    const selTb = $("selTimebase");
    const tbSlider = $("tbSlider");
    if (st.timebases && st.timebases.length > 0) {
      selTb.innerHTML = "";
      let activeIdx = 0;
      st.timebases.forEach((tb, idx) => {
        const opt = document.createElement("option");
        opt.value = String(tb.timebase);
        const totalSpan = tb.dt_seconds * st.num_samples;
        opt.textContent = `TB ${tb.timebase}: ${fmtSI(tb.sample_rate_hz, "S/s")} (${fmtSI(totalSpan, "s")})`;
        selTb.appendChild(opt);
        if (tb.timebase === st.timebase) activeIdx = idx;
      });
      selTb.value = String(st.timebase);
      tbSlider.min = "0";
      tbSlider.max = String(st.timebases.length - 1);
      tbSlider.value = String(activeIdx);
      updateTimebaseWarning(st.timebases[activeIdx], st.num_samples);
    }

    $("selSamples").value = String(st.num_samples);

    ["A", "B"].forEach((ch) => {
      const cfg = st.channels[ch];
      $(`ch${ch}Enable`).checked = cfg.enabled;
      $(`ch${ch}Range`).value = cfg.range;
      $(`ch${ch}Coupling`).value = cfg.coupling;
      const rIdx = RANGE_LIST.indexOf(cfg.range);
      if (rIdx >= 0) $(`ch${ch}RangeSlider`).value = String(rIdx);
      $(`ch${ch}RangeVal`).textContent = `±${cfg.range}`;
    });

    $("trigMode").value = st.trigger.mode;
    $("trigSource").value = st.trigger.source;
    $("trigDir").value = st.trigger.direction;
    $("trigThresh").value = st.trigger.threshold;
    $("trigDelay").value = st.trigger.delay;
    $("trigDelayVal").textContent = `${st.trigger.delay}%`;

    $("sgEnable").checked = st.siggen.enabled;
    $("sgVpp").value = st.siggen.vpp;
    $("sgVppSlider").value = st.siggen.vpp;
    $("sgVppVal").textContent = `${Number(st.siggen.vpp).toFixed(2)} Vpp`;
  }

  function measure(arr, dt) {
    if (!arr || arr.length === 0) return null;
    const n = arr.length;
    let vmin = arr[0], vmax = arr[0], sum = 0, sumSq = 0;
    for (let i = 0; i < n; i++) {
      const v = arr[i];
      if (v < vmin) vmin = v;
      if (v > vmax) vmax = v;
      sum += v;
      sumSq += v * v;
    }
    const vpp = vmax - vmin;
    const vmean = sum / n;
    const vrms = Math.sqrt(sumSq / n);
    const mid = 0.5 * (vmin + vmax);
    const hyst = 0.1 * vpp;

    let firstCross = -1, lastCross = -1, crossings = 0, high = 0, armed = false;
    for (let i = 0; i < n; i++) {
      const v = arr[i];
      if (v >= mid) high++;
      if (i === 0) continue;
      const prev = arr[i - 1];
      if (prev < mid - hyst) armed = true;
      if (armed && prev <= mid && v > mid) {
        const frac = (mid - prev) / (v - prev);
        const t = ((i - 1) + frac) * dt;
        if (crossings === 0) firstCross = t;
        lastCross = t;
        crossings++;
        armed = false;
      }
    }
    const freq = crossings >= 2 && lastCross > firstCross ? (crossings - 1) / (lastCross - firstCross) : 0;
    const duty = vpp > 1e-4 ? (high / n) * 100 : 0;
    return { vmin, vmax, vpp, vmean, vrms, freq, duty };
  }

  function computeFFT(arr, dt, windowType) {
    let N = 1;
    while (N * 2 <= arr.length) N *= 2;
    if (N < 64) return null;

    const re = new Float64Array(N);
    const im = new Float64Array(N);
    let winSum = 0;
    for (let i = 0; i < N; i++) {
      let w = 1.0;
      if (windowType === "hann") w = 0.5 * (1 - Math.cos((2 * Math.PI * i) / (N - 1)));
      else if (windowType === "hamming") w = 0.54 - 0.46 * Math.cos((2 * Math.PI * i) / (N - 1));
      re[i] = arr[i] * w;
      winSum += w;
    }

    for (let i = 1, j = 0; i < N; i++) {
      let bit = N >> 1;
      for (; j & bit; bit >>= 1) j ^= bit;
      j ^= bit;
      if (i < j) {
        [re[i], re[j]] = [re[j], re[i]];
        [im[i], im[j]] = [im[j], im[i]];
      }
    }

    for (let len = 2; len <= N; len <<= 1) {
      const ang = (-2 * Math.PI) / len;
      const wlenRe = Math.cos(ang);
      const wlenIm = Math.sin(ang);
      for (let i = 0; i < N; i += len) {
        let wRe = 1, wIm = 0;
        for (let j = 0; j < len / 2; j++) {
          const uRe = re[i + j], uIm = im[i + j];
          const vRe = re[i + j + len / 2] * wRe - im[i + j + len / 2] * wIm;
          const vIm = re[i + j + len / 2] * wIm + im[i + j + len / 2] * wRe;
          re[i + j] = uRe + vRe;
          im[i + j] = uIm + vIm;
          re[i + j + len / 2] = uRe - vRe;
          im[i + j + len / 2] = uIm - vIm;
          const nRe = wRe * wlenRe - wIm * wlenIm;
          wIm = wRe * wlenIm + wIm * wlenRe;
          wRe = nRe;
        }
      }
    }

    const half = N / 2;
    const mags = new Float64Array(half);
    const scale = 2.0 / winSum;
    let peakIdx = 1, peakMag = 0;
    for (let k = 0; k < half; k++) {
      const m = Math.hypot(re[k], im[k]) * scale * (k === 0 ? 0.5 : 1.0);
      mags[k] = m;
      if (k >= 1 && m > peakMag) {
        peakMag = m;
        peakIdx = k;
      }
    }
    const df = 1.0 / (N * dt);
    return { mags, df, peakFreq: peakIdx * df, peakMag, nyquist: 0.5 / dt };
  }

  function resizeCanvas(canvas) {
    const dpr = window.devicePixelRatio || 1;
    const rect = canvas.getBoundingClientRect();
    const w = Math.max(1, Math.floor(rect.width * dpr));
    const h = Math.max(1, Math.floor(rect.height * dpr));
    if (canvas.width !== w || canvas.height !== h) {
      canvas.width = w;
      canvas.height = h;
    }
    return { w, h, dpr };
  }

  function renderScope() {
    const canvas = $("scopeCanvas");
    const { w, h, dpr } = resizeCanvas(canvas);
    const ctx = canvas.getContext("2d");
    const col = themeColors();
    ctx.clearRect(0, 0, w, h);

    // Graticule (10 x 8 divisions)
    ctx.strokeStyle = col.grid;
    ctx.lineWidth = 1;
    for (let i = 1; i < 10; i++) {
      const x = (i / 10) * w;
      ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, h); ctx.stroke();
    }
    for (let j = 1; j < 8; j++) {
      const y = (j / 8) * h;
      ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(w, y); ctx.stroke();
    }
    ctx.strokeStyle = col.axis;
    ctx.beginPath(); ctx.moveTo(0, h / 2); ctx.lineTo(w, h / 2); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(w / 2, 0); ctx.lineTo(w / 2, h); ctx.stroke();

    if (!lastFrame) return;
    const { dt, n, chA, chB, rangeA, rangeB, overflow } = lastFrame;
    const totalTime = dt * n;

    function drawTrace(arr, rangeV, color, offsetDiv) {
      if (!arr) return;
      ctx.strokeStyle = color;
      ctx.lineWidth = 1.6 * dpr;
      ctx.beginPath();
      const yCenter = h / 2 - (offsetDiv / 8) * h;
      const yScale = (h / 2) / rangeV;
      for (let i = 0; i < n; i++) {
        const x = (i / (n - 1)) * w;
        const y = yCenter - arr[i] * yScale;
        if (i === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      }
      ctx.stroke();
    }

    drawTrace(chA, rangeA, col.chA, displayOffset.A);
    drawTrace(chB, rangeB, col.chB, displayOffset.B);

    // Trigger markers (toggleable)
    if (showTriggerOverlay && serverState && serverState.trigger.mode !== "none") {
      const src = serverState.trigger.source;
      const rV = src === "A" ? rangeA : rangeB;
      const offD = src === "A" ? displayOffset.A : displayOffset.B;
      const trigY = h / 2 - (offD / 8) * h - (serverState.trigger.threshold / rV) * (h / 2);
      const trigX = (-serverState.trigger.delay / 100) * w;

      ctx.strokeStyle = col.trig;
      ctx.setLineDash([5 * dpr, 5 * dpr]);
      ctx.lineWidth = 1.2 * dpr;
      ctx.beginPath(); ctx.moveTo(0, trigY); ctx.lineTo(w, trigY); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(trigX, 0); ctx.lineTo(trigX, h); ctx.stroke();
      ctx.setLineDash([]);

      // Small trigger marker triangle on left edge
      ctx.fillStyle = col.trig;
      ctx.beginPath();
      ctx.moveTo(0, trigY - 5 * dpr);
      ctx.lineTo(9 * dpr, trigY);
      ctx.lineTo(0, trigY + 5 * dpr);
      ctx.closePath();
      ctx.fill();
    }

    // Cursors
    if (showCursors) {
      ctx.strokeStyle = col.cursor;
      ctx.lineWidth = 1.2 * dpr;
      ctx.setLineDash([4 * dpr, 4 * dpr]);
      for (const tx of [cursors.t1, cursors.t2]) {
        const x = tx * w;
        ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, h); ctx.stroke();
      }
      for (const vy of [cursors.v1, cursors.v2]) {
        const y = vy * h;
        ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(w, y); ctx.stroke();
      }
      ctx.setLineDash([]);

      const dtCur = Math.abs(cursors.t2 - cursors.t1) * totalTime;
      const fCur = dtCur > 0 ? 1 / dtCur : 0;
      const dvCur = Math.abs(cursors.v2 - cursors.v1) * (2 * rangeA);
      $("mC_dt").textContent = `Δt: ${fmtSI(dtCur, "s")}`;
      $("mC_freq").textContent = `1/Δt: ${fmtSI(fCur, "Hz")}`;
      $("mC_dv").textContent = `ΔV(A): ${fmtSI(dvCur, "V")}`;
    }

    const bits = (serverState && serverState.info && serverState.info.adc_bits) || "8";
    $("scopeOverlay").textContent =
      `${fmtSI(1 / dt, "S/s")} · ${n} pts · ${fmtSI(totalTime / 10, "s")}/div · ${bits}-bit · ${fps.toFixed(1)} FPS` +
      (overflow ? " · OVERFLOW!" : "");
  }

  function renderFFT() {
    if (!showFFT || !lastFrame) return;
    const canvas = $("fftCanvas");
    const { w, h, dpr } = resizeCanvas(canvas);
    const ctx = canvas.getContext("2d");
    const col = themeColors();
    ctx.clearRect(0, 0, w, h);

    const src = $("fftSource").value;
    const arr = src === "A" ? lastFrame.chA : lastFrame.chB;
    if (!arr) return;

    const fft = computeFFT(arr, lastFrame.dt, $("fftWindow").value);
    if (!fft) return;

    const scaleMode = $("fftScale").value;
    const { mags, peakFreq, peakMag, nyquist } = fft;
    const bins = mags.length;

    ctx.strokeStyle = col.grid;
    ctx.lineWidth = 1;
    for (let i = 1; i < 10; i++) {
      const x = (i / 10) * w;
      ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, h); ctx.stroke();
    }
    for (let j = 1; j < 4; j++) {
      const y = (j / 4) * h;
      ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(w, y); ctx.stroke();
    }

    ctx.strokeStyle = src === "A" ? col.chA : col.chB;
    ctx.lineWidth = 1.4 * dpr;
    ctx.beginPath();
    const maxLin = Math.max(peakMag * 1.15, 0.05);
    for (let k = 0; k < bins; k++) {
      const x = (k / (bins - 1)) * w;
      let norm;
      if (scaleMode === "dbv") {
        const db = 20 * Math.log10(Math.max(mags[k], 1e-6));
        norm = Math.max(0, Math.min(1, (db + 100) / 110));
      } else {
        norm = Math.max(0, Math.min(1, mags[k] / maxLin));
      }
      const y = h - norm * (h - 10 * dpr) - 4 * dpr;
      if (k === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    }
    ctx.stroke();

    const peakDb = 20 * Math.log10(Math.max(peakMag, 1e-6));
    $("fftPeak").textContent =
      `Peak: ${fmtSI(peakFreq, "Hz")} (${peakMag.toFixed(3)} V / ${peakDb.toFixed(1)} dBV) · Span 0–${fmtSI(nyquist, "Hz")}`;
  }

  function updateChannelMeas(prefix, s) {
    if (!s) {
      $(`${prefix}_vpp`).textContent = "Vpp:  —";
      $(`${prefix}_vrms`).textContent = "Vrms: —";
      $(`${prefix}_vmin`).textContent = "Min:  —";
      $(`${prefix}_vmax`).textContent = "Max:  —";
      $(`${prefix}_vmean`).textContent = "Mean: —";
      $(`${prefix}_freq`).textContent = "Freq: —";
      $(`${prefix}_duty`).textContent = "Duty: —";
      return;
    }
    $(`${prefix}_vpp`).textContent = `Vpp: ${s.vpp.toFixed(3)}V`;
    $(`${prefix}_vrms`).textContent = `Vrms:${s.vrms.toFixed(3)}V`;
    $(`${prefix}_vmin`).textContent = `Min:${fmtVoltFixed(s.vmin)}`;
    $(`${prefix}_vmax`).textContent = `Max:${fmtVoltFixed(s.vmax)}`;
    $(`${prefix}_vmean`).textContent = `Avg:${fmtVoltFixed(s.vmean)}`;
    $(`${prefix}_freq`).textContent = `Freq: ${fmtSI(s.freq, "Hz")}`;
    $(`${prefix}_duty`).textContent = `Duty: ${s.duty.toFixed(1)}%`;
  }

  function renderMeasurements() {
    if (!lastFrame) return;
    updateChannelMeas("mA", measure(lastFrame.chA, lastFrame.dt));
    updateChannelMeas("mB", measure(lastFrame.chB, lastFrame.dt));
  }

  function renderAll() {
    renderScope();
    renderFFT();
    renderMeasurements();
  }

  // Cursor dragging
  const scopeCanvas = $("scopeCanvas");
  scopeCanvas.addEventListener("pointerdown", (e) => {
    if (!showCursors) return;
    const rect = scopeCanvas.getBoundingClientRect();
    const nx = (e.clientX - rect.left) / rect.width;
    const ny = (e.clientY - rect.top) / rect.height;
    const dists = [
      ["t1", Math.abs(nx - cursors.t1)],
      ["t2", Math.abs(nx - cursors.t2)],
      ["v1", Math.abs(ny - cursors.v1)],
      ["v2", Math.abs(ny - cursors.v2)],
    ].sort((a, b) => a[1] - b[1]);
    if (dists[0][1] < 0.04) {
      cursors.dragging = dists[0][0];
      scopeCanvas.setPointerCapture(e.pointerId);
    }
  });
  scopeCanvas.addEventListener("pointermove", (e) => {
    if (!cursors.dragging) return;
    const rect = scopeCanvas.getBoundingClientRect();
    const nx = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
    const ny = Math.max(0, Math.min(1, (e.clientY - rect.top) / rect.height));
    cursors[cursors.dragging] = cursors.dragging.startsWith("t") ? nx : ny;
    renderScope();
  });
  scopeCanvas.addEventListener("pointerup", () => { cursors.dragging = null; });

  // Export helpers
  function downloadBlob(blob, filename) {
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function exportCSV() {
    if (!lastFrame) return;
    const { dt, n, chA, chB } = lastFrame;
    const rows = ["time_s,ch_a_V,ch_b_V"];
    for (let i = 0; i < n; i++) {
      rows.push(`${(i * dt).toExponential(8)},${chA ? chA[i].toFixed(6) : ""},${chB ? chB[i].toFixed(6) : ""}`);
    }
    downloadBlob(new Blob([rows.join("\n")], { type: "text/csv" }), `picoscope_${Date.now()}.csv`);
  }

  function exportNPY() {
    if (!lastFrame) return;
    const { dt, n, chA, chB } = lastFrame;
    const cols = [Float32Array.from({ length: n }, (_, i) => i * dt)];
    if (chA) cols.push(chA);
    if (chB) cols.push(chB);

    const shapeStr = `(${cols.length}, ${n})`;
    let headerDict = `{'descr': '<f4', 'fortran_order': False, 'shape': ${shapeStr}, }`;
    const preambleLen = 10;
    let pad = 64 - ((preambleLen + headerDict.length + 1) % 64);
    if (pad === 64) pad = 0;
    headerDict += " ".repeat(pad) + "\n";

    const headerBytes = new TextEncoder().encode(headerDict);
    const totalLen = preambleLen + headerBytes.length + cols.length * n * 4;
    const out = new Uint8Array(totalLen);
    out.set([0x93, 0x4e, 0x55, 0x4d, 0x50, 0x59, 0x01, 0x00], 0);
    new DataView(out.buffer).setUint16(8, headerBytes.length, true);
    out.set(headerBytes, 10);

    let off = 10 + headerBytes.length;
    for (const c of cols) {
      out.set(new Uint8Array(c.buffer, c.byteOffset, c.byteLength), off);
      off += c.byteLength;
    }
    downloadBlob(new Blob([out], { type: "application/octet-stream" }), `picoscope_${Date.now()}.npy`);
  }

  function exportPNG() {
    const canvas = $("scopeCanvas");
    canvas.toBlob((blob) => {
      if (blob) downloadBlob(blob, `picoscope_${Date.now()}.png`);
    });
  }

  // AWG formula & preview
  const AWG_PRESETS = {
    dual: "(Math.sin(x) + 0.5 * Math.sin(3 * x)) / 1.5",
    damped: "Math.exp(-x / 2.0) * Math.sin(5 * x)",
    sinc: "x === Math.PI ? 1 : Math.sin(6 * (x - Math.PI)) / (6 * (x - Math.PI))",
    am: "(0.5 + 0.5 * Math.cos(x)) * Math.sin(10 * x)",
  };

  function evalAwgFormula(numPts = 4096) {
    if (customAwgSamples) return customAwgSamples;
    const expr = $("awgFormula").value;
    const fn = new Function("x", "Math", `return (${expr});`);
    const out = new Array(numPts);
    let maxAbs = 1e-9;
    for (let i = 0; i < numPts; i++) {
      const x = (2 * Math.PI * i) / numPts;
      const v = Number(fn(x, Math)) || 0;
      out[i] = v;
      if (Math.abs(v) > maxAbs) maxAbs = Math.abs(v);
    }
    if (maxAbs > 1.0) {
      for (let i = 0; i < numPts; i++) out[i] /= maxAbs;
    }
    return out;
  }

  function drawAwgPreview() {
    const canvas = $("awgPreview");
    const ctx = canvas.getContext("2d");
    const col = themeColors();
    const w = canvas.width, h = canvas.height;
    ctx.clearRect(0, 0, w, h);
    ctx.strokeStyle = col.axis;
    ctx.beginPath(); ctx.moveTo(0, h / 2); ctx.lineTo(w, h / 2); ctx.stroke();
    try {
      const pts = evalAwgFormula(256);
      ctx.strokeStyle = "#22c55e";
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      for (let i = 0; i < pts.length; i++) {
        const x = (i / (pts.length - 1)) * w;
        const y = h / 2 - pts[i] * (h * 0.42);
        if (i === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      }
      ctx.stroke();
    } catch (_) {}
  }

  // Wire UI events
  $("btnRun").onclick = () => sendCmd({ cmd: "set_run", running: true });
  $("btnStop").onclick = () => sendCmd({ cmd: "set_run", running: false });
  $("btnSingle").onclick = () => sendCmd({ cmd: "single" });
  $("btnAuto").onclick = () => sendCmd({ cmd: "auto_setup" });
  $("btnFlash").onclick = () => sendCmd({ cmd: "flash_led" });
  $("btnTheme").onclick = () => applyTheme(theme === "dark" ? "light" : "dark");

  $("selTimebase").onchange = () =>
    sendCmd({ cmd: "set_timebase", timebase: Number($("selTimebase").value) });
  $("tbSlider").oninput = () => {
    if (!serverState || !serverState.timebases) return;
    const tbInfo = serverState.timebases[Number($("tbSlider").value)];
    if (tbInfo) {
      $("selTimebase").value = String(tbInfo.timebase);
      updateTimebaseWarning(tbInfo, Number($("selSamples").value));
    }
  };
  $("tbSlider").onchange = () => {
    if (!serverState || !serverState.timebases) return;
    const tbInfo = serverState.timebases[Number($("tbSlider").value)];
    if (tbInfo) sendCmd({ cmd: "set_timebase", timebase: tbInfo.timebase });
  };
  $("selSamples").onchange = () =>
    sendCmd({ cmd: "set_timebase", num_samples: Number($("selSamples").value) });

  $("btnFFT").onclick = () => {
    showFFT = !showFFT;
    $("btnFFT").classList.toggle("active", showFFT);
    $("fftWrap").classList.toggle("hidden", !showFFT);
    renderAll();
  };
  $("fftSource").onchange = renderFFT;
  $("fftWindow").onchange = renderFFT;
  $("fftScale").onchange = renderFFT;

  $("btnCursors").onclick = () => {
    showCursors = !showCursors;
    $("btnCursors").classList.toggle("active", showCursors);
    $("measCursors").classList.toggle("hidden", !showCursors);
    renderScope();
  };

  $("btnTrigVis").onclick = () => {
    showTriggerOverlay = !showTriggerOverlay;
    $("btnTrigVis").classList.toggle("active", showTriggerOverlay);
    $("btnTrigVis").textContent = showTriggerOverlay ? "Visible" : "Hidden";
    renderScope();
  };

  $("btnRecord").onclick = () => {
    if (!recording) {
      recordedFrames = [];
      recording = true;
      $("btnRecord").classList.add("btn-recording");
      $("btnRecord").textContent = "Stop Rec (0)";
    } else {
      recording = false;
      $("btnRecord").classList.remove("btn-recording");
      $("btnRecord").textContent = `Rec (${recordedFrames.length})`;
      if (recordedFrames.length > 0) {
        const rows = ["frame,time_s,ch_a_V,ch_b_V"];
        recordedFrames.forEach((f, idx) => {
          for (let i = 0; i < f.n; i++) {
            rows.push(`${idx},${(i * f.dt).toExponential(7)},${f.chA ? f.chA[i].toFixed(5) : ""},${f.chB ? f.chB[i].toFixed(5) : ""}`);
          }
        });
        downloadBlob(new Blob([rows.join("\n")], { type: "text/csv" }), `picoscope_recording_${Date.now()}.csv`);
      }
    }
  };

  $("btnExportCSV").onclick = exportCSV;
  $("btnExportNPY").onclick = exportNPY;
  $("btnExportPNG").onclick = exportPNG;

  function pushChannel(ch) {
    sendCmd({
      cmd: "set_channel",
      channel: ch,
      enabled: $(`ch${ch}Enable`).checked,
      range: $(`ch${ch}Range`).value,
      coupling: $(`ch${ch}Coupling`).value,
    });
  }
  ["A", "B"].forEach((ch) => {
    $(`ch${ch}Enable`).onchange = () => pushChannel(ch);
    $(`ch${ch}Range`).onchange = () => {
      const r = $(`ch${ch}Range`).value;
      const idx = RANGE_LIST.indexOf(r);
      if (idx >= 0) $(`ch${ch}RangeSlider`).value = String(idx);
      $(`ch${ch}RangeVal`).textContent = `±${r}`;
      pushChannel(ch);
    };
    $(`ch${ch}RangeSlider`).oninput = () => {
      const r = RANGE_LIST[Number($(`ch${ch}RangeSlider`).value)] || "2V";
      $(`ch${ch}Range`).value = r;
      $(`ch${ch}RangeVal`).textContent = `±${r}`;
    };
    $(`ch${ch}RangeSlider`).onchange = () => pushChannel(ch);
    $(`ch${ch}Coupling`).onchange = () => pushChannel(ch);
    $(`ch${ch}Offset`).oninput = () => {
      displayOffset[ch] = Number($(`ch${ch}Offset`).value);
      $(`ch${ch}OffVal`).textContent = `${displayOffset[ch].toFixed(1)} div`;
      renderScope();
    };
  });

  function pushTrigger() {
    $("trigDelayVal").textContent = `${$("trigDelay").value}%`;
    sendCmd({
      cmd: "set_trigger",
      mode: $("trigMode").value,
      source: $("trigSource").value,
      direction: $("trigDir").value,
      threshold: Number($("trigThresh").value),
      delay: Number($("trigDelay").value),
    });
  }
  ["trigMode", "trigSource", "trigDir", "trigThresh", "trigDelay"].forEach((id) => {
    $(id).onchange = pushTrigger;
  });
  $("trigDelay").oninput = () => { $("trigDelayVal").textContent = `${$("trigDelay").value}%`; };

  // Signal generator controls
  $("tabBuiltin").onclick = () => {
    awgMode = "builtin";
    $("tabBuiltin").classList.add("active");
    $("tabAWG").classList.remove("active");
    $("builtinExtras").classList.remove("hidden");
    $("sgWaveWrap").classList.remove("hidden");
    $("awgExtras").classList.add("hidden");
  };
  $("tabAWG").onclick = () => {
    awgMode = "arbitrary";
    $("tabAWG").classList.add("active");
    $("tabBuiltin").classList.remove("active");
    $("builtinExtras").classList.add("hidden");
    $("sgWaveWrap").classList.add("hidden");
    $("awgExtras").classList.remove("hidden");
    drawAwgPreview();
  };

  $("sgSweep").onchange = () => {
    $("sweepFields").classList.toggle("hidden", !$("sgSweep").checked);
  };

  function pushBuiltinSiggen() {
    sendCmd({
      cmd: "set_siggen",
      enabled: $("sgEnable").checked,
      mode: "builtin",
      wave: $("sgWave").value,
      freq: Number($("sgFreq").value),
      vpp: Number($("sgVpp").value),
      offset: Number($("sgOffset").value),
      sweep: $("sgSweep").checked,
      stop_freq: Number($("sgStopFreq").value),
      increment: Number($("sgInc").value),
      dwell: Number($("sgDwell").value),
    });
  }

  function pushArbitrarySiggen() {
    try {
      const samples = evalAwgFormula(4096);
      sendCmd({
        cmd: "set_siggen",
        enabled: $("sgEnable").checked,
        mode: "arbitrary",
        freq: Number($("sgFreq").value),
        vpp: Number($("sgVpp").value),
        offset: Number($("sgOffset").value),
        samples,
      });
    } catch (e) {
      alert("AWG formula error: " + e.message);
    }
  }

  $("sgVpp").onchange = () => {
    $("sgVppSlider").value = $("sgVpp").value;
    $("sgVppVal").textContent = `${Number($("sgVpp").value).toFixed(2)} Vpp`;
    if ($("sgEnable").checked) {
      if (awgMode === "arbitrary") pushArbitrarySiggen();
      else pushBuiltinSiggen();
    }
  };
  $("sgVppSlider").oninput = () => {
    const v = Number($("sgVppSlider").value);
    $("sgVpp").value = v.toFixed(2);
    $("sgVppVal").textContent = `${v.toFixed(2)} Vpp`;
  };
  $("sgVppSlider").onchange = () => {
    if ($("sgEnable").checked) {
      if (awgMode === "arbitrary") pushArbitrarySiggen();
      else pushBuiltinSiggen();
    }
  };

  $("sgEnable").onchange = () => {
    if (awgMode === "arbitrary") pushArbitrarySiggen();
    else pushBuiltinSiggen();
  };
  $("btnApplyBuiltin").onclick = () => {
    $("sgEnable").checked = true;
    pushBuiltinSiggen();
  };
  $("btnUploadAWG").onclick = () => {
    $("sgEnable").checked = true;
    pushArbitrarySiggen();
  };

  $("awgPreset").onchange = () => {
    const p = $("awgPreset").value;
    customAwgSamples = null;
    if (AWG_PRESETS[p]) $("awgFormula").value = AWG_PRESETS[p];
    drawAwgPreview();
  };
  $("awgFormula").oninput = () => {
    customAwgSamples = null;
    $("awgPreset").value = "custom";
    drawAwgPreview();
  };
  $("awgFile").onchange = (ev) => {
    const f = ev.target.files[0];
    if (!f) return;
    const reader = new FileReader();
    reader.onload = () => {
      const nums = String(reader.result)
        .split(/[\s,;]+/)
        .map(Number)
        .filter((x) => Number.isFinite(x))
        .slice(0, 4096);
      if (nums.length > 0) {
        const maxA = Math.max(...nums.map(Math.abs), 1e-9);
        customAwgSamples = maxA > 1 ? nums.map((x) => x / maxA) : nums;
        drawAwgPreview();
      }
    };
    reader.readAsText(f);
  };

  window.addEventListener("resize", renderAll);
  applyTheme(theme);
  const params = new URLSearchParams(location.search);
  if (params.get("fft") === "1") $("btnFFT").click();
  if (params.get("cursors") === "1") $("btnCursors").click();
  if (params.get("tab") === "awg") $("tabAWG").click();
  connect();
})();
