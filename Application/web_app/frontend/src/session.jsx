import { createElement as h } from "react";
import { createApi } from "./api.js";
import {
  Vocabulary,
  DailyWords,
  Tokens,
  HistoryRows,
  VoiceOptions,
  LiveTrials,
  RuleResults,
  SignClips,
  WordNotice,
} from "./collections.jsx";

export function startSession(runtime) {
  const { nodes, read, on, fire, domain } = runtime;
  const abort = new AbortController();
  const client = createApi(abort.signal);
  const timeouts = new Set();
  const intervals = new Set();
  const update = (id, patch) => {
    if (!abort.signal.aborted) runtime.update(id, patch);
  };
  const flag = (id, name, enabled) => {
    if (!abort.signal.aborted) runtime.flag(id, name, enabled);
  };
  const setDomain = (patch) => {
    if (!abort.signal.aborted) runtime.setDomain(patch);
  };
  function setTimeout(fn, delay) {
    if (abort.signal.aborted) return;
    const handle = window.setTimeout(() => {
      timeouts.delete(handle);
      fn();
    }, delay);
    timeouts.add(handle);
    return handle;
  }
  function clearTimeout(handle) {
    window.clearTimeout(handle);
    timeouts.delete(handle);
  }
  function setInterval(fn, delay) {
    if (abort.signal.aborted) return;
    const handle = window.setInterval(fn, delay);
    intervals.add(handle);
    return handle;
  }
  function clearInterval(handle) {
    window.clearInterval(handle);
    intervals.delete(handle);
  }
  function clearAudioSource() {
    nodes.get("dfrMicPlayback")?.removeAttribute("src");
    update("dfrMicPlayback", { src: undefined });
  }

  const initialLabels = [
    "GO",
    "HELLO",
    "I",
    "SCHOOL",
    "THANK_YOU",
    "TOMORROW",
    "WHERE",
    "YOU",
  ];
  const dailyWords = [
    "FOOD",
    "WATER",
    "EAT",
    "DRINK",
    "HUNGRY",
    "MEDICINE",
    "SICK",
    "PAIN",
    "HELP",
    "YES",
    "NO",
    "MOTHER",
    "FATHER",
    "NEED",
    "WANT",
    "SLEEP",
    "DOCTOR",
    "TOILET",
    "BATHROOM",
    "FEVER",
    "THIRSTY",
    "TIRED",
    "PLEASE",
    "STOP",
    "WAIT",
    "HOME",
    "EMERGENCY",
  ];

  setDomain({
    page: "signPage",
    labels: initialLabels,
    glosses: [],
    history: [],
    tests: Object.fromEntries(
      initialLabels.map((x) => [
        x,
        { status: "Not tested", actual: null, trials: [] },
      ]),
    ),
    stream: null,
    streamSource: null,
    stableCandidate: null,
    recognitionOn: false,
    activeTest: null,
    currentSentence: null,
    currentSentenceComplete: false,
    finishedMessage: "",
    dfrMicDurationMs: 3000,
    recognitionPaused: false,
    recognitionBase: "",
    lastSpokenMessage: "",
    signAssets: {},
  });
  let speechRec = null,
    pollTimer = null,
    autoCaptureBusy = false,
    lastAgeContext = "";
  function toast(message) {
    update("toast", { text: message });
    flag("toast", "show", true);
    clearTimeout(toast.timer);
    toast.timer = setTimeout(() => flag("toast", "show", false), 2600);
  }
  async function api(path, body) {
    if (path === "/api/compose")
      body = {
        ...(body || {}),
        age_style: read("audience", "value") || "age",
        audience_override: read("audienceAge", "value") || "auto",
      };
    const data = await client.post(path, body);
    if (path === "/api/compose" && data.supported)
      update("styleLabel", {
        text:
          data.age_style === "age"
            ? `${data.age_group} wording · ${data.age_source}`
            : data.age_style === "simple"
              ? "Simple and direct"
              : data.age_style === "detailed"
                ? "More context"
                : "Everyday wording",
      });
    return data;
  }
  async function getApi(path) {
    const data = await client.get(path);
    if (path === "/api/state") {
      const context = data.age_locked
        ? `${data.age_estimate ?? "unknown"}:${data.age_samples}`
        : "calibrating";
      if (context !== lastAgeContext) {
        lastAgeContext = context;
        update("ageWordingNote", {
          text:
            data.age_locked && data.age_estimate != null
              ? `Age-aware wording is using a rough ${data.age_estimate < 13 ? "Child" : data.age_estimate < 20 ? "Teenager" : data.age_estimate < 60 ? "Adult" : "Senior"} estimate. Examples: “I will go to school tomorrow.” → “I’ll go to school tomorrow.”; “Hello. Take medicine, then eat food.” → “Hi. Take medicine, then eat food.” Only reviewed equivalent wording is used.`
              : "Age is unknown or still calibrating; everyday wording is used. Example: I TOMORROW SCHOOL GO → “I will go to school tomorrow.” For a child/senior style: “Hello. Take medicine, then eat food.” → “Hi. Take medicine, then eat food.”",
        });
        if (data.age_locked && domain().glosses.length)
          setTimeout(() => render(), 0);
      }
    }
    return data;
  }
  function audioStatus(text, state = "") {
    update("dfrSpeakerTestStatus", { text: text });
    flag("dfrSpeakerTestStatus", "ok", state === "ok");
    flag("dfrSpeakerTestStatus", "warn", state === "warn");
  }
  async function refreshAudioStatus() {
    try {
      const r = await api("/api/audio/settings", {});
      const settings = r.settings || {};
      const allowed = ["laptop", "dfr1154", "both", "text"];
      update("audioModeA", {
        value: allowed.includes(settings.direction_a)
          ? settings.direction_a
          : "laptop",
      });
      update("audioModeB", {
        value: allowed.includes(settings.direction_b)
          ? settings.direction_b
          : "dfr1154",
      });
      await refreshDfrSpeakerTestUrl();
    } catch (e) {
      audioStatus("Audio routing settings unavailable: " + e.message, "warn");
    }
  }
  async function persistAudioSettings() {
    try {
      await api("/api/audio/settings", {
        direction_a: read("audioModeA", "value"),
        direction_b: read("audioModeB", "value"),
      });
    } catch (e) {
      audioStatus("Could not save output settings: " + e.message, "warn");
    }
  }
  function routeAudio(direction, message) {
    const text = String(message || "").trim();
    if (!text) return;
    const mode = read(direction === "a" ? "audioModeA" : "audioModeB", "value");
    const language =
      direction === "a"
        ? read("recognitionLanguage", "value")
        : read("ttsLanguage", "value");
    if (mode === "text") {
      audioStatus("Text-only selected. No audio was sent.");
      return;
    }
    if (mode === "laptop" || mode === "both") speakText(text, language);
    if (mode === "dfr1154" || mode === "both")
      audioStatus(
        "DFR1154 sentence TTS is paused until the standalone I²S speaker test is physically confirmed. Use the laptop output for now; the test controls are below.",
        "warn",
      );
  }
  on("audioModeA", "change", persistAudioSettings);
  on("audioModeB", "change", persistAudioSettings);
  on("audioSpeakTranscript", "click", () => {
    const text = (
      read("speechSource", "value") === "esp32"
        ? read("dfrSpeechText", "value")
        : read("speechText", "value")
    ).trim();
    if (!text)
      return audioStatus("No recognized transcript is ready to speak.", "warn");
    routeAudio("a", text);
  });
  async function refreshDfrSpeakerTestUrl() {
    try {
      const data = await getApi("/api/speaker/test-url");
      update("dfrSpeakerTestUrl", { value: data.test_audio_url || "" });
      update("dfrSpeakerTestInfo", {
        text: data.message || "Test audio URL ready.",
      });
      try {
        const base = read("speakerBase", "value").trim();
        if (!base) throw new Error("DFR1154 address not set");
        const board = new URL(base);
        board.port = "81";
        board.pathname = "/";
        board.search = "";
        update("openDfrSpeakerTest", { href: board.href });
        update("openDfrSpeakerTest", { ["aria-disabled"]: undefined });
      } catch (e) {
        update("openDfrSpeakerTest", { href: "#" });
        update("openDfrSpeakerTest", { ["aria-disabled"]: "true" });
        update("dfrSpeakerTestInfo", {
          text:
            read("dfrSpeakerTestInfo", "text") +
            " Set the current DFR1154 IP in the Sign → Speech speaker address first.",
        });
      }
    } catch (e) {
      update("dfrSpeakerTestUrl", { value: "" });
      update("dfrSpeakerTestInfo", {
        text: "Could not prepare the laptop test URL: " + e.message,
      });
    }
  }
  on("refreshDfrSpeakerTestUrl", "click", refreshDfrSpeakerTestUrl);
  on("copyDfrSpeakerTestUrl", "click", async () => {
    const value = read("dfrSpeakerTestUrl", "value");
    if (!value)
      return audioStatus("No laptop WAV URL is available yet.", "warn");
    try {
      await navigator.clipboard.writeText(value);
      audioStatus(
        "Known test WAV URL copied. Open the DFR1154 test page and paste it there.",
        "ok",
      );
    } catch (e) {
      nodes.get("dfrSpeakerTestUrl")?.select();
      audioStatus("Select and copy the URL shown in the field.", "warn");
    }
  });
  update("audioModeA", { value: "laptop" });
  update("audioModeB", { value: "dfr1154" });
  refreshAudioStatus();
  function chip(id, text, state = "") {
    update(id, { tail: text });
    flag(id, "ok", state === "ok");
    flag(id, "warn", state === "warn");
  }
  function setStep(n) {
    for (let i = 1; i <= 4; i++)
      flag("step-" + i, "active", i === Math.min(n, 4));
  }
  for (const page of ["signPage", "speechPage", "testPage"])
    on("tab-" + page, "click", () => {
      for (const target of ["signPage", "speechPage", "testPage"]) {
        flag("tab-" + target, "active", target === page);
        flag(target, "active", target === page);
      }
      setDomain({ page });
    });
  const storedTheme = localStorage.getItem("signa-theme");
  const savedTheme = [
    "dark",
    "light",
    "high-contrast",
    "aurora",
    "calm",
    "colorful",
  ].includes(storedTheme)
    ? storedTheme
    : "light";
  if (savedTheme !== storedTheme)
    localStorage.setItem("signa-theme", savedTheme);
  update("themeSelect", { value: savedTheme });
  document.body.dataset.theme = savedTheme;
  on("themeSelect", "change", () => {
    document.body.dataset.theme = read("themeSelect", "value");
    localStorage.setItem("signa-theme", read("themeSelect", "value"));
  });
  on("saveAgeDuration", "click", async () => {
    const seconds = Number(read("ageDuration", "value"));
    update("saveAgeDuration", { disabled: true });
    try {
      const r = await api("/api/settings/age", { age_seconds: seconds });
      update("ageDurationStatus", {
        text: `Saved · ${r.age_seconds} seconds · applies to the next calibration.`,
      });
      toast("Age calibration duration saved.");
    } catch (e) {
      update("ageDurationStatus", { text: "Save failed · " + e.message });
      toast("Could not save age duration: " + e.message);
    } finally {
      update("saveAgeDuration", { disabled: false });
    }
  });
  function renderVocabulary() {
    update("labels", { content: h(Vocabulary, { labels: domain().labels }) });
    update("liveVocabTitle", {
      text: `Live model vocabulary · ${domain().labels.length} trained signs`,
    });
    const trainedDaily = dailyWords.filter((word) =>
      domain().labels.includes(word),
    );
    const manualDaily = dailyWords.filter(
      (word) => !domain().labels.includes(word),
    );
    update("dailyVocabTitle", {
      text: `Daily-life words · ${trainedDaily.length} live-trained · ${manualDaily.length} sentence-only`,
    });
    update("dailyWordsHint", {
      text: "Tap a word to add it manually. “Sentence-only” words are composer options and are not recognized by the camera unless a trained model label marks them live-trained.",
    });
    update("dailyWords", {
      content: h(DailyWords, {
        words: dailyWords,
        labels: domain().labels,
        add: (word) => {
          setDomain({
            glosses: [...domain().glosses, word],
            finishedMessage: "",
          });
          render();
          setStep(3);
        },
      }),
    });
    const evaluation = domain().evaluation;
    if (evaluation?.test_accuracy != null) {
      const percent = (100 * evaluation.test_accuracy).toFixed(1);
      update("modelNoticeText", {
        text: `${domain().labels.length} trained signs, including ${trainedDaily.length} daily-life words. Held-out test accuracy: ${percent}% across ${evaluation.test_clips} clips from ${evaluation.test_signers} unseen signers; live camera accuracy has not been measured. Webcam frames stay in memory and are not saved.`,
      });
    } else
      update("modelNoticeText", {
        text: `${domain().labels.length} signs are loaded in the live model. Webcam frames stay in memory and are not saved.`,
      });
    update("liveTestTitle", {
      text: `Live camera tests · ${domain().labels.length} model labels`,
    });
    update("modelEvaluation", {
      text:
        evaluation?.test_accuracy != null
          ? `Live classifier: ${domain().labels.length} labels · held-out accuracy ${(100 * evaluation.test_accuracy).toFixed(1)}% (${evaluation.test_clips} clips, ${evaluation.test_signers} unseen signers).`
          : `Live classifier: ${domain().labels.length} labels · evaluation report unavailable.`,
    });
  }
  renderVocabulary();
  function updateCameraMode() {
    const local = read("cameraSource", "value") === "webcam";
    update("wifiCameraControls", { hidden: local });
    update("cameraNote", {
      text: local
        ? "Laptop webcam runs locally; frames are not saved."
        : "Wi-Fi camera frames are proxied through this computer and are not saved.",
    });
    update("camStatusLabel", {
      text: local ? "Laptop webcam" : "Wi-Fi live stream",
    });
    inferSpeakerBase();
  }
  on("cameraSource", "change", () => {
    updateCameraMode();
    inferSpeakerBase();
    update("cameraAddressStatus", {
      text:
        read("cameraSource", "value") === "webcam"
          ? "Laptop webcam selected"
          : "Wi-Fi stream selected",
    });
  });
  updateCameraMode();

  on("testCameraBtn", "click", async () => {
    const url = read("streamUrl", "value").trim();
    if (!/^https?:\/\//i.test(url)) {
      toast("Enter a valid private camera /stream URL first.");
      return;
    }
    update("testCameraBtn", { disabled: true });
    update("testCameraBtn", { text: "Testing…" });
    update("cameraAddressStatus", {
      text: "Checking one camera status request…",
    });
    try {
      const r = await getApi(
        "/api/settings/camera-test?stream_url=" + encodeURIComponent(url),
      );
      update("cameraAddressStatus", {
        text: r.connected
          ? `Camera responding · ${r.width || "?"}×${r.height || "?"}`
          : r.status || r.error || "Camera did not respond",
      });
      if (r.connected) toast("Camera status endpoint responded.");
      else toast(r.error || r.status || "Camera is unavailable.");
    } catch (e) {
      update("cameraAddressStatus", {
        text: "Camera test failed · " + e.message,
      });
      toast("Camera test failed: " + e.message);
    } finally {
      update("testCameraBtn", { disabled: false });
      update("testCameraBtn", { text: "Test connection" });
    }
  });

  async function startSelectedCamera() {
    const source = read("cameraSource", "value");
    const url =
      source === "webcam" ? "webcam://0" : read("streamUrl", "value").trim();
    if (source === "mjpeg" && !/^https?:\/\//i.test(url)) {
      toast("Enter the Wi-Fi camera /stream URL.");
      return false;
    }
    setDomain({ stream: url });
    setDomain({ streamSource: source });
    let previewRetries = 0;
    on("networkStream", "error", () => {
      if (!domain().stream) return;
      if (previewRetries++ < 30) {
        update("camStatusLabel", { text: "Waiting for local preview…" });
        setTimeout(() => {
          if (domain().stream)
            update("networkStream", {
              src: "/api/preview.mjpeg?retry=" + Date.now(),
            });
        }, 700);
        return;
      }
      update("camStatusLabel", { text: "Preview unavailable" });
      update("liveText", { text: "Preview failed" });
      toast(
        "Camera preview is unavailable. Check the camera source and diagnostics.",
      );
    });
    on("networkStream", "load", () => {
      flag("preview", "active", true);
      flag("livePill", "on", true);
      update("liveText", { text: "Camera connected" });
      update("camStatusLabel", {
        text: source === "webcam" ? "Laptop webcam" : "Wi-Fi live stream",
      });
    });
    update("cameraBtn", { disabled: true });
    update("cameraBtn", { text: "Starting…" });
    try {
      const state = await api("/api/start", {
        stream_url: url,
        camera_source: source,
      });
      setDomain({ recognitionOn: state.running });
      update("networkStream", { src: "/api/preview.mjpeg" });
      update("cameraBtn", { text: "Disconnect camera" });
      update("recordTitle", { text: "Loading trackers and age models" });
      update("recordHelp", {
        text: "Frames are processed in memory; no video files are written.",
      });
      chip("cameraStatus", "Camera · connecting", "warn");
      pollTimer = setInterval(pollState, 800);
      pollState();
      return true;
    } catch (e) {
      update("networkStream", { ["src"]: undefined });
      setDomain({ stream: null });
      setDomain({ streamSource: null });
      update("cameraBtn", { text: "Connect camera" });
      update("recordTitle", { text: "Camera unavailable" });
      const staleWebcamService =
        source === "webcam" && /HTTP\(S\)|stream URL/i.test(e.message);
      const message = staleWebcamService
        ? "The local app service is still running an older version. Stop its server with Ctrl+C, then restart it using the updated run_webapp.py command shown in web_app/README.md."
        : e.message;
      update("recordHelp", { text: message });
      toast("Could not start camera: " + message);
      return false;
    } finally {
      update("cameraBtn", { disabled: false });
    }
  }
  on("cameraBtn", "click", async () => {
    if (domain().stream) {
      try {
        await api("/api/stop");
      } catch (e) {}
      clearInterval(pollTimer);
      pollTimer = null;
      setDomain({ recognitionOn: false });
      update("networkStream", { ["src"]: undefined });
      setDomain({ stream: null });
      setDomain({ streamSource: null });
      flag("preview", "active", false);
      flag("livePill", "on", false);
      update("liveText", { text: "Camera off" });
      update("cameraBtn", { text: "Connect camera" });
      update("recordState", { text: "Stopped" });
      update("recordTitle", { text: "Waiting for live camera" });
      update("recordHelp", {
        text: "Camera and model stopped; memory window cleared.",
      });
      update("ageValue", { text: "Waiting" });
      update("ageDesc", { text: "Connect camera to begin calibration." });
      update("timerText", { text: "—" });
      update("recalibrateAgeBtn", { disabled: true });
      chip("cameraStatus", "Camera · disconnected");
      update("recalibrateAgeBtn", { disabled: true });
      update("audienceAge", { value: "auto" });
      diag("diagCamera", "Disconnected", "warn");
      setCandidate(null);
      return;
    }
    await startSelectedCamera();
  });
  on("saveCameraBtn", "click", async () => {
    const source = read("cameraSource", "value"),
      url = read("streamUrl", "value").trim();
    if (source === "mjpeg" && !/^https?:\/\//i.test(url)) {
      toast("Enter the Wi-Fi camera /stream URL.");
      return;
    }
    const previous = domain().stream,
      previousSource = domain().streamSource;
    try {
      await api("/api/settings/camera", {
        stream_url: url,
        camera_source: source,
      });
      update("cameraAddressStatus", { text: "Saved" });
      if (
        previous &&
        (previous !== (source === "webcam" ? "webcam://0" : url) ||
          previousSource !== source)
      ) {
        await api("/api/stop");
        clearInterval(pollTimer);
        pollTimer = null;
        setDomain({ recognitionOn: false });
        update("networkStream", { ["src"]: undefined });
        flag("preview", "active", false);
        flag("livePill", "on", false);
        setDomain({ stream: null });
        setDomain({ streamSource: null });
        update("cameraBtn", { text: "Connect camera" });
      }
      if (!domain().stream) {
        const connected = await startSelectedCamera();
        update("cameraAddressStatus", {
          text: connected
            ? "Saved · connecting"
            : "Saved · camera not connected",
        });
      } else toast("Camera settings saved.");
    } catch (e) {
      update("cameraAddressStatus", { text: "Save failed" });
      toast("Could not save or connect: " + e.message);
    }
  });
  on("skipAgeBtn", "click", async () => {
    try {
      await api("/api/age/skip");
      toast("Age skipped; continuing with Unknown.");
    } catch (e) {
      toast(e.message);
    }
  });
  on("recalibrateAgeBtn", "click", async () => {
    try {
      update("recalibrateAgeBtn", { disabled: true });
      update("ageDesc", {
        text: "Restarting YOLO + MiVOLO calibration. Hold still for about 15 seconds.",
      });
      await api("/api/age/recalibrate");
      toast(
        "Age recalibration started; the sign model will resume after it locks.",
      );
    } catch (e) {
      update("ageDesc", { text: e.message });
      toast(e.message);
    }
  });

  function diag(id, text, state = "") {
    update(id, { text: text });
    flag(id, "ok", state === "ok");
    flag(id, "warn", state === "warn");
    flag(id, "error", state === "error");
  }
  async function pollState() {
    if (!domain().recognitionOn) return;
    try {
      const s = await getApi("/api/state");
      autoFinishSeconds = Number(s.auto_finish_seconds) || 8;
      if (domain().currentSentenceComplete && domain().glosses.length) {
        if (s.hand_landmarks_detected) {
          clearAutoFinish();
          update("signOutputState", {
            tail: "Sentence ready · signing continues",
          });
        } else if (!autoFinishTimer && !autoFinishTicker) {
          scheduleAutoFinish();
        }
      } else {
        clearAutoFinish();
      }
      update("recordState", { text: s.status || "Live" });
      update("recordTitle", {
        text: s.prediction
          ? "Stable suggestion · " + s.prediction
          : s.age_locked
            ? "Waiting for a sign"
            : "Age calibration",
      });
      update("recordHelp", {
        text:
          s.error ||
          `Frames ${s.frames_received || 0} received / ${s.frames_decoded || 0} decoded · hands ${s.hand_frames || 0} · poses ${s.pose_frames || 0}`,
      });
      update("recognitionDot", {
        style: {
          background: s.error
            ? "var(--status-error)"
            : s.prediction
              ? "var(--status-success)"
              : "var(--status-warning)",
        },
      });
      chip(
        "cameraStatus",
        s.camera_connected ? "Camera · connected" : "Camera · disconnected",
        s.camera_connected ? "ok" : "warn",
      );
      chip(
        "framesStatus",
        `Frames · ${s.frames_received || 0} received / ${s.frames_decoded || 0} decoded`,
        s.frames_decoded ? "ok" : "warn",
      );
      chip(
        "handsStatus",
        `Hand landmarks · ${s.latest_hand_count || 0} latest · ${s.hand_detections_total || 0} total`,
        s.hand_detections_total ? "ok" : "warn",
      );
      chip(
        "poseStatus",
        `Pose landmarks · ${s.pose_frames || 0} detected`,
        s.pose_frames ? "ok" : "warn",
      );
      chip(
        "modelStatus",
        s.model_loaded
          ? s.recognition_active
            ? "Model · recognizing"
            : "Model · loaded"
          : "Model · unavailable",
        s.model_loaded ? "ok" : "warn",
      );
      diag(
        "diagCamera",
        s.camera_connected ? "Connected" : "Disconnected",
        s.camera_connected ? "ok" : "warn",
      );
      diag(
        "diagFrames",
        `${s.frames_received || 0} received · ${s.frames_decoded || 0} decoded`,
      );
      diag(
        "diagLandmarks",
        `${s.hand_detections_total || 0} hands · ${s.pose_frames || 0} pose frames`,
      );
      diag(
        "diagModel",
        s.model_loaded
          ? `Active ISL model · ${s.labels?.length || 0} labels`
          : "Model unavailable",
        s.model_loaded ? "ok" : "error",
      );
      diag("diagInput", s.mp_input_status || "Waiting for camera");
      diag("diagTasks", s.tasks_status || "Not started");
      diag(
        "diagErrors",
        `${s.landmark_errors || 0} error(s)${s.last_landmark_error ? " · " + s.last_landmark_error : ""}`,
        s.landmark_errors ? "error" : "ok",
      );
      diag(
        "diagOrientation",
        s.frame_shape
          ? `${s.frame_shape.join("×")} ${s.frame_dtype || ""} · grayscale=${s.frame_grayscale} · raw orientation; no mirror/rotation`
          : "Raw camera orientation; no mirroring or rotation.",
      );
      const timing = (name, value) =>
        value == null
          ? `${name}: pending`
          : `${name}: ${Math.round(Number(value))} ms`;
      diag(
        "diagPerformance",
        [
          timing("camera start", s.camera_startup_ms),
          timing("first frame", s.first_frame_ms),
          timing("hand task", s.hand_task_init_ms),
          timing("pose task", s.pose_task_init_ms),
          timing("age model startup", s.age_model_startup_ms),
          timing("landmarks / sampled frame", s.landmark_processing_ms),
          timing("classifier", s.inference_ms),
          timing("stabilizer", s.stabilization_ms),
          timing("frame total", s.frame_processing_ms),
          `age window: ${Number(s.age_calibration_elapsed_seconds || 0).toFixed(1)} / ${Number(s.age_seconds || 10).toFixed(0)} s`,
        ].join(" · "),
      );
      update("ageValue", {
        text: !s.age_locked
          ? "Calibrating"
          : s.age_estimate != null
            ? `~${Math.round(s.age_estimate)} years · ${s.age_category || "Unknown"}`
            : `${s.age_category || "Unknown"} · estimate unavailable`,
      });
      update("ageDesc", {
        text: s.age_locked
          ? s.age_sample_range
            ? `Calibration complete · ${s.age_samples} observations · approximate range ${s.age_sample_range[0]}–${s.age_sample_range[1]} years.`
            : `${s.age_status} · ${s.age_samples} observations; no reliable point estimate.`
          : s.age_remaining == null
            ? s.age_status || "Age model starting"
            : `Collecting observations · ${s.age_samples} samples · ${Math.ceil(s.age_remaining)} s remaining`,
      });
      update("recalibrateAgeBtn", { disabled: !s.age_locked });
      update("timerText", {
        text: s.age_locked
          ? "LOCKED"
          : s.age_remaining == null
            ? "…"
            : Math.ceil(s.age_remaining) + "s",
      });
      flag("timer", "running", !s.age_locked && s.age_remaining != null);
      update("skipAgeBtn", { disabled: !!s.age_locked });
      const margin = s.score_margin;
      update("modelScore", {
        text:
          margin == null
            ? "No decision score yet"
            : `Raw score gap ${Number(margin).toFixed(3)} · threshold ${Number(s.minimum_score_margin ?? 0.25).toFixed(2)} · uncalibrated, not confidence`,
      });
      setCandidate(s.stable ? s.prediction : null, !!s.uncertain);
      if (s.stable && domain().activeTest) {
        const label = domain().activeTest,
          actual = s.prediction,
          trial = {
            expected: label,
            actual,
            margin: Number(margin || 0),
            at: new Date().toLocaleTimeString(),
          };
        setDomain({
          tests: {
            ...domain().tests,
            [label]: {
              ...domain().tests[label],
              trials: [...domain().tests[label].trials, trial],
              status: actual === label ? "PASS" : "FAIL",
              actual,
              margin: trial.margin,
            },
          },
        });
        setDomain({ activeTest: null });
        renderTests();
      } else if (
        s.stable &&
        read("autoCapture", "checked") &&
        domain().page === "signPage" &&
        domain().stableCandidate &&
        !domain().activeTest &&
        !autoCaptureBusy
      ) {
        autoCaptureBusy = true;
        const label = domain().stableCandidate;
        try {
          await captureWord(label);
        } catch (e) {
          toast("Automatic capture paused: " + e.message);
        } finally {
          autoCaptureBusy = false;
        }
      }
      if (s.error) {
        update("recordHelp", { text: s.error });
        chip("cameraStatus", "Camera · error", "warn");
      }
    } catch (e) {
      update("recordState", { text: "Service unavailable" });
      update("recordHelp", { text: e.message });
      chip("modelStatus", "Model · service unavailable", "warn");
      diag("diagErrors", e.message, "error");
    }
  }
  function setCandidate(label, uncertain = false) {
    setDomain({ stableCandidate: label });
    update("candidateText", {
      text:
        label ||
        (uncertain
          ? "Sign not recognized / uncertain"
          : "No stable suggestion yet"),
    });
    update("candidateHelp", {
      text: label
        ? read("autoCapture", "checked")
          ? "Automatically captured once per sign · release hands to rearm."
          : "Live model output · use Add suggestion to include."
        : uncertain
          ? "Sign not recognized / uncertain; no word was added. Hold a clear sign steadily or try again."
          : "Waiting for stable matching rolling-window predictions.",
    });
    update("addBtn", { disabled: !label });
  }
  let composeGeneration = 0,
    autoFinishTimer = null,
    autoFinishTicker = null,
    autoFinishSeconds = 8;
  function clearAutoFinish() {
    if (autoFinishTimer) {
      clearTimeout(autoFinishTimer);
      autoFinishTimer = null;
    }
    if (autoFinishTicker) {
      clearInterval(autoFinishTicker);
      autoFinishTicker = null;
    }
  }
  function scheduleAutoFinish() {
    clearAutoFinish();
    if (
      !domain().currentSentenceComplete ||
      !domain().currentSentence ||
      !domain().glosses.length
    )
      return;
    const delay = Math.max(1, Number(autoFinishSeconds) || 8) * 1000,
      deadline = Date.now() + delay;
    const updateCountdown = () => {
      update("signOutputState", {
        tail: `Sentence forming · waiting ${Math.max(0, Math.ceil((deadline - Date.now()) / 1000))}s`,
      });
    };
    updateCountdown();
    autoFinishTicker = setInterval(updateCountdown, 250);
    autoFinishTimer = setTimeout(() => {
      clearAutoFinish();
      finishDraft(true);
    }, delay);
  }
  async function finishDraft(automatic) {
    clearAutoFinish();
    if (!domain().glosses.length) return;
    if (automatic && !domain().currentSentenceComplete) return;
    const edited = read("finalEdit", "value").trim();
    if (!domain().currentSentence || !edited) {
      if (!automatic)
        toast("This sequence needs a supported sentence before finishing.");
      return;
    }
    setDomain({ finishedMessage: edited });
    update("outputText", { text: domain().finishedMessage });
    if (read("autoSpeaker", "checked"))
      routeAudio("b", domain().finishedMessage);
    else
      setSpeakerStatus(
        "Automatic sign-to-speech playback is off. Use Speak or Replay when ready.",
      );
    const row = {
      labels: [...domain().glosses],
      sentence: domain().finishedMessage,
      at: new Date().toLocaleTimeString(),
    };
    setDomain({ history: [row, ...domain().history], glosses: [] });
    setDomain({ currentSentence: null });
    await render();
    renderHistory();
    setStep(4);
    update("signOutputState", {
      tail: automatic
        ? "Sentence completed automatically"
        : "Sentence finished",
    });
    toast(
      automatic
        ? "Sentence completed and added to history."
        : "Sentence finished and added to history.",
    );
  }
  async function render() {
    const renderStarted = performance.now();
    let composeMs = null;
    clearAutoFinish();
    const generation = ++composeGeneration;
    update("sentLabels", { content: h(Tokens, { labels: domain().glosses }) });
    update("undoBtn", { disabled: !domain().glosses.length });
    update("clearBtn", { disabled: !domain().glosses.length });
    update("addBtn", { disabled: !domain().stableCandidate });
    update("sendButton", { disabled: !domain().finishedMessage });
    update("finishBtn", { disabled: !domain().glosses.length });
    setDomain({ currentSentence: null });
    setDomain({ currentSentenceComplete: false });
    update("speakerReplay", { disabled: !domain().finishedMessage });
    if (!domain().glosses.length) {
      update("sentence", {
        text: "Wait for a live sign suggestion and confirm it to start a sentence.",
      });
      flag("sentence", "empty", true);
      update("finishBtn", { disabled: true });
      update("finalEdit", { disabled: true });
      if (domain().finishedMessage) {
        update("outputText", { text: domain().finishedMessage });
        update("copyBtn", { disabled: false });
        update("speakBtn", { disabled: false });
        update("signMessage", { value: domain().finishedMessage });
        update("signOutputState", { tail: "Confirmed message ready" });
      } else {
        update("outputText", { text: "No supported sentence yet." });
        update("copyBtn", { disabled: true });
        update("speakBtn", { disabled: true });
      }
    } else {
      try {
        const c = await api("/api/compose", { labels: [...domain().glosses] });
        if (generation !== composeGeneration) return;
        composeMs = Number(c.compose_ms) || 0;
        setDomain({ currentSentence: c.sentence });
        if (c.supported) {
          setDomain({ currentSentenceComplete: !c.partial });
          update("speakerReplay", { disabled: !!c.partial });
          const detail = c.partial
            ? `Partial sentence draft from clear phrases. Review unmatched signs: ${c.unmatched_labels.join(", ") || "none"}.`
            : "Complete phrase match.";
          update("sentence", { text: detail });
          flag("sentence", "empty", false);
          update("finalEdit", { value: c.sentence });
          update("finalEdit", { disabled: false });
          update("outputText", { text: c.sentence });
          update("signMessage", { value: c.sentence });
          update("signOutputState", {
            tail: c.partial
              ? "Review partial sentence"
              : "Sentence ready · waiting for hands to lower",
          });
          update("copyBtn", { disabled: false });
          update("speakBtn", { disabled: false });
          update("finishBtn", { disabled: false });
        } else {
          update("speakerReplay", { disabled: true });
          update("sentence", {
            text: "No sentence rule matches this sequence. Keep the labels and correct or clear them. Try one supported phrase at a time: WHERE → YOU → GO, or I → TOMORROW → SCHOOL → GO. No sentence has been guessed.",
          });
          flag("sentence", "empty", false);
          update("finalEdit", { value: "" });
          update("finalEdit", { disabled: true });
          update("signMessage", { value: "" });
          update("outputText", {
            text: "Unsupported sequence · correction needed.",
          });
          update("copyBtn", { disabled: true });
          update("speakBtn", { disabled: true });
          update("finishBtn", { disabled: true });
        }
      } catch (e) {
        update("speakerReplay", { disabled: true });
        update("sentence", {
          text: "Sentence composer unavailable: " + e.message,
        });
        update("outputText", { text: "" });
        update("finishBtn", { disabled: true });
      }
    }
    update("sentenceTiming", {
      text: `Composer ${composeMs == null ? "not needed" : composeMs.toFixed(2) + " ms"} · browser render ${(performance.now() - renderStarted).toFixed(1)} ms`,
    });
  }
  async function captureWord(label) {
    await api("/api/ack", { label });
    setDomain({ glosses: [...domain().glosses, label] });
    setDomain({ finishedMessage: "" });
    render();
    setCandidate(null);
    setStep(3);
    toast("Captured " + label);
  }
  on("addBtn", "click", async () => {
    if (!domain().stableCandidate) return;
    try {
      await captureWord(domain().stableCandidate);
    } catch (e) {
      toast(e.message);
    }
  });
  on("undoBtn", "click", () => {
    setDomain({ glosses: domain().glosses.slice(0, -1) });
    render();
  });
  on("clearBtn", "click", () => {
    setDomain({ glosses: [] });
    setDomain({ currentSentence: null });
    setDomain({ finishedMessage: "" });
    render();
    setCandidate(null);
  });
  on("audience", "change", render);
  on("audienceAge", "change", render);
  on("finalEdit", "input", () => {
    setDomain({ currentSentence: read("finalEdit", "value").trim() });
    update("outputText", {
      text:
        domain().currentSentence || "Enter the sentence you want to finish.",
    });
    update("finishBtn", { disabled: !domain().currentSentence });
    update("copyBtn", { disabled: !domain().currentSentence });
    update("speakBtn", { disabled: !domain().currentSentence });
    update("speakerReplay", {
      disabled: !(
        domain().finishedMessage ||
        (domain().currentSentenceComplete && domain().currentSentence)
      ),
    });
  });
  on("finishBtn", "click", () => finishDraft(false));
  function renderHistory() {
    update("historyList", {
      content: h(HistoryRows, { rows: domain().history }),
    });
  }
  function messageForOutput() {
    return domain().finishedMessage || domain().currentSentence || "";
  }
  on("copyBtn", "click", async () => {
    const message = messageForOutput();
    if (!message) return;
    try {
      await navigator.clipboard.writeText(message);
      toast(
        domain().finishedMessage
          ? "Finished sentence copied."
          : "Preview copied.",
      );
    } catch (e) {
      toast("Clipboard is unavailable here.");
    }
  });
  on("speakBtn", "click", () => {
    const message = messageForOutput();
    if (!message) return;
    update("signMessage", { value: message });
    routeAudio("b", message);
  });
  on("sendButton", "click", async () => {
    const base = read("signaBase", "value").trim();
    if (!base || !domain().finishedMessage)
      return toast(
        "Enter the display ESP32 base URL and finish a sentence first.",
      );
    update("sendButton", { disabled: true });
    update("hardwareStatus", {
      text: "Sending; waiting for receiver acknowledgement…",
    });
    try {
      await api("/api/hardware/send", {
        base_url: base,
        message: domain().finishedMessage,
      });
      const check = async () => {
        const s = await getApi("/api/hardware-status");
        update("hardwareStatus", { text: s.status || "Waiting" });
        if (s.acknowledged) {
          update("hardwareStatus", { text: "Receiver acknowledged message." });
          chip("outputStatus", "Output · ESP32 acknowledged", "ok");
          return;
        }
        if (String(s.status).includes("Sending")) setTimeout(check, 500);
        else {
          update("hardwareStatus", { text: s.status || "No acknowledgement" });
          chip("outputStatus", "Output · no device acknowledgement", "warn");
        }
      };
      check();
    } catch (e) {
      update("hardwareStatus", { text: e.message });
      toast("Hardware send failed: " + e.message);
    } finally {
      setTimeout(
        () => update("sendButton", { disabled: !domain().finishedMessage }),
        800,
      );
    }
  });

  function setSpeakerStatus(text, state = "") {
    update("speakerStatus", { text: text });
    flag("speakerStatus", "ok", state === "ok");
    flag("speakerStatus", "warn", state === "warn");
  }
  function saveSpeakerPreferences() {
    const values = {
      mode: read("speakerAddressMode", "value"),
      base: read("speakerBase", "value").trim(),
      port: read("speakerPort", "value"),
      voice: read("speakerVoice", "value"),
      rate: read("speakerRate", "value"),
      volume: read("speakerVolume", "value"),
      auto: read("autoSpeaker", "checked"),
    };
    localStorage.setItem("signa-speaker", JSON.stringify(values));
    update("speakerVolumeValue", { text: values.volume + "%" });
  }
  function inferSpeakerBase() {
    if (read("speakerAddressMode", "value") !== "camera") return;
    if (read("cameraSource", "value") !== "mjpeg") {
      update("speakerBase", { value: "" });
      return;
    }
    try {
      const u = new URL(read("streamUrl", "value").trim());
      if (u.protocol === "http:" || u.protocol === "https:")
        update("speakerBase", { value: u.origin });
    } catch (e) {}
    saveSpeakerPreferences();
  }
  on("speakerReplay", "click", () =>
    routeAudio(
      "b",
      domain().finishedMessage ||
        domain().currentSentence ||
        read("finalEdit", "value"),
    ),
  );
  on("speakerTest", "click", () => openDfrSpeakerTestPage());
  on("speakerCheck", "click", () => openDfrSpeakerTestPage());
  function openDfrSpeakerTestPage() {
    inferSpeakerBase();
    try {
      const base = read("speakerBase", "value").trim();
      if (!base)
        throw new Error("Set the current Wi-Fi camera/DFR1154 IP first.");
      const u = new URL(base);
      u.port = "81";
      u.pathname = "/";
      window.open(u.href, "_blank", "noopener");
      setSpeakerStatus(
        "Opened the standalone DFR1154 speaker test page. Its status separates Wi-Fi, I²S initialization and playback errors.",
      );
    } catch (e) {
      setSpeakerStatus(e.message, "warn");
    }
  }
  async function loadSpeakerVoices() {
    const saved = (() => {
      try {
        return (
          JSON.parse(localStorage.getItem("signa-speaker") || "{}").voice || ""
        );
      } catch (e) {
        return "";
      }
    })();
    try {
      const data = await getApi("/api/speaker/voices");
      if (!data.voices?.length) {
        update("speakerVoice", {
          value: "",
          content: h(VoiceOptions, {
            voices: [],
            empty: "No Windows voices found",
          }),
        });
        setSpeakerStatus(
          data.message ||
            "Install an enabled Windows speech voice to send audio.",
          "warn",
        );
        return;
      }
      update("speakerVoice", {
        content: h(VoiceOptions, { voices: data.voices }),
      });
      update("speakerVoice", {
        value: data.voices.some((v) => v.name === saved)
          ? saved
          : data.voices[0].name,
      });
      saveSpeakerPreferences();
    } catch (e) {
      update("speakerVoice", {
        value: "",
        content: h(VoiceOptions, {
          voices: [],
          empty: "Voice list unavailable",
        }),
      });
      setSpeakerStatus("Could not load Windows voices: " + e.message, "warn");
    }
  }
  function restoreSpeakerPreferences() {
    try {
      const saved = JSON.parse(localStorage.getItem("signa-speaker") || "{}");
      if (["camera", "manual"].includes(saved.mode))
        update("speakerAddressMode", { value: saved.mode });
      if (saved.base) update("speakerBase", { value: saved.base });
      if (saved.port) update("speakerPort", { value: saved.port });
      if (saved.rate) update("speakerRate", { value: saved.rate });
      if (saved.volume) update("speakerVolume", { value: saved.volume });
      update("autoSpeaker", { checked: false });
    } catch (e) {}
    update("speakerVolumeValue", {
      text: read("speakerVolume", "value") + "%",
    });
  }
  restoreSpeakerPreferences();
  loadSpeakerVoices();
  on("speakerAddressMode", "change", () => {
    if (read("speakerAddressMode", "value") === "camera") inferSpeakerBase();
    saveSpeakerPreferences();
    setSpeakerStatus(
      read("speakerAddressMode", "value") === "camera"
        ? "Speaker IP follows the Wi-Fi camera stream."
        : "Enter the DFR1154 private Wi-Fi IP.",
    );
  });
  [
    "speakerBase",
    "speakerPort",
    "speakerVoice",
    "speakerRate",
    "speakerVolume",
    "autoSpeaker",
  ].forEach((id) => on(id, "change", saveSpeakerPreferences));
  on("speakerVolume", "input", () => {
    update("speakerVolumeValue", {
      text: read("speakerVolume", "value") + "%",
    });
  });
  async function startTrial(label) {
    if (!domain().recognitionOn)
      return toast("Connect a camera before running a live test.");
    try {
      const s = await getApi("/api/state");
      autoFinishSeconds = Number(s.auto_finish_seconds) || 8;
      if (s.prediction) await api("/api/ack", { label: s.prediction });
    } catch (e) {}
    setDomain({ activeTest: label });
    setDomain({
      tests: {
        ...domain().tests,
        [label]: { ...domain().tests[label], status: "Testing…" },
      },
    });
    renderTests();
    toast(
      "Release your hands briefly, then perform " +
        label +
        ". Only a new stabilized model output is recorded; repeat this test for more trials.",
    );
  }
  function buildTests() {
    renderTests();
  }
  function renderTests() {
    let pass = 0,
      fail = 0,
      not = 0;
    for (const label of domain().labels) {
      const v = domain().tests[label],
        trials = v.trials || [],
        passed = trials.some((t) => t.expected === t.actual);
      if (passed) pass++;
      else if (trials.length) fail++;
      else not++;
    }
    update("wordTests", {
      content: h(LiveTrials, {
        labels: domain().labels,
        tests: domain().tests,
        evaluation: domain().evaluation,
        active: domain().activeTest,
        start: startTrial,
      }),
    });
    update("testSummary", {
      text: `${pass} passed · ${fail} failed · ${not} not tested`,
    });
  }
  on("runSentenceTests", "click", async () => {
    try {
      const data = await getApi("/api/sentence-tests");
      update("sentenceTestResults", {
        content: h(RuleResults, { rows: data.results }),
      });
      toast(`${data.passed}/${data.total} sentence rules passed.`);
    } catch (e) {
      toast(e.message);
    }
  });
  on("manualCompose", "click", async () => {
    const words = read("manualLabels", "value")
      .trim()
      .toUpperCase()
      .split(/\s+/)
      .filter(Boolean);
    try {
      const c = await api("/api/compose", { labels: words });
      update("manualResult", {
        text: c.supported
          ? "Manual preview (not an AI result): " + c.sentence
          : "Manual labels have no matching sentence rule; no sentence generated.",
      });
    } catch (e) {
      update("manualResult", { text: e.message });
    }
  });

  const speechMap = [
    { phrase: "hello", labels: ["HELLO"] },
    { phrase: "thank you", labels: ["THANK_YOU"] },
    { phrase: "go", labels: ["GO"] },
    { phrase: "i", labels: ["I"] },
    { phrase: "school", labels: ["SCHOOL"] },
    { phrase: "tomorrow", labels: ["TOMORROW"] },
    { phrase: "where", labels: ["WHERE"] },
    { phrase: "you", labels: ["YOU"] },
    { phrase: "where are you going", labels: ["WHERE", "YOU", "GO"] },
    {
      phrase: "i will go to school tomorrow",
      labels: ["I", "TOMORROW", "SCHOOL", "GO"],
    },
    { phrase: "i go to school", labels: ["I", "SCHOOL", "GO"] },
  ];
  function updateSpeechOutput(text, status, timing = "") {
    const clean = String(text || "").trim();
    update("speechOutput", { text: clean || "No transcript available." });
    update("speechOutputStatus", {
      text:
        status ||
        (clean ? "Transcript available." : "Waiting for speech input."),
    });
    update("speechOutputTiming", { text: timing || "" });
  }
  function mapSpeech() {
    const raw = (
      read("speechSource", "value") === "esp32"
        ? read("dfrSpeechText", "value")
        : read("speechText", "value")
    ).trim();
    const normalized = raw
      .toLowerCase()
      .replace(/[^a-z\s]/g, " ")
      .replace(/\s+/g, " ")
      .trim();
    const match = speechMap.find((x) => x.phrase === normalized);
    const known = new Set([
      "go",
      "hello",
      "i",
      "school",
      "thank",
      "you",
      "tomorrow",
      "where",
      "are",
      "going",
      "will",
      "to",
    ]);
    const unsupported = normalized.split(" ").filter((w) => w && !known.has(w));
    update("speechGlosses", { content: null });
    update("unsupportedWords", { content: null });
    if (!match) {
      update("signMapStatus", { text: "No exact supported phrase matched." });
      update("assetDisplay", {
        text: "Unsupported or incomplete speech. Try a supported phrase; no glosses were guessed.",
      });
      if (unsupported.length)
        update("unsupportedWords", {
          content: h(WordNotice, {
            text: "Unsupported words: " + [...new Set(unsupported)].join(", "),
          }),
        });
      return;
    }
    update("speechGlosses", { content: h(Tokens, { labels: match.labels }) });
    update("signMapStatus", {
      text: "Mapped supported speech to glosses; only verified assets are shown.",
    });
    update("assetDisplay", {
      content: h(SignClips, {
        labels: match.labels,
        assets: domain().signAssets,
      }),
    });
    if (unsupported.length)
      update("unsupportedWords", {
        content: h(WordNotice, {
          text:
            "Extra words not represented: " +
            [...new Set(unsupported)].join(", "),
        }),
      });
  }
  async function refreshDfrMicStatus() {
    try {
      const state = await getApi("/api/microphone/status");
      setDomain({ dfrMicDurationMs: Number(state.duration_ms) || 3000 });
      update("dfrMicAddress", {
        text: `Configured ESP32: ${state.esp32_ip}:${state.microphone_port} · ${state.duration_ms} ms · ${state.speech_engine.language}`,
      });
      if (state.speech_engine.available) {
        update("dfrMicStatus", {
          text: "Ready · offline speech engine available",
        });
      } else {
        update("dfrMicStatus", {
          text: `Ready to record · ${state.speech_engine.reason}. Audio will be kept in memory for playback.`,
        });
      }
    } catch (e) {
      update("dfrMicAddress", {
        text: "SIGNA microphone status unavailable: " + e.message,
      });
    }
  }
  on("speechSource", "change", () => {
    const esp = read("speechSource", "value") === "esp32";
    update("browserMicControls", { hidden: esp });
    update("esp32MicControls", { hidden: !esp });
    chip(
      "micStatus",
      esp ? "Microphone · SIGNA DFR1154" : "Microphone · computer/browser",
    );
    if (esp && speechRec && !domain().recognitionPaused) {
      setDomain({ recognitionPaused: true });
      speechRec.stop();
    }
    const sourceText = esp
      ? read("dfrSpeechText", "value")
      : read("speechText", "value");
    updateSpeechOutput(
      sourceText,
      sourceText
        ? "Transcript loaded for the selected source."
        : "Waiting for speech input.",
    );
    mapSpeech();
    refreshDfrMicStatus();
  });
  on("dfrSpeechText", "input", () => {
    updateSpeechOutput(
      read("dfrSpeechText", "value"),
      "Edited DFR1154 transcript · user entered.",
    );
    mapSpeech();
  });
  on("recordDfrMic", "click", async () => {
    if (read("recordDfrMic", "disabled")) return;
    update("recordDfrMic", { disabled: true });
    update("recordDfrMic", { text: "Recording…" });
    update("dfrMicStatus", {
      text: `Recording a ${Math.round(domain().dfrMicDurationMs / 1000)}-second WAV from the configured ESP32 microphone…`,
    });
    update("dfrInterimTranscript", {
      text: "Speak near the ESP32 microphone. SIGNA will validate the recording and then process speech if the offline engine is available.",
    });

    nodes.get("dfrMicPlayback")?.pause();
    clearAudioSource();
    nodes.get("dfrMicPlayback")?.load();
    update("dfrMicPlayback", { hidden: true });
    update("dfrMicDownload", { ["href"]: undefined });
    update("dfrMicDownload", { hidden: true });
    const progressNotice = setTimeout(async () => {
      if (!read("recordDfrMic", "disabled")) return;
      try {
        const state = await getApi("/api/microphone/status");
        if (read("recordDfrMic", "disabled") && state.status) {
          update("dfrMicStatus", {
            text:
              state.status === "Processing audio..."
                ? "Recording received · validating WAV and processing speech…"
                : state.status === "Recording..."
                  ? "Recording from ESP32…"
                  : "Waiting for the 3-second ESP32 recording…",
          });
          update("recordDfrMic", {
            text:
              state.status === "Processing audio..."
                ? "Processing…"
                : "Recording…",
          });
        }
      } catch (_error) {}
    }, 3200);
    try {
      const result = await api("/api/microphone/record", {});
      update("dfrMicStatus", {
        text: result.message
          ? `${result.status} · ${result.message}`
          : result.status,
      });
      const micTiming = `Capture ${Math.round(result.capture_ms || 0)} ms · transcription ${Math.round(result.transcription_ms || 0)} ms · total ${Math.round(result.total_ms || 0)} ms`;
      update("speechOutputTiming", { text: micTiming });
      updateSpeechOutput(
        result.transcribed ? result.transcript : "",
        result.transcribed
          ? "Recognized by local Vosk speech recognition."
          : `${result.status}${result.message ? " · " + result.message : ""}`,
        micTiming,
      );
      if (result.transcribed) {
        update("dfrSpeechText", { value: result.transcript });
        update("dfrInterimTranscript", {
          text: "Recognised text is editable and remains separate from computer-microphone input.",
        });
        mapSpeech();
      } else if (result.status === "No speech detected") {
        update("dfrInterimTranscript", {
          text: "No speech was detected. Play the validated WAV below to check the microphone.",
        });
      } else {
        update("dfrInterimTranscript", {
          text: "Audio was captured and validated. Play it below; install the optional offline speech model to get a transcript.",
        });
      }
      if (result.audio_url) {
        const audioUrl = result.audio_url + "?t=" + Date.now();
        update("dfrMicPlayback", { src: audioUrl });
        update("dfrMicPlayback", { hidden: false });
        update("dfrMicDownload", { href: audioUrl });
        update("dfrMicDownload", { hidden: false });
      }
    } catch (error) {
      const message = error.message || String(error);
      update("dfrMicStatus", {
        text: /timed out/i.test(message)
          ? "ESP32 microphone timed out"
          : /HTTP/i.test(message)
            ? "ESP32 returned an HTTP error"
            : /WAV|audio/i.test(message)
              ? "Invalid audio received · " + message
              : /connection|refused|Failed to fetch|network/i.test(message)
                ? "ESP32 connection failed · check the configured board IP and Wi-Fi"
                : "Recording failed · " + message,
      });
      update("dfrInterimTranscript", {
        text: "No new recording was saved. Check the status above and try again.",
      });
      updateSpeechOutput("", `No transcript available · ${message}`);
    } finally {
      clearTimeout(progressNotice);
      update("recordDfrMic", { disabled: false });
      update("recordDfrMic", { text: "Start Recording" });
      refreshDfrMicStatus();
    }
  });
  on("clearDfrSpeech", "click", () => {
    updateSpeechOutput("", "Waiting for speech input.");
    update("speechOutputTiming", { text: "" });
    update("dfrSpeechText", { value: "" });
    update("dfrInterimTranscript", {
      text: "Record a short message to begin.",
    });
    nodes.get("dfrMicPlayback")?.pause();
    clearAudioSource();
    nodes.get("dfrMicPlayback")?.load();
    update("dfrMicPlayback", { hidden: true });
    update("dfrMicDownload", { ["href"]: undefined });
    update("dfrMicDownload", { hidden: true });
    mapSpeech();
  });
  on("mapDfrSpeechBtn", "click", mapSpeech);
  refreshDfrMicStatus();
  on("mapSpeechBtn", "click", mapSpeech);
  const SpeechRecognition =
    window.SpeechRecognition || window.webkitSpeechRecognition;

  function setRecognitionLanguage() {
    if (!speechRec) return;
    speechRec.lang = read("recognitionLanguage", "value");
    update("recognitionSupport", {
      text: `Requested locale: ${speechRec.lang}. The browser/provider determines actual availability; SIGNA cannot verify provider language support in advance.`,
    });
  }
  if (SpeechRecognition) {
    speechRec = new SpeechRecognition();
    speechRec.continuous = true;
    speechRec.interimResults = true;
    speechRec.onstart = () => {
      chip("micStatus", "Microphone · listening", "warn");
      update("speechState", { tail: "Listening" });
      updateSpeechOutput(
        read("speechText", "value"),
        "Listening · final recognized words will appear here.",
      );
      update("listenBtn", { disabled: true });
      update("pauseListenBtn", { disabled: false });
      update("stopListenBtn", { disabled: false });
    };
    speechRec.onresult = (e) => {
      let finalPart = "",
        interim = "";
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const r = e.results[i];
        if (r.isFinal) finalPart += r[0].transcript;
        else interim += r[0].transcript;
      }
      if (finalPart) {
        const sep =
          domain().recognitionBase && !/\s$/.test(domain().recognitionBase)
            ? " "
            : "";
        setDomain({
          recognitionBase: domain().recognitionBase + sep + finalPart,
        });
        update("speechText", { value: domain().recognitionBase.trim() });
      }
      update("interimTranscript", {
        text: interim ? `Hearing: ${interim}` : "No interim words right now.",
      });
      if (finalPart)
        updateSpeechOutput(
          read("speechText", "value"),
          "Recognized by the browser speech provider.",
        );
      else if (interim)
        updateSpeechOutput(
          read("speechText", "value"),
          `Interim recognition · ${interim}`,
        );
      mapSpeech();
    };
    speechRec.onerror = (e) => {
      const messages = {
        "not-allowed":
          "Microphone permission was denied. Allow microphone access in the browser.",
        "no-speech":
          "No speech was detected. Try again closer to the microphone.",
        network: "The browser speech provider reported a network error.",
        "language-not-supported":
          "The selected locale is not supported by this browser/provider.",
        "audio-capture": "No microphone input is available.",
      };
      update("speechState", {
        tail: messages[e.error] || `Recognition error: ${e.error}`,
      });
      updateSpeechOutput(
        read("speechText", "value"),
        read("speechText", "value")
          ? `Recognition stopped · ${messages[e.error] || e.error}`
          : `No transcript available · ${messages[e.error] || e.error}`,
      );
      toast(messages[e.error] || `Speech recognition: ${e.error}`);
      chip("micStatus", "Microphone · " + e.error, "warn");
    };
    speechRec.onend = () => {
      chip("micStatus", "Microphone · idle");
      update("listenBtn", { disabled: false });
      update("pauseListenBtn", { disabled: true });
      update("stopListenBtn", { disabled: true });
      if (!domain().recognitionPaused) {
        update("speechState", { tail: "Microphone idle" });
        if (read("speechText", "value"))
          updateSpeechOutput(
            read("speechText", "value"),
            "Recording stopped · transcript kept.",
          );
        else
          updateSpeechOutput("", "Recording stopped · no transcript received.");
      }
    };
    setRecognitionLanguage();
  } else {
    update("listenBtn", { disabled: true });
    update("listenBtn", { text: "Speech recognition unavailable" });
    update("speechState", { tail: "Type text instead" });
    update("recognitionSupport", {
      text: "This browser does not expose Web Speech Recognition. You can still type or edit the message.",
    });
  }
  on("recognitionLanguage", "change", setRecognitionLanguage);
  on("speechText", "input", () => {
    setDomain({ recognitionBase: read("speechText", "value") });
    updateSpeechOutput(
      domain().recognitionBase,
      "Edited browser transcript · user entered.",
    );
  });
  on("listenBtn", "click", () => {
    if (!speechRec) return;
    setDomain({ recognitionPaused: false });
    setDomain({ recognitionBase: read("speechText", "value") });
    updateSpeechOutput(
      domain().recognitionBase,
      "Starting browser speech recognition…",
    );
    setRecognitionLanguage();
    try {
      speechRec.start();
    } catch (e) {
      toast("Microphone could not start. " + e.message);
    }
  });
  on("pauseListenBtn", "click", () => {
    if (speechRec) {
      setDomain({ recognitionPaused: true });
      speechRec.stop();
      update("speechState", { tail: "Paused · transcript kept" });
      update("listenBtn", { disabled: false });
      update("pauseListenBtn", { disabled: true });
      update("stopListenBtn", { disabled: true });
      chip("micStatus", "Microphone · paused");
    }
  });
  on("stopListenBtn", "click", () => {
    setDomain({ recognitionPaused: false });
    speechRec?.stop();
  });
  on("clearSpeechBtn", "click", () => {
    update("speechText", { value: "" });
    setDomain({ recognitionBase: "" });
    updateSpeechOutput("", "Transcript cleared.");
    update("speechOutputTiming", { text: "" });
    update("interimTranscript", {
      text: "Interim words will appear here while you speak.",
    });
    update("speechGlosses", { content: null });
    update("unsupportedWords", { content: null });
    update("assetDisplay", {
      text: "Supported text can map to gloss labels. Supply verified ISL sign clips to show a genuine visual representation.",
    });
    update("signMapStatus", { text: "No sign assets are bundled yet." });
  });
  function refreshVoiceSupport() {
    if (!("speechSynthesis" in window)) {
      update("ttsSupport", {
        text: "This browser has no speech synthesis engine.",
      });
      return;
    }
    const voices = speechSynthesis.getVoices(),
      lang = read("ttsLanguage", "value"),
      available = voices.filter((v) =>
        v.lang.toLowerCase().startsWith(lang.slice(0, 2).toLowerCase()),
      );
    update("ttsSupport", {
      text: available.length
        ? `${available.length} installed ${lang.slice(0, 2).toUpperCase()} voice(s) found; selected voice: ${available[0].name}.`
        : `No installed ${lang.slice(0, 2).toUpperCase()} voice found. Browser may fall back to its default voice; language pronunciation is not assured.`,
    });
  }
  function speakText(message, languageOverride) {
    if (!message.trim()) return;
    if (!("speechSynthesis" in window) || !window.SpeechSynthesisUtterance) {
      toast("Browser speech synthesis is not available.");
      update("ttsSupport", {
        text: "Speech output unavailable in this browser.",
      });
      return;
    }
    const lang = languageOverride || read("ttsLanguage", "value"),
      voices = speechSynthesis.getVoices(),
      matches = voices.filter((v) =>
        v.lang.toLowerCase().startsWith(lang.slice(0, 2).toLowerCase()),
      );
    if (!matches.length) {
      refreshVoiceSupport();
      toast(
        `No ${lang.slice(0, 2).toUpperCase()} voice is installed. Add one in Windows/browser speech settings, then retry.`,
      );
      chip("outputStatus", "Output · requested voice unavailable", "warn");
      return;
    }
    speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(message);
    utterance.lang = lang;
    utterance.voice = matches[0];
    utterance.rate = read("audience", "value") === "simple" ? 0.92 : 1;
    utterance.onstart = () => {
      update("signOutputState", { tail: "Speaking" });
      chip("outputStatus", "Output · speaking " + lang, "ok");
    };
    utterance.onend = () => {
      update("signOutputState", { tail: "Message ready" });
    };
    utterance.onerror = () => {
      update("signOutputState", { tail: "Speech playback failed" });
      chip("outputStatus", "Output · playback failed", "warn");
    };
    setDomain({ lastSpokenMessage: message });
    speechSynthesis.speak(utterance);
  }
  window.speechSynthesis?.addEventListener?.(
    "voiceschanged",
    refreshVoiceSupport,
  );
  on("ttsLanguage", "change", refreshVoiceSupport);
  refreshVoiceSupport();
  on("signMessage", "input", () => {
    update("signOutputState", {
      tail: read("signMessage", "value").trim()
        ? "Edited draft · confirm before speaking"
        : "Waiting for confirmed message",
    });
  });
  on("confirmSignMessage", "click", () => {
    const text = read("signMessage", "value").trim();
    if (!text) return toast("Enter or finish a sentence first.");
    setDomain({ finishedMessage: text });
    update("outputText", { text: text });
    update("copyBtn", { disabled: false });
    update("speakBtn", { disabled: false });
    update("sendButton", { disabled: false });
    update("signOutputState", { tail: "Message confirmed" });
    toast("Message confirmed for speech output.");
  });
  on("speakSignMessage", "click", () =>
    routeAudio("b", read("signMessage", "value").trim()),
  );
  on("stopSpeaking", "click", () => {
    if ("speechSynthesis" in window) speechSynthesis.cancel();
    update("signOutputState", { tail: "Laptop speech stopped" });
    chip("outputStatus", "Output · laptop speech stopped");
  });
  on("replaySpeaking", "click", () => {
    const text =
      read("signMessage", "value").trim() || domain().lastSpokenMessage;
    if (!text) return toast("No message to replay.");
    routeAudio("b", text);
  });
  function applyModelHealth(s) {
    setDomain({ evaluation: s.model_evaluation || null });
    if (Array.isArray(s.labels) && s.labels.length) {
      setDomain({
        labels: s.labels,
        tests: Object.fromEntries(
          s.labels.map((label) => [
            label,
            { status: "Not tested", actual: null, trials: [] },
          ]),
        ),
      });
      setDomain({ activeTest: null });
      buildTests();
    }
    renderVocabulary();
  }
  function init() {
    buildTests();
    render();
    client
      .initial("/api/health")
      .then((s) => {
        applyModelHealth(s);
        chip(
          "modelStatus",
          s.model_loaded ? "Model · loaded" : "Model · unavailable",
          s.model_loaded ? "ok" : "warn",
        );
        if (s.settings?.age_seconds) {
          update("ageDuration", { value: String(s.settings.age_seconds) });
          update("ageDurationStatus", {
            text: `Saved · ${s.settings.age_seconds} seconds · applies to the next calibration.`,
          });
        }
        if (s.settings?.auto_connect_camera && s.default_stream_url)
          update("streamUrl", { value: s.default_stream_url });
        else if (!read("streamUrl", "value"))
          update("streamUrl", { value: s.default_stream_url || "" });
        inferSpeakerBase();
        refreshDfrSpeakerTestUrl();
        if (s.default_display_url)
          update("signaBase", { value: s.default_display_url });
        try {
          const u = new URL(read("streamUrl", "value"));
          u.pathname = u.pathname.replace(/\/stream\/?$/, "/status");
          u.search = "";
          update("cameraStatusLink", { href: u.toString() });
        } catch (e) {}
        if (s.settings?.auto_connect_camera && read("streamUrl", "value"))
          setTimeout(() => autoConnect(), 350);
      })
      .catch(() => {
        chip("modelStatus", "Model · start local server", "warn");
      });
    on("streamUrl", "change", () => {
      inferSpeakerBase();
      try {
        const u = new URL(read("streamUrl", "value"));
        u.pathname = u.pathname.replace(/\/stream\/?$/, "/status");
        u.search = "";
        update("cameraStatusLink", { href: u.toString() });
      } catch (e) {}
    });
    client
      .initial("/assets/signs/manifest.json")
      .then((d) => {
        setDomain({ signAssets: d });
      })
      .catch(() => {});
    setTimeout(() => autoConnect(), 1800);
  }
  init();
  async function autoConnect() {
    try {
      const s = await getApi("/api/health");
      if (s.settings?.camera_source)
        update("cameraSource", { value: s.settings.camera_source });
      if (s.default_stream_url)
        update("streamUrl", { value: s.default_stream_url });
      updateCameraMode();
      if (s.default_display_url)
        update("signaBase", { value: s.default_display_url });
      if (
        s.settings?.auto_connect_camera &&
        !domain().stream &&
        read("cameraBtn", "text") === "Connect camera"
      )
        fire("cameraBtn", "click");
    } catch (e) {}
  }
  return () => {
    abort.abort();
    for (const handle of timeouts) window.clearTimeout(handle);
    for (const handle of intervals) window.clearInterval(handle);
    window.speechSynthesis?.removeEventListener?.(
      "voiceschanged",
      refreshVoiceSupport,
    );
    if (speechRec) {
      speechRec.onstart =
        speechRec.onend =
        speechRec.onresult =
        speechRec.onerror =
          null;
      try {
        speechRec.abort();
      } catch {}
    }
    if (domain().lastSpokenMessage) window.speechSynthesis?.cancel();
    if (domain().stream)
      createApi()
        .post("/api/stop", {})
        .catch(() => {});
  };
}
