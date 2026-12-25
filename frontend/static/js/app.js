(() => {
  const API_BASE = "/api/v1";

  const state = {
    sessionId: sessionStorage.getItem("ai_session_id") || null,
    sessionToken: sessionStorage.getItem("ai_session_token") || null,
    currentQuestionId: null,
    questionNumber: 0,
    totalQuestions: 0,
    mode: "text",
    selectedFile: null,
    recognition: null,
    isListening: false,
    localStream: null,
    mediaRecorder: null,
    audioChunks: [],
    livekitRoom: null,
    remoteAvatarActive: false,
    lastSpokenText: "",
    soundMuted: false,
    audioCtx: null,
    answerTimerId: null,
    answerSecondsLeft: 120,
    videoIdleTimerId: null,
    voiceMonitorStream: null,
    voiceMonitorInterval: null,
    voiceMonitorActive: false,
    isAuthenticated: false,
    isDemo: false,
  };

  const $ = (id) => document.getElementById(id);

  function showAlert(message, isInfo = false) {
    const el = $("globalAlert");
    el.textContent = message;
    el.classList.remove("hidden", "alert-info");
    if (isInfo) el.classList.add("alert-info");
  }

  function clearAlert() {
    $("globalAlert").classList.add("hidden");
  }

  function setLoading(active, text = "Processing...") {
    $("loadingText").textContent = text;
    $("loadingOverlay").classList.toggle("hidden", !active);
  }

  function goToStep(stepNum) {
    for (let i = 1; i <= 6; i++) {
      $(`step${i}`).classList.toggle("hidden", i !== stepNum);
      const pill = document.querySelector(`.step[data-step="${i}"]`);
      if (pill) {
        pill.classList.toggle("active", i === stepNum);
        pill.classList.toggle("done", i < stepNum);
      }
    }
    const container = $("appContainer");
    if (container) {
      container.classList.toggle("wide-video", stepNum === 5 && state.mode === "video");
    }
    const hasSession = Boolean(state.sessionId && state.sessionToken);
    $("deleteSessionBtn").classList.toggle("hidden", !hasSession);
  }

  async function apiFetch(path, options = {}) {
    const headers = new Headers(options.headers || {});
    if (state.sessionToken) {
      headers.set("X-Session-Token", state.sessionToken);
    }
    if (!(options.body instanceof FormData) && !headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }
    const resp = await fetch(`${API_BASE}${path}`, { ...options, headers });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      const msg = data?.error?.message || "An unexpected error occurred.";
      throw new Error(msg);
    }
    return data;
  }

  function saveSession(id, token) {
    state.sessionId = id;
    state.sessionToken = token;
    sessionStorage.setItem("ai_session_id", id);
    sessionStorage.setItem("ai_session_token", token);
  }

  function clearSessionStorage() {
    state.sessionId = null;
    state.sessionToken = null;
    sessionStorage.removeItem("ai_session_id");
    sessionStorage.removeItem("ai_session_token");
  }

  // Step 1: Candidate Details
  $("candidateForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    clearAlert();
    $("errCandidateName").textContent = "";
    $("errTargetRole").textContent = "";

    const candidateName = $("candidateName").value.trim();
    const targetRole = $("targetRole").value.trim();
    const experienceLevel = $("experienceLevel").value;
    const difficulty = $("difficulty").value;
    const consentGiven = $("consentCheckbox").checked;

    let valid = true;
    if (candidateName.length < 2 || candidateName.length > 80) {
      $("errCandidateName").textContent = "Please enter a name between 2 and 80 characters.";
      valid = false;
    }
    if (targetRole.length < 2 || targetRole.length > 100) {
      $("errTargetRole").textContent = "Please enter a target role between 2 and 100 characters.";
      valid = false;
    }
    if (!consentGiven) {
      showAlert("Please acknowledge the practice and data processing notice to continue.");
      valid = false;
    }
    if (!valid) return;

    try {
      setLoading(true, "Creating your interview session...");
      const data = await apiFetch("/sessions", {
        method: "POST",
        body: JSON.stringify({
          candidate_name: candidateName,
          target_role: targetRole,
          experience_level: experienceLevel,
          difficulty,
          consent_given: consentGiven,
        }),
      });
      saveSession(data.session_id, data.session_token);
      goToStep(2);
    } catch (err) {
      hideTypingIndicator();
      showAlert(err.message);
    } finally {
      setLoading(false);
    }
  });

  // Step 2: Resume Upload
  const dropZone = $("dropZone");
  const fileInput = $("resumeFileInput");

  dropZone.addEventListener("click", () => fileInput.click());
  dropZone.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      fileInput.click();
    }
  });
  dropZone.addEventListener("dragover", (e) => {
    e.preventDefault();
    dropZone.classList.add("dragover");
  });
  dropZone.addEventListener("dragleave", () => dropZone.classList.remove("dragover"));
  dropZone.addEventListener("drop", (e) => {
    e.preventDefault();
    dropZone.classList.remove("dragover");
    if (e.dataTransfer.files.length) {
      handleFileSelection(e.dataTransfer.files[0]);
    }
  });
  fileInput.addEventListener("change", () => {
    if (fileInput.files.length) handleFileSelection(fileInput.files[0]);
  });

  async function handleFileSelection(file) {
    clearAlert();
    if (!file.name.toLowerCase().endsWith(".pdf")) {
      showAlert("Only PDF files are accepted.");
      return;
    }
    if (file.size > 5 * 1024 * 1024) {
      showAlert("File exceeds the 5 MB limit.");
      return;
    }

    const formData = new FormData();
    formData.append("file", file);

    try {
      setLoading(true, "Validating and extracting text from PDF...");
      const data = await apiFetch(`/sessions/${state.sessionId}/resume`, {
        method: "POST",
        body: formData,
      });
      $("uploadStatus").textContent = `Uploaded "${data.file_name}" (${data.char_count} characters extracted).`;
      $("uploadStatus").classList.remove("hidden");
      $("replaceResumeBtn").classList.remove("hidden");
      $("analyseResumeBtn").classList.remove("hidden");
      if (data.truncated && data.truncation_notice) {
        showAlert(data.truncation_notice, true);
      }
    } catch (err) {
      hideTypingIndicator();
      showAlert(err.message);
    } finally {
      setLoading(false);
    }
  }

  $("replaceResumeBtn").addEventListener("click", () => {
    fileInput.value = "";
    fileInput.click();
  });

  $("analyseResumeBtn").addEventListener("click", async () => {
    clearAlert();
    try {
      setLoading(true, "Analysing your resume with Groq AI...");
      const profile = await apiFetch(`/sessions/${state.sessionId}/resume/analyse`, {
        method: "POST",
      });
      const session = await apiFetch(`/sessions/${state.sessionId}`);
      renderResumeProfile(profile.analysis, session.target_role);
      goToStep(3);
    } catch (err) {
      hideTypingIndicator();
      showAlert(err.message);
    } finally {
      setLoading(false);
    }
  });

  // Step 3: Resume Analysis Review
  function renderResumeProfile(analysis, targetRole) {
    $("confirmRoleInput").value = targetRole || "";
    const notice = $("truncationNotice");
    if (analysis.truncated && analysis.truncation_notice) {
      notice.textContent = analysis.truncation_notice;
      notice.classList.remove("hidden");
    } else {
      notice.classList.add("hidden");
    }

    const view = $("resumeProfileView");
    view.innerHTML = "";

    const addSection = (title, htmlContent) => {
      const card = document.createElement("div");
      card.className = "subcard";
      const h = document.createElement("h3");
      h.textContent = title;
      card.appendChild(h);
      const body = document.createElement("div");
      body.innerHTML = htmlContent;
      card.appendChild(body);
      view.appendChild(card);
    };

    const escapeHtml = (str) =>
      String(str || "")
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;");

    addSection("Professional Summary", `<p>${escapeHtml(analysis.summary || "No summary extracted.")}</p>`);

    const skillsHtml = (analysis.skills || []).length
      ? `<div class="tags">${analysis.skills.map((s) => `<span class="tag">${escapeHtml(s)}</span>`).join("")}</div>`
      : "<p class='muted'>No skills explicitly listed.</p>";
    addSection("Skills & Technologies", skillsHtml);

    const expHtml = (analysis.experience || []).length
      ? `<ul>${analysis.experience
        .map(
          (e) =>
            `<li><strong>${escapeHtml(e.title || "Role")}</strong>` +
            (e.organisation ? ` at ${escapeHtml(e.organisation)}` : "") +
            (e.duration ? ` (${escapeHtml(e.duration)})` : "") +
            (e.evidence ? `<br><span class="muted small-text">${escapeHtml(e.evidence)}</span>` : "") +
            `</li>`
        )
        .join("")}</ul>`
      : "<p class='muted'>No work experience listed.</p>";
    addSection("Work Experience", expHtml);

    const projHtml = (analysis.projects || []).length
      ? `<ul>${analysis.projects
        .map(
          (p) =>
            `<li><strong>${escapeHtml(p.name)}</strong>: ${escapeHtml(p.description)}</li>`
        )
        .join("")}</ul>`
      : "<p class='muted'>No projects listed.</p>";
    addSection("Projects", projHtml);

    const missingHtml = (analysis.unclear_or_missing || []).length
      ? `<ul>${analysis.unclear_or_missing.map((m) => `<li>${escapeHtml(m)}</li>`).join("")}</ul>`
      : "<p class='muted'>None noted.</p>";
    addSection("Missing or Unclear Info", missingHtml);

    const topicsHtml = (analysis.recommended_topics || []).length
      ? `<div class="tags">${analysis.recommended_topics.map((t) => `<span class="tag">${escapeHtml(t)}</span>`).join("")}</div>`
      : "<p class='muted'>General role topics.</p>";
    addSection("Suggested Interview Topics", topicsHtml);
  }

  $("updateRoleBtn").addEventListener("click", async () => {
    clearAlert();
    const newRole = $("confirmRoleInput").value.trim();
    if (newRole.length < 2) {
      showAlert("Target role must be at least 2 characters.");
      return;
    }
    try {
      setLoading(true, "Updating target role...");
      await apiFetch(`/sessions/${state.sessionId}`, {
        method: "PATCH",
        body: JSON.stringify({ target_role: newRole }),
      });
      showAlert("Target role updated.", true);
    } catch (err) {
      hideTypingIndicator();
      showAlert(err.message);
    } finally {
      setLoading(false);
    }
  });

  $("backToUploadBtn").addEventListener("click", () => goToStep(2));
  $("toModeStepBtn").addEventListener("click", () => goToStep(4));

  // Step 4: Mode Selection
  $("startTextBtn").addEventListener("click", () => beginInterview("text"));

  $("startVideoBtn").addEventListener("click", async () => {
    clearAlert();
    if (!$("videoConsentCheckbox").checked) {
      showAlert("Please grant explicit consent for microphone/camera access before starting video mode.");
      return;
    }

    $("deviceCheckStatus").textContent = "Checking microphone & camera permissions...";
    try {
      if (navigator.mediaDevices && navigator.mediaDevices.getUserMedia) {
        stopLocalMedia();
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true, video: true });
        // Release immediately so Beyond Presence iframe has unblocked access
        stream.getTracks().forEach((t) => t.stop());
        $("deviceCheckStatus").textContent = "Devices ready.";
      }
    } catch (err) {
      $("deviceCheckStatus").textContent = "Camera/microphone permission denied.";
      showAlert("Camera/microphone permission was denied. You can enable it in your browser or use Text Interview mode.");
      return;
    }

    try {
      setLoading(true, "Connecting to Beyond Presence live interviewer...");
      await beginInterview("video", false);
    } catch (err) {
      showAlert(err.message);
    } finally {
      setLoading(false);
    }
  });

  async function initBeyondPresenceConnection() {
    const videoInfo = await apiFetch(`/sessions/${state.sessionId}/video/session`, {
      method: "POST",
      body: JSON.stringify({ consent_given: true }),
    });
    if (!videoInfo.available) {
      throw new Error(videoInfo.message || "Beyond Presence avatar is currently unavailable.");
    }
    await connectLiveKitAvatar(videoInfo);
  }

  async function connectLiveKitAvatar(videoInfo) {
    if (videoInfo.embed_url) {
      if (state.localStream) {
        state.localStream.getTracks().forEach((t) => t.stop());
        state.localStream = null;
      }
      const frame = $("avatarEmbedFrame");
      frame.src = videoInfo.embed_url;
      frame.classList.remove("hidden");
      $("avatarPlaceholder").classList.add("hidden");
      state.remoteAvatarActive = true;
      return;
    }
    if (!window.LivekitClient || !videoInfo.livekit_url || !videoInfo.livekit_token) {
      $("videoStatusText").textContent = `Beyond Presence room ${videoInfo.room_name} ready.`;
      return;
    }
    try {
      const { Room, RoomEvent } = window.LivekitClient;
      const room = new Room();
      room.on(RoomEvent.TrackSubscribed, (track) => {
        if (track.kind === "video") {
          const el = $("avatarVideo");
          track.attach(el);
          el.classList.remove("hidden");
          $("avatarPlaceholder").classList.add("hidden");
          state.remoteAvatarActive = true;
        } else if (track.kind === "audio") {
          track.attach($("avatarAudio"));
        }
      });
      await room.connect(videoInfo.livekit_url, videoInfo.livekit_token);
      state.livekitRoom = room;
    } catch {
      $("videoStatusText").textContent = "Could not connect to LiveKit room.";
    }
  }

  function stopLocalMedia() {
    if (state.livekitRoom) {
      try {
        state.livekitRoom.disconnect();
      } catch {
        // Ignore disconnect errors
      }
      state.livekitRoom = null;
      state.remoteAvatarActive = false;
    }
    const avatarVideo = $("avatarVideo");
    if (avatarVideo) {
      avatarVideo.srcObject = null;
      avatarVideo.classList.add("hidden");
    }
    const avatarFrame = $("avatarEmbedFrame");
    if (avatarFrame) {
      avatarFrame.src = "about:blank";
      avatarFrame.classList.add("hidden");
    }
    if (state.localStream) {
      state.localStream.getTracks().forEach((t) => t.stop());
      state.localStream = null;
    }
    stopVoiceActivityMonitor();
    stopVideoIdleTimer();
    stopAnswerTimer();
  }

  const delay = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

  function setChatInputEnabled(enabled) {
    const input = $("answerInput");
    const submitBtn = $("submitAnswerBtn");
    const skipBtn = $("skipQuestionBtn");
    if (input) input.disabled = !enabled;
    if (submitBtn) submitBtn.disabled = !enabled;
    if (skipBtn) skipBtn.disabled = !enabled;
  }

  const ANSWER_TIMEOUT_SECONDS = 120;

  function formatTimer(seconds) {
    const mins = Math.floor(seconds / 60);
    const secs = seconds % 60;
    return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
  }

  function stopAnswerTimer() {
    if (state.answerTimerId) {
      clearInterval(state.answerTimerId);
      clearTimeout(state.answerTimerId);
      state.answerTimerId = null;
    }
    const pill = $("answerTimer");
    if (pill) {
      pill.classList.add("hidden");
      pill.classList.remove("warning", "danger");
    }
  }

  const VIDEO_IDLE_MS = 60 * 1000;

  function stopVideoIdleTimer() {
    if (state.videoIdleTimerId) {
      clearTimeout(state.videoIdleTimerId);
      state.videoIdleTimerId = null;
    }
  }

  function resetVideoIdleTimer() {
    if (state.mode !== "video" || !state.voiceMonitorActive) return;
    stopVideoIdleTimer();
    state.videoIdleTimerId = setTimeout(() => {
      if (state.mode === "video" && state.voiceMonitorActive) {
        endVideoInterviewOnIdle();
      }
    }, VIDEO_IDLE_MS);
  }

  function stopVoiceActivityMonitor() {
    state.voiceMonitorActive = false;
    if (state.voiceMonitorInterval) {
      clearInterval(state.voiceMonitorInterval);
      state.voiceMonitorInterval = null;
    }
    if (state.voiceMonitorStream) {
      state.voiceMonitorStream.getTracks().forEach((t) => t.stop());
      state.voiceMonitorStream = null;
    }
  }

  async function startVoiceActivityMonitor() {
    stopVoiceActivityMonitor();
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx || !navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) return;

    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const ctx = state.audioCtx || new AudioCtx();
      state.audioCtx = ctx;
      if (ctx.state === "suspended") await ctx.resume();

      const source = ctx.createMediaStreamSource(stream);
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 256;
      source.connect(analyser);

      const data = new Uint8Array(analyser.frequencyBinCount);
      state.voiceMonitorStream = stream;
      state.voiceMonitorActive = true;
      resetVideoIdleTimer();

      state.voiceMonitorInterval = setInterval(() => {
        if (state.mode !== "video" || !state.voiceMonitorActive) return;
        analyser.getByteTimeDomainData(data);
        let sumSq = 0;
        for (let i = 0; i < data.length; i++) {
          const norm = (data[i] - 128) / 128;
          sumSq += norm * norm;
        }
        const rms = Math.sqrt(sumSq / data.length);
        // Any voice above background noise resets the 1-minute silence timer & account idle timer
        if (rms > 0.015) {
          resetVideoIdleTimer();
          resetIdleTimer();
        }
      }, 250);
    } catch {
      // If browser blocks concurrent mic read, do not blindly end the active call
      state.voiceMonitorActive = false;
    }
  }

  async function endVideoInterviewOnIdle() {
    stopLocalMedia();
    try {
      await apiFetch(`/sessions/${state.sessionId}/interview/end`, { method: "POST" });
    } catch {
      // Ignore if already completed
    }
    const restart = await showConfirmModal({
      title: "Video Interview Ended",
      message: "No voice was received for 1 minute. Would you like to restart the Beyond Presence video interview or view your scorecard?",
      confirmText: "Restart Video Interview",
      cancelText: "View Scorecard",
      danger: false,
    });
    if (restart) {
      await beginInterview("video", false);
    } else {
      await generateAndShowScorecard();
    }
  }

  function startAnswerTimer() {
    stopAnswerTimer();
    const pill = $("answerTimer");
    if (state.mode === "video") {
      if (pill) pill.classList.add("hidden");
      resetVideoIdleTimer();
      return;
    }

    state.answerSecondsLeft = ANSWER_TIMEOUT_SECONDS;
    if (!pill) return;
    pill.textContent = `Time: ${formatTimer(state.answerSecondsLeft)}`;
    pill.classList.remove("hidden", "warning", "danger");

    state.answerTimerId = setInterval(() => {
      state.answerSecondsLeft -= 1;
      if (state.answerSecondsLeft <= 0) {
        stopAnswerTimer();
        sendAnswer(true, true);
        return;
      }
      pill.textContent = `Time: ${formatTimer(state.answerSecondsLeft)}`;
      if (state.answerSecondsLeft <= 15) {
        pill.classList.remove("warning");
        pill.classList.add("danger");
      } else if (state.answerSecondsLeft <= 30) {
        pill.classList.add("warning");
      }
    }, 1000);
  }

  // Step 5: Interview Execution
  async function beginInterview(mode, preserveAlert = false) {
    if (!preserveAlert) clearAlert();
    state.mode = mode;
    try {
      setLoading(
        true,
        mode === "video"
          ? "Preparing your personalised questions & connecting Beyond Presence..."
          : "Generating your personalised interview plan..."
      );

      const data = await apiFetch(`/sessions/${state.sessionId}/interview/start`, {
        method: "POST",
        body: JSON.stringify({ mode, consent_given: true }),
      });

      if (mode === "video") {
        await initBeyondPresenceConnection();
      }
      setLoading(false);

      state.currentQuestionId = data.current_question.question_id;
      state.questionNumber = data.question_number;
      state.totalQuestions = data.total_questions;

      $("chatLog").innerHTML = "";
      updateInterviewHeader();
      goToStep(5);

      if (mode === "video") {
        startVoiceActivityMonitor();
        return;
      }

      setChatInputEnabled(false);

      // 1. Wait 2s, then introduce interviewer
      showTypingIndicator();
      await delay(2000);
      hideTypingIndicator();
      appendMessage("interviewer", data.intro_message);

      // 2. Ask/acknowledge candidate background before showing first question
      showTypingIndicator();
      await delay(1500);
      hideTypingIndicator();
      const warmPrompt = "I've reviewed your resume and tailored this session to your experience. Whenever you're ready, here is your first question:";
      appendMessage("interviewer", warmPrompt);

      // 3. Show first question
      showTypingIndicator();
      await delay(1500);
      hideTypingIndicator();
      appendMessage("interviewer", data.current_question.question);
      setChatInputEnabled(true);
      startAnswerTimer();
      $("answerInput").focus();
    } catch (err) {
      hideTypingIndicator();
      setChatInputEnabled(true);
      showAlert(err.message);
    } finally {
      setLoading(false);
    }
  }

  function updateInterviewHeader() {
    const isVideo = state.mode === "video";
    $("interviewModeTitle").textContent = isVideo ? "Live Avatar Interview" : "Text Interview";
    $("videoPanel").classList.toggle("hidden", !isVideo);
    $("switchToTextBtn").classList.toggle("hidden", !isVideo);
    $("soundToggleBtn").classList.toggle("hidden", isVideo);
    $("chatLog").classList.toggle("hidden", isVideo);
    $("answerForm").classList.toggle("hidden", isVideo);
    $("questionProgress").textContent = isVideo
      ? "Live Beyond Presence Session"
      : `Question ${state.questionNumber} of ${state.totalQuestions}`;
    const container = $("appContainer");
    if (container) {
      container.classList.toggle("wide-video", isVideo);
    }
  }

  function playChatSound(speaker) {
    if (state.soundMuted) return;
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return;
    try {
      if (!state.audioCtx) {
        state.audioCtx = new AudioCtx();
      }
      if (state.audioCtx.state === "suspended") {
        state.audioCtx.resume();
      }
      const ctx = state.audioCtx;
      const now = ctx.currentTime;

      if (speaker === "candidate") {
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        osc.type = "sine";
        osc.frequency.setValueAtTime(520, now);
        osc.frequency.exponentialRampToValueAtTime(780, now + 0.08);
        gain.gain.setValueAtTime(0.08, now);
        gain.gain.exponentialRampToValueAtTime(0.001, now + 0.1);
        osc.connect(gain);
        gain.connect(ctx.destination);
        osc.start(now);
        osc.stop(now + 0.11);
      } else {
        // Gentle two-note incoming chime
        [659.25, 880].forEach((freq, idx) => {
          const osc = ctx.createOscillator();
          const gain = ctx.createGain();
          const start = now + idx * 0.075;
          osc.type = "sine";
          osc.frequency.setValueAtTime(freq, start);
          gain.gain.setValueAtTime(0.08, start);
          gain.gain.exponentialRampToValueAtTime(0.001, start + 0.14);
          osc.connect(gain);
          gain.connect(ctx.destination);
          osc.start(start);
          osc.stop(start + 0.15);
        });
      }
    } catch {
      // Ignore audio context errors if blocked by browser autoplay policy
    }
  }

  function appendMessage(speaker, text, timestamp = null, playSound = true) {
    const log = $("chatLog");
    const row = document.createElement("div");
    row.className = `chat-row ${speaker}`;

    if (speaker === "interviewer") {
      const av = document.createElement("div");
      av.className = "chat-avatar";
      av.textContent = "AI";
      row.appendChild(av);
    }

    const wrap = document.createElement("div");
    wrap.className = "chat-bubble-wrap";

    const box = document.createElement("div");
    box.className = "chat-msg";
    box.textContent = text;

    const meta = document.createElement("div");
    meta.className = "chat-meta";
    const dt = timestamp ? new Date(timestamp) : new Date();
    const timeStr = dt.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
    meta.textContent = speaker === "candidate" ? `${timeStr} • Seen` : `AI Interviewer • ${timeStr}`;

    wrap.appendChild(box);
    wrap.appendChild(meta);
    row.appendChild(wrap);
    log.appendChild(row);
    log.scrollTop = log.scrollHeight;
    if (playSound) {
      playChatSound(speaker);
    }
  }

  function showTypingIndicator() {
    hideTypingIndicator();
    const log = $("chatLog");
    const row = document.createElement("div");
    row.id = "typingIndicator";
    row.className = "chat-row interviewer";
    row.innerHTML = `
      <div class="chat-avatar">AI</div>
      <div class="chat-bubble-wrap">
        <div class="chat-msg">
          <div class="typing-dots"><span></span><span></span><span></span></div>
        </div>
      </div>
    `;
    log.appendChild(row);
    log.scrollTop = log.scrollHeight;
  }

  function hideTypingIndicator() {
    const el = $("typingIndicator");
    if (el) el.remove();
  }

  // Tear down Beyond Presence embed only on explicit call-ended events
  window.addEventListener("message", (event) => {
    if (!event.origin || !event.origin.includes("bey.chat")) return;
    const rawType =
      typeof event.data === "string"
        ? event.data
        : event.data && (event.data.type || event.data.event || event.data.status || "");
    const evtName = String(rawType || "").trim().toLowerCase();
    const endedEvents = new Set([
      "call_ended",
      "call-ended",
      "meeting_ended",
      "meeting-ended",
      "hangup",
      "disconnected",
    ]);
    if (endedEvents.has(evtName)) {
      const avatarFrame = $("avatarEmbedFrame");
      if (avatarFrame) {
        avatarFrame.src = "about:blank";
        avatarFrame.classList.add("hidden");
      }
      const placeholder = $("avatarPlaceholder");
      if (placeholder) placeholder.classList.remove("hidden");
      $("videoStatusText").textContent = "Avatar call ended. Click End Interview to view your scorecard.";
      state.remoteAvatarActive = false;
    }
  });

  const SOUND_ON_SVG = `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><path d="M15.54 8.46a5 5 0 0 1 0 7.07"/><path d="M19.07 4.93a10 10 0 0 1 0 14.14"/></svg>`;
  const SOUND_OFF_SVG = `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><line x1="23" x2="17" y1="9" y2="15"/><line x1="17" x2="23" y1="9" y2="15"/></svg>`;

  $("soundToggleBtn").addEventListener("click", () => {
    state.soundMuted = !state.soundMuted;
    $("soundToggleBtn").innerHTML = state.soundMuted ? SOUND_OFF_SVG : SOUND_ON_SVG;
    $("soundToggleBtn").setAttribute(
      "aria-label",
      state.soundMuted ? "Unmute chat sound" : "Mute chat sound"
    );
  });

  $("switchToTextBtn").addEventListener("click", () => {
    state.mode = "text";
    stopLocalMedia();
    updateInterviewHeader();
    showAlert("Switched to Text Interview mode. Your transcript is preserved.", true);
  });

  async function sendAnswer(skipped = false, timedOut = false) {
    clearAlert();
    const answerText = $("answerInput").value.trim();
    if (!skipped && !answerText) {
      showAlert("Please enter an answer or click Skip Question.");
      return;
    }

    stopAnswerTimer();
    const submittedAt = Date.now();
    if (timedOut) {
      appendMessage("candidate", "No answer submitted within 2 minutes — question skipped.");
    } else {
      appendMessage("candidate", skipped ? "Skipped this question." : answerText);
    }
    $("answerInput").value = "";
    setChatInputEnabled(false);

    try {
      showTypingIndicator();
      const res = await apiFetch(`/sessions/${state.sessionId}/interview/answer`, {
        method: "POST",
        body: JSON.stringify({
          question_id: state.currentQuestionId,
          answer_text: answerText,
          skipped,
        }),
      });

      const elapsed = Date.now() - submittedAt;
      if (elapsed < 1000) {
        await delay(1000 - elapsed);
      }
      hideTypingIndicator();

      if (timedOut) {
        appendMessage(
          "interviewer",
          "No worries — 2 minutes passed, so I skipped that question. Suggestion: Try outlining your core idea first, then add one concrete example from your project."
        );
        showAlert(
          "Question auto-skipped after 2 minutes. Tip: Even a brief 2–3 sentence answer helps you earn partial rubric points.",
          true
        );
      }

      if (res.is_complete) {
        stopLocalMedia();
        await generateAndShowScorecard();
        return;
      }

      if (res.next_question) {
        state.currentQuestionId = res.next_question.question_id;
        state.questionNumber = res.question_number;
        state.totalQuestions = res.total_questions;
        appendMessage("interviewer", res.next_question.question);
        updateInterviewHeader();
        startAnswerTimer();
      }
    } catch (err) {
      hideTypingIndicator();
      showAlert(err.message);
      startAnswerTimer();
    } finally {
      setChatInputEnabled(true);
      $("answerInput").focus();
    }
  }

  $("answerForm").addEventListener("submit", (e) => {
    e.preventDefault();
    sendAnswer(false);
  });

  $("skipQuestionBtn").addEventListener("click", () => sendAnswer(true));

  function showConfirmModal({ title, message, confirmText = "Confirm", cancelText = "Cancel", danger = false }) {
    return new Promise((resolve) => {
      const modal = $("confirmModal");
      const titleEl = $("modalTitle");
      const msgEl = $("modalMessage");
      const cancelBtn = $("modalCancelBtn");
      const confirmBtn = $("modalConfirmBtn");

      titleEl.textContent = title;
      msgEl.textContent = message;
      cancelBtn.textContent = cancelText;
      confirmBtn.textContent = confirmText;
      confirmBtn.className = danger ? "btn btn-danger" : "btn btn-primary";
      modal.classList.remove("hidden");

      const cleanup = (result) => {
        modal.classList.add("hidden");
        cancelBtn.removeEventListener("click", onCancel);
        confirmBtn.removeEventListener("click", onConfirm);
        modal.removeEventListener("click", onBackdrop);
        resolve(result);
      };
      const onCancel = () => cleanup(false);
      const onConfirm = () => cleanup(true);
      const onBackdrop = (e) => {
        if (e.target === modal) cleanup(false);
      };

      cancelBtn.addEventListener("click", onCancel);
      confirmBtn.addEventListener("click", onConfirm);
      modal.addEventListener("click", onBackdrop);
    });
  }

  $("endInterviewBtn").addEventListener("click", async () => {
    const confirmed = await showConfirmModal({
      title: "End Interview Session?",
      message: "Your answered questions will be saved and evaluated immediately to generate your scorecard.",
      confirmText: "End & Score",
      danger: true,
    });
    if (!confirmed) return;

    clearAlert();
    stopLocalMedia();
    try {
      setLoading(true, "Ending interview and generating scorecard...");
      await apiFetch(`/sessions/${state.sessionId}/interview/end`, { method: "POST" });
      await generateAndShowScorecard();
    } catch (err) {
      showAlert(err.message);
      setLoading(false);
    }
  });

  // Step 6: Scorecard
  async function generateAndShowScorecard() {
    setLoading(true, "Evaluating your answers against the rubric...");
    try {
      const scorecard = await apiFetch(`/sessions/${state.sessionId}/evaluate`, {
        method: "POST",
      });
      renderScorecard(scorecard);
      goToStep(6);
    } finally {
      setLoading(false);
    }
  }

  function renderScorecard(sc) {
    const dateStr = new Date(sc.interview_date).toLocaleDateString();
    $("scorecardMeta").textContent = `${sc.candidate_name} • ${sc.target_role} • ${sc.mode.toUpperCase()} mode • ${dateStr}`;
    $("overallScoreValue").textContent = sc.overall_score;
    $("scorecardDisclaimer").textContent = sc.disclaimer;

    const dimGrid = $("dimensionsGrid");
    dimGrid.innerHTML = "";
    sc.dimensions.forEach((d) => {
      const box = document.createElement("div");
      box.className = "dim-card";
      const hasScore = !d.not_enough_evidence && d.score !== null;
      const pct = hasScore ? Math.max(0, Math.min(100, Number(d.score))) : 0;
      const scoreText = hasScore ? `${d.score} / 100` : "Not enough evidence";
      box.innerHTML = `
        <div class="dim-top">
          <h4></h4>
          <span class="dim-weight">${d.weight}%</span>
        </div>
        <div class="dim-score-val">${scoreText}</div>
        <div class="dim-bar-track"><div class="dim-bar-fill" style="width: ${pct}%"></div></div>
        <p class="small-text muted"></p>
      `;
      box.querySelector("h4").textContent = d.dimension;
      box.querySelector(".muted").textContent = d.explanation;
      dimGrid.appendChild(box);
    });

    const fillList = (elId, items) => {
      const ul = $(elId);
      ul.innerHTML = "";
      items.forEach((item) => {
        const li = document.createElement("li");
        li.textContent = item;
        ul.appendChild(li);
      });
    };
    fillList("strengthsList", sc.strengths);
    fillList("improvementsList", sc.improvement_areas);

    const tags = $("topicsTags");
    tags.innerHTML = "";
    (sc.suggested_topics || []).forEach((t) => {
      const span = document.createElement("span");
      span.className = "tag";
      span.textContent = t;
      tags.appendChild(span);
    });

    const sampleBox = $("sampleImprovementBox");
    if (sc.sample_improvement) {
      sampleBox.classList.remove("hidden");
      $("sampleQuestionText").textContent = `Question: ${sc.sample_improvement.question}`;
      $("sampleAnswerText").textContent = sc.sample_improvement.sample_answer;
      $("sampleWhyText").textContent = `Why this works: ${sc.sample_improvement.why_it_works}`;
    } else {
      sampleBox.classList.add("hidden");
    }

    const fbList = $("questionFeedbackList");
    fbList.innerHTML = "";
    sc.question_feedback.forEach((qf) => {
      const item = document.createElement("div");
      item.className = "qf-card";
      const pillClass = qf.skipped ? "qf-score-pill skipped" : "qf-score-pill";
      const pillText = qf.skipped ? "Skipped / Unanswered" : `${qf.score} / ${qf.max_score}`;
      item.innerHTML = `
        <div class="qf-head">
          <h4>${qf.question_id.toUpperCase()}</h4>
          <span class="${pillClass}">${pillText}</span>
        </div>
        <p class="q-text"></p>
        <p class="small-text muted a-text"></p>
        <p class="small-text f-text"></p>
      `;
      item.querySelector(".q-text").textContent = qf.question;
      item.querySelector(".a-text").textContent = `Your answer: ${qf.answer_summary}`;
      item.querySelector(".f-text").textContent = qf.feedback;
      fbList.appendChild(item);
    });
  }

  $("retryInterviewBtn").addEventListener("click", () => goToStep(4));

  $("deleteSessionBtn").addEventListener("click", async () => {
    if (!state.sessionId) return;
    const confirmed = await showConfirmModal({
      title: "Delete Current Session?",
      message: "This will permanently remove your resume, transcript, and scorecard for this session.",
      confirmText: "Delete Session",
      danger: true,
    });
    if (!confirmed) return;

    try {
      await apiFetch(`/sessions/${state.sessionId}`, { method: "DELETE" });
    } catch {
      // Ignore if already deleted
    }
    clearSessionStorage();
    location.reload();
  });

  $("logoutBtn").addEventListener("click", async () => {
    const confirmed = await showConfirmModal({
      title: "Log Out of AI Interviewer?",
      message: "For your privacy, logging out will clear your current session details and return you to the login screen.",
      confirmText: "Log Out",
      danger: true,
    });
    if (!confirmed) return;
    await performSecureLogout(false);
  });

  const IDLE_TIMEOUT_MS = 10 * 60 * 1000;
  let idleTimerId = null;

  async function performSecureLogout(isIdleTimeout = false) {
    if (idleTimerId) {
      clearTimeout(idleTimerId);
      idleTimerId = null;
    }
    stopLocalMedia();
    if (state.sessionId && state.sessionToken) {
      try {
        await apiFetch(`/sessions/${state.sessionId}`, { method: "DELETE" });
      } catch {
        // Ignore if session already removed
      }
    }
    try {
      await fetch("/api/v1/auth/logout", { method: "POST" });
    } catch {
      // Ignore network errors on logout
    }
    clearSessionStorage();
    try {
      localStorage.clear();
    } catch {
      // Ignore storage errors
    }
    let redirectUrl = "/login";
    if (isIdleTimeout) {
      if (state.isAuthenticated) {
        redirectUrl = "/login?reason=idle";
      } else if (state.isDemo) {
        redirectUrl = "/login?reason=demo_idle";
      } else {
        redirectUrl = "/login?reason=guest_idle";
      }
    }
    window.location.href = redirectUrl;
  }

  function resetIdleTimer() {
    if (idleTimerId) clearTimeout(idleTimerId);
    idleTimerId = setTimeout(() => {
      performSecureLogout(true);
    }, IDLE_TIMEOUT_MS);
  }

  ["mousemove", "mousedown", "keydown", "touchstart", "scroll", "input"].forEach((evt) => {
    document.addEventListener(
      evt,
      () => {
        resetIdleTimer();
        resetVideoIdleTimer();
      },
      { passive: true }
    );
  });
  resetIdleTimer();

  // Restore session on browser refresh
  async function restoreSession() {
    if (!state.sessionId || !state.sessionToken) {
      goToStep(1);
      return;
    }
    try {
      const session = await apiFetch(`/sessions/${state.sessionId}`);
      if (session.status === "created") {
        goToStep(2);
      } else if (session.status === "resume_uploaded") {
        $("uploadStatus").textContent = "Resume already uploaded. Ready for AI analysis.";
        $("uploadStatus").classList.remove("hidden");
        $("analyseResumeBtn").classList.remove("hidden");
        goToStep(2);
      } else if (session.status === "analysed") {
        const prof = await apiFetch(`/sessions/${state.sessionId}/resume`);
        renderResumeProfile(prof.analysis, session.target_role);
        goToStep(3);
      } else if (session.status === "in_progress") {
        const transcript = await apiFetch(`/sessions/${state.sessionId}/interview/transcript`);
        $("chatLog").innerHTML = "";
        let lastQId = null;
        transcript.messages.forEach((m) => {
          appendMessage(m.speaker, m.message_text, m.created_at, false);
          if (m.speaker === "interviewer") lastQId = m.question_id;
        });
        state.mode = session.mode || "text";
        state.currentQuestionId = lastQId;
        state.questionNumber = (session.current_question_index || 0) + 1;
        state.totalQuestions = session.total_questions || 8;
        updateInterviewHeader();
        goToStep(5);
        if (state.mode === "video") {
          initBeyondPresenceConnection()
            .then(() => startVoiceActivityMonitor())
            .catch((err) => showAlert(err.message));
        }
      } else if (session.status === "completed") {
        try {
          const result = await apiFetch(`/sessions/${state.sessionId}/result`);
          renderScorecard(result);
          goToStep(6);
        } catch {
          goToStep(4);
        }
      }
    } catch {
      clearSessionStorage();
      goToStep(1);
    }
  }

  async function loadCurrentUser() {
    try {
      const resp = await fetch("/api/v1/auth/me");
      if (!resp.ok) {
        state.isAuthenticated = false;
        state.isDemo = false;
        return;
      }
      const data = await resp.json();
      const user = data?.user;
      state.isDemo = Boolean(user?.is_demo);
      state.isAuthenticated = Boolean(user && !user.is_demo);
      const name = user?.full_name;
      if (name && !user.is_demo) {
        const pill = $("userPill");
        pill.textContent = name;
        pill.classList.remove("hidden");
        const nameInput = $("candidateName");
        if (nameInput && !nameInput.value) {
          nameInput.value = name;
        }
      }
    } catch {
      state.isAuthenticated = false;
      state.isDemo = false;
    }
  }

  loadCurrentUser();
  restoreSession();
})();
