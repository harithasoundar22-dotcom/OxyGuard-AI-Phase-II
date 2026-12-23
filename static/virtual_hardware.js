/* ==========================================================================
   OxyGuard AI — Interactive Virtual Hardware Panel Client (SIMULATION ONLY)
   Sends all telemetry to the real Flask backend (/api/virtual-device/send)
   and updates the virtual OLED, LEDs, and buzzer strictly from the real
   HTTP JSON response (never faking readings, statuses, or AI results).
   ========================================================================== */

(function () {
    "use strict";

    const SCENARIOS_URL = "/api/virtual-device/scenarios";
    const SEND_URL = "/api/virtual-device/send";
    const REFILL_URL = "/api/tank/refill";
    const AUTO_STREAM_INTERVAL_MS = 3000;

    const FAULT_BITS = {
        oxygen_percent: 1,
        pressure_bar: 2,
        flow_lpm: 4,
        temperature_c: 8,
    };

    const CHANNEL_IDS = [
        "oxygen_percent",
        "pressure_bar",
        "flow_lpm",
        "temperature_c",
    ];

    const state = {
        simulationEnabled: true,
        isBusy: false,
        autoStreamTimer: null,
        soundMuted: true,
        audioCtx: null,
        activeScenario: null,
        stepCounter: 0,
        hasUnsentChanges: false,
        lastResponse: null,
    };

    function el(id) {
        return document.getElementById(id);
    }

    function escapeHtml(text) {
        return String(text)
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;")
            .replace(/'/g, "&#39;");
    }

    function refreshMainDashboard() {
        if (typeof window.fetchDashboard === "function") {
            window.fetchDashboard();
        }
        if (typeof window.fetchChart === "function") {
            const hrs = typeof window.getActiveChartHours === "function"
                ? window.getActiveChartHours()
                : 24;
            window.fetchChart(hrs);
        }
    }

    function setFeedback(message, kind) {
        const box = el("vhwFeedback");
        if (!box) return;
        box.textContent = message;
        box.className = "vhw-feedback" + (kind ? ` is-${kind}` : "");
    }

    function setPendingTag(unsent) {
        state.hasUnsentChanges = unsent;
        const tag = el("vhwPendingTag");
        if (!tag) return;
        if (unsent) {
            tag.textContent = "Unsent preview — click Send";
            tag.className = "vhw-pending-tag";
        } else if (state.lastResponse) {
            tag.textContent = "Synced with Flask";
            tag.className = "vhw-pending-tag is-synced";
        } else {
            tag.textContent = "Awaiting first send";
            tag.className = "vhw-pending-tag is-synced";
        }
    }

    function setControlsDisabled(disabled) {
        const sendBtn = el("vhwSendBtn");
        if (sendBtn) sendBtn.disabled = disabled || !state.simulationEnabled;

        const autoBtn = el("vhwAutoStreamBtn");
        if (autoBtn) autoBtn.disabled = !state.simulationEnabled;

        document.querySelectorAll(".vhw-scenario-btn").forEach((btn) => {
            btn.disabled = disabled || !state.simulationEnabled;
        });
    }

    function selectedWard() {
        const sel = el("vhwWardSelect");
        return sel && sel.value ? sel.value : "ICU";
    }

    function deviceIdForWard(ward) {
        return `VIRTUAL-ESP32-${ward.toUpperCase().replace(/\s+/g, "-")}-01`;
    }

    function readControlElementMap() {
        return {
            oxygen_percent: {
                range: el("vhwO2Slider"),
                num: null,
                val: el("vhwO2Val"),
                fault: el("vhwO2Fault"),
                wire: el("vhwWireO2"),
                pin: el("pinGpio34"),
                unit: "%",
                decimals: 1,
            },
            pressure_bar: {
                range: el("vhwPressureSlider"),
                num: null,
                val: el("vhwPressureVal"),
                fault: el("vhwPressureFault"),
                wire: el("vhwWirePressure"),
                pin: el("pinGpio35"),
                unit: " bar",
                decimals: 1,
            },
            flow_lpm: {
                range: el("vhwFlowSlider"),
                num: null,
                val: el("vhwFlowVal"),
                fault: el("vhwFlowFault"),
                wire: el("vhwWireFlow"),
                pin: el("pinGpio32"),
                unit: " L/m",
                decimals: 0,
            },
            temperature_c: {
                range: el("vhwTempSlider"),
                num: el("vhwTempNumber"),
                val: el("vhwTempVal"),
                fault: el("vhwTempFault"),
                wire: el("vhwWireTemp"),
                pin: el("pinGpio4"),
                unit: " °C",
                decimals: 1,
            },
        };
    }

    function updateInputPreviewUI() {
        const map = readControlElementMap();
        CHANNEL_IDS.forEach((channel) => {
            const c = map[channel];
            if (!c || !c.range) return;
            const faulted = Boolean(c.fault && c.fault.checked);
            c.range.disabled = faulted;
            if (c.num) c.num.disabled = faulted;

            if (faulted) {
                if (c.val) {
                    c.val.textContent = "FAULT/NULL";
                    c.val.className = "vhw-slider-val is-fault";
                }
                if (c.wire) c.wire.textContent = "NULL";
                const chip = c.wire ? c.wire.closest(".vhw-wire-chip") : null;
                if (chip) chip.classList.add("is-fault");
                if (c.pin) c.pin.classList.add("pin-fault");
                if (c.pin) c.pin.classList.remove("pin-active");
            } else {
                const rawNum = Number(c.range.value);
                const formatted = `${rawNum.toFixed(c.decimals)}${c.unit}`;
                if (c.val) {
                    c.val.textContent = formatted;
                    c.val.className = "vhw-slider-val";
                }
                if (c.num && document.activeElement !== c.num) {
                    c.num.value = rawNum.toFixed(c.decimals);
                }
                if (c.wire) c.wire.textContent = formatted;
                const chip = c.wire ? c.wire.closest(".vhw-wire-chip") : null;
                if (chip) chip.classList.remove("is-fault");
                if (c.pin) c.pin.classList.remove("pin-fault");
                if (c.pin) c.pin.classList.add("pin-active");
            }
        });
    }

    function syncControlsFromServerReading(reading) {
        if (!reading) return;
        const map = readControlElementMap();
        CHANNEL_IDS.forEach((channel) => {
            const c = map[channel];
            if (!c || !c.range) return;
            const v = reading[channel];
            if (v === null || v === undefined) {
                if (c.fault) c.fault.checked = true;
            } else {
                if (c.fault) c.fault.checked = false;
                c.range.value = String(v);
                if (c.num) c.num.value = Number(v).toFixed(c.decimals);
            }
        });
        updateInputPreviewUI();
    }

    function buildManualPayload() {
        const ward = selectedWard();
        const map = readControlElementMap();
        let faultMask = 0;
        const faultedChannels = [];
        const payload = {
            ward,
            device_id: deviceIdForWard(ward),
        };

        CHANNEL_IDS.forEach((channel) => {
            const c = map[channel];
            if (c && c.fault && c.fault.checked) {
                payload[channel] = null;
                faultMask |= FAULT_BITS[channel];
                faultedChannels.push(channel);
            } else if (c && c.range) {
                payload[channel] = Number(c.range.value);
            }
        });

        payload.fault_mask = faultMask;
        payload.faulted_channels = faultedChannels;
        return payload;
    }

    function fmtOledVal(val, suffix, decimals) {
        if (val === null || val === undefined) return "FAULT/NULL";
        return `${Number(val).toFixed(decimals)}${suffix}`;
    }

    function playAlertBeep() {
        if (state.soundMuted) return;
        try {
            const AudioCtx = window.AudioContext || window.webkitAudioContext;
            if (!AudioCtx) return;
            if (!state.audioCtx) state.audioCtx = new AudioCtx();
            if (state.audioCtx.state === "suspended") {
                state.audioCtx.resume().catch(() => {});
            }
            const osc = state.audioCtx.createOscillator();
            const gain = state.audioCtx.createGain();
            osc.type = "square";
            osc.frequency.value = 880;
            gain.gain.value = 0.05;
            osc.connect(gain);
            gain.connect(state.audioCtx.destination);
            osc.start();
            osc.stop(state.audioCtx.currentTime + 0.16);
        } catch (_err) {
            // Audio playback is optional and must never break UI state updates.
        }
    }

    function highlightScenarioButton(scenarioId) {
        document.querySelectorAll(".vhw-scenario-btn").forEach((btn) => {
            btn.classList.toggle("is-selected", btn.dataset.scenario === scenarioId);
        });
    }

    function renderIndicatorsFromServer(data) {
        const opStatus = data.operational_status || "Insufficient Sensor Data";
        const sensorHealth = data.sensor_health || "Unknown";
        const reading = data.reading || {};
        const anomaly = data.anomaly || {};
        const alerts = Array.isArray(data.alerts_triggered) ? data.alerts_triggered : [];

        // Keep buzzer consistent with firmware safety_local.cpp:
        // Active ONLY on Critical operational status or Critical threshold/anomaly alert
        // (silent on All Sensors Faulted / Insufficient Sensor Data).
        const hasCriticalOperationalAlert = alerts.some(
            (a) =>
                String(a.severity || "").toLowerCase() === "critical" &&
                String(a.category || "").toLowerCase() !== "sensor_fault"
        );
        const buzzerActive = opStatus === "Critical" || hasCriticalOperationalAlert;

        // LED DOM updates
        const ledGreen = el("vhwLedGreen");
        const ledYellow = el("vhwLedYellow");
        const ledRed = el("vhwLedRed");
        const buzzerEl = el("vhwBuzzer");
        const pinBuzzer = el("pinGpio25");
        const pinLed = el("pinGpio2");
        const chipStatus = el("esp32ChipStatus");

        ledGreen.className = "led-bulb led-green";
        ledYellow.className = "led-bulb led-yellow";
        ledRed.className = "led-bulb led-red";
        buzzerEl.className = "buzzer-disc";
        if (pinBuzzer) pinBuzzer.classList.remove("pin-alert");
        if (pinLed) pinLed.classList.remove("pin-alert", "pin-fault");

        let greenLabel = "OFF";
        let yellowLabel = "OFF";
        let redLabel = "OFF";
        let buzzerLabel = "OFF";

        if (opStatus === "Insufficient Sensor Data") {
            ledYellow.classList.add("is-fault-blink");
            yellowLabel = "FAULT BLINK";
            if (pinLed) pinLed.classList.add("pin-fault");
            if (chipStatus) chipStatus.textContent = "NO DATA";
        } else if (opStatus === "Critical") {
            ledRed.classList.add("is-on", "is-blink");
            redLabel = "ON (BLINK)";
            if (pinLed) pinLed.classList.add("pin-alert");
            if (chipStatus) chipStatus.textContent = "CRITICAL";
        } else if (opStatus === "Warning") {
            ledYellow.classList.add("is-on", "is-blink");
            yellowLabel = "ON (BLINK)";
            if (pinLed) pinLed.classList.add("pin-fault");
            if (chipStatus) chipStatus.textContent = "WARNING";
        } else {
            ledGreen.classList.add("is-on");
            greenLabel = "ON (SOLID)";
            if (chipStatus) chipStatus.textContent = "ONLINE";
            if (sensorHealth !== "Healthy") {
                ledYellow.classList.add("is-fault-blink");
                yellowLabel = "SENSOR FAULT";
                if (pinLed) pinLed.classList.add("pin-fault");
            }
        }

        if (buzzerActive) {
            buzzerEl.classList.add("is-active");
            buzzerLabel = state.soundMuted ? "ALARM (MUTED)" : "ALARM ON";
            if (pinBuzzer) pinBuzzer.classList.add("pin-alert");
            playAlertBeep();
        }

        el("vhwLedGreenState").textContent = greenLabel;
        el("vhwLedYellowState").textContent = yellowLabel;
        el("vhwLedRedState").textContent = redLabel;
        el("vhwBuzzerState").textContent = buzzerLabel;

        // Virtual OLED screen (strictly from server response)
        const opClass =
            opStatus === "Critical"
                ? "oled-status-crit"
                : opStatus === "Warning"
                    ? "oled-status-warn"
                    : opStatus === "Insufficient Sensor Data"
                        ? "oled-status-nodata"
                        : "oled-status-ok";

        const snsClass = sensorHealth === "Healthy" ? "oled-status-ok" : "oled-status-warn";
        const aiTag = anomaly.potential_leak
            ? "LEAK DETECT"
            : anomaly.confirmed_anomaly
                ? "AI ANOMALY"
                : opStatus === "Insufficient Sensor Data"
                    ? "AI BYPASSED"
                    : "AI READY";

        el("oledHeaderLeft").textContent = reading.device_id || deviceIdForWard(selectedWard());
        el("oledHeaderRight").textContent = reading.is_simulated ? "SIM" : "HW";

        el("oledBody").innerHTML = `
            <div class="oled-line"><span>O2 : ${escapeHtml(fmtOledVal(reading.oxygen_percent, "%", 1))}</span><span>P: ${escapeHtml(fmtOledVal(reading.pressure_bar, "b", 1))}</span></div>
            <div class="oled-line"><span>FLW: ${escapeHtml(fmtOledVal(reading.flow_lpm, "L/m", 0))}</span><span>T: ${escapeHtml(fmtOledVal(reading.temperature_c, "C", 1))}</span></div>
            <div class="oled-divider"></div>
            <div class="oled-line"><span>OP:</span><span class="${opClass}">${escapeHtml(opStatus.toUpperCase())}</span></div>
            <div class="oled-line"><span>SNS:</span><span class="${snsClass}">${escapeHtml(sensorHealth.toUpperCase())}</span></div>
            <div class="oled-line"><span>MODE: ${escapeHtml(aiTag)}</span><span>#${escapeHtml(data.reading_id ?? "-")}</span></div>
        `;

        const tsText = data.timestamp ? String(data.timestamp).slice(11, 19) + " UTC" : "--";
        el("oledFooterLeft").textContent = `ML: ${data.ml_mode || "--"}`;
        el("oledFooterRight").textContent = `RX: ${tsText}`;

        const boardId = el("esp32BoardId");
        if (boardId) {
            boardId.textContent = `${reading.device_id || deviceIdForWard(selectedWard())} • SIMULATED`;
        }
    }

    async function sendTelemetry(payload, { syncSliders = false, label = "Manual reading" } = {}) {
        if (state.isBusy || !state.simulationEnabled) return;
        state.isBusy = true;
        setControlsDisabled(true);
        setFeedback(`Sending ${label} to Flask backend (/api/virtual-device/send)...`, "loading");

        try {
            const resp = await fetch(SEND_URL, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(payload),
            });
            const data = await resp.json().catch(() => ({}));

            if (!resp.ok) {
                const detail =
                    (Array.isArray(data.errors) && data.errors.join(" ")) ||
                    data.message ||
                    `HTTP ${resp.status}`;
                setFeedback(`Backend rejected reading: ${detail}`, "error");
                if (resp.status === 403) {
                    state.simulationEnabled = false;
                    stopAutoStream();
                }
                return;
            }

            state.lastResponse = data;
            if (syncSliders && data.reading) {
                syncControlsFromServerReading(data.reading);
            }
            renderIndicatorsFromServer(data);
            setPendingTag(false);

            const alertCount = Array.isArray(data.alerts_triggered) ? data.alerts_triggered.length : 0;
            setFeedback(
                `Saved reading #${data.reading_id} (SIMULATED) • Status: ${data.operational_status} • Sensor Health: ${data.sensor_health} • Alerts triggered: ${alertCount}.`,
                data.operational_status === "Critical" ? "error" : "ok"
            );
            refreshMainDashboard();
        } catch (err) {
            setFeedback(`Network error communicating with Flask: ${err.message || err}`, "error");
            stopAutoStream();
        } finally {
            state.isBusy = false;
            setControlsDisabled(false);
        }
    }

    function sendManualNow() {
        state.activeScenario = null;
        highlightScenarioButton(null);
        const payload = buildManualPayload();
        sendTelemetry(payload, { syncSliders: false, label: `manual reading (${payload.ward})` });
    }

    function triggerScenario(scenarioId, scenarioLabel) {
        state.activeScenario = scenarioId;
        state.stepCounter += 1;
        highlightScenarioButton(scenarioId);
        const ward = selectedWard();
        sendTelemetry(
            {
                scenario: scenarioId,
                ward,
                device_id: deviceIdForWard(ward),
                step: state.stepCounter,
            },
            { syncSliders: true, label: `scenario "${scenarioLabel}" (${ward})` }
        );
    }

    function toggleAutoStream() {
        const btn = el("vhwAutoStreamBtn");
        if (state.autoStreamTimer) {
            stopAutoStream();
            return;
        }
        if (!state.simulationEnabled) return;
        state.autoStreamTimer = window.setInterval(() => {
            if (state.isBusy) return;
            if (state.activeScenario) {
                state.stepCounter += 1;
                const ward = selectedWard();
                sendTelemetry(
                    {
                        scenario: state.activeScenario,
                        ward,
                        device_id: deviceIdForWard(ward),
                        step: state.stepCounter,
                    },
                    { syncSliders: true, label: `auto-stream (${state.activeScenario})` }
                );
            } else {
                sendTelemetry(buildManualPayload(), {
                    syncSliders: false,
                    label: "auto-stream manual reading",
                });
            }
        }, AUTO_STREAM_INTERVAL_MS);

        if (btn) {
            btn.textContent = "Auto-Stream: ON (3s)";
            btn.classList.add("vhw-btn-active");
        }
        setFeedback("Auto-Stream enabled (every 3 seconds, SIMULATED).", "loading");
    }

    function stopAutoStream() {
        if (state.autoStreamTimer) {
            window.clearInterval(state.autoStreamTimer);
            state.autoStreamTimer = null;
        }
        const btn = el("vhwAutoStreamBtn");
        if (btn) {
            btn.textContent = "Auto-Stream: OFF";
            btn.classList.remove("vhw-btn-active");
        }
    }

    function toggleSound() {
        state.soundMuted = !state.soundMuted;
        const btn = el("vhwMuteBtn");
        if (btn) {
            btn.textContent = state.soundMuted ? "Sound: MUTED" : "Sound: UNMUTED";
            btn.classList.toggle("vhw-btn-active", !state.soundMuted);
        }
        if (state.lastResponse) {
            renderIndicatorsFromServer(state.lastResponse);
        }
    }

    function renderScenarioButtons(scenarios) {
        const container = el("vhwScenarioGrid");
        if (!container) return;
        container.innerHTML = "";
        scenarios.forEach((sc) => {
            const btn = document.createElement("button");
            btn.type = "button";
            btn.className = "vhw-btn vhw-scenario-btn";
            if (sc.id === "leak" || sc.id === "purity_drop" || sc.id === "overheat" || sc.id === "all_faulted") {
                btn.classList.add("vhw-btn-danger-outline");
            }
            btn.dataset.scenario = sc.id;
            btn.textContent = sc.label;
            btn.addEventListener("click", () => triggerScenario(sc.id, sc.label));
            container.appendChild(btn);
        });
    }

    async function handleRefillTank() {
        const btn = el("refillTankBtn");
        const msg = el("supplyFeedback");
        if (btn) btn.disabled = true;
        if (msg) msg.textContent = "Refilling simulated tank via POST /api/tank/refill...";

        try {
            const resp = await fetch(REFILL_URL, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({}),
            });
            const data = await resp.json().catch(() => ({}));
            if (!resp.ok) {
                if (msg) msg.textContent = `Refill failed: ${data.message || resp.status}`;
                return;
            }
            const liters = data.tank ? data.tank.available_liters : "full";
            if (msg) msg.textContent = `Simulated tank refilled to ${liters} L.`;
            refreshMainDashboard();
        } catch (err) {
            if (msg) msg.textContent = `Network error refilling tank: ${err.message || err}`;
        } finally {
            if (btn) btn.disabled = false;
        }
    }

    async function loadScenariosAndWards() {
        try {
            const resp = await fetch(SCENARIOS_URL);
            const data = await resp.json();
            state.simulationEnabled = Boolean(data.simulation_mode);

            const wardSelect = el("vhwWardSelect");
            if (wardSelect && Array.isArray(data.wards) && data.wards.length) {
                const prev = wardSelect.value;
                wardSelect.innerHTML = data.wards
                    .map((w) => `<option value="${escapeHtml(w)}">${escapeHtml(w)}</option>`)
                    .join("");
                if (data.wards.includes(prev)) wardSelect.value = prev;
            }

            if (Array.isArray(data.scenarios)) {
                renderScenarioButtons(data.scenarios);
            }

            if (!state.simulationEnabled) {
                setControlsDisabled(true);
                setFeedback(
                    "SIMULATION_MODE is disabled on the Flask server. Virtual hardware controls are locked.",
                    "error"
                );
            } else {
                setControlsDisabled(false);
                setFeedback(
                    "Ready. Click any scenario button or adjust sliders and click Send Reading to get a live Flask response.",
                    ""
                );
            }
        } catch (err) {
            setFeedback(`Could not load scenario metadata: ${err.message || err}`, "error");
        }
    }

    function bindEvents() {
        const map = readControlElementMap();
        CHANNEL_IDS.forEach((channel) => {
            const c = map[channel];
            if (!c) return;
            if (c.range) {
                c.range.addEventListener("input", () => {
                    state.activeScenario = null;
                    highlightScenarioButton(null);
                    updateInputPreviewUI();
                    setPendingTag(true);
                });
            }
            if (c.num) {
                c.num.addEventListener("input", () => {
                    const parsed = Number(c.num.value);
                    if (Number.isFinite(parsed)) {
                        c.range.value = String(parsed);
                        state.activeScenario = null;
                        highlightScenarioButton(null);
                        updateInputPreviewUI();
                        setPendingTag(true);
                    }
                });
            }
            if (c.fault) {
                c.fault.addEventListener("change", () => {
                    state.activeScenario = null;
                    highlightScenarioButton(null);
                    updateInputPreviewUI();
                    setPendingTag(true);
                });
            }
        });

        const wardSelect = el("vhwWardSelect");
        if (wardSelect) {
            wardSelect.addEventListener("change", () => {
                const boardId = el("esp32BoardId");
                if (boardId) {
                    boardId.textContent = `${deviceIdForWard(selectedWard())} • SIMULATED`;
                }
                setPendingTag(true);
            });
        }

        const sendBtn = el("vhwSendBtn");
        if (sendBtn) sendBtn.addEventListener("click", sendManualNow);

        const autoBtn = el("vhwAutoStreamBtn");
        if (autoBtn) autoBtn.addEventListener("click", toggleAutoStream);

        const muteBtn = el("vhwMuteBtn");
        if (muteBtn) muteBtn.addEventListener("click", toggleSound);

        const refillBtn = el("refillTankBtn");
        if (refillBtn) refillBtn.addEventListener("click", handleRefillTank);
    }

    function init() {
        if (!el("section-virtual-hw")) return;
        updateInputPreviewUI();
        setPendingTag(false);
        bindEvents();
        loadScenariosAndWards();
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", init);
    } else {
        init();
    }
})();
