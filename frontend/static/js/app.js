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
    const hasSession = Boolean(state.sessionId && state.sessionToken);
    $("sessionBadge").classList.toggle("hidden", !hasSession);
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
        state.localStream = stream;
        const localVideo = $("localVideo");
        localVideo.srcObject = stream;
        localVideo.classList.remove("hidden");
        $("deviceCheckStatus").textContent = "Devices ready.";
      }
    } catch {
      $("deviceCheckStatus").textContent = "Camera/microphone permission denied.";
      showAlert("Camera/microphone permission was denied. You can enable it in your browser or use Text Interview mode.");
      return;
    }

    try {
      setLoading(true, "Initialising Beyond Presence video session...");
      const videoInfo = await apiFetch(`/sessions/${state.sessionId}/video/session`, {
        method: "POST",
        body: JSON.stringify({ consent_given: true }),
      });
      if (!videoInfo.available) {
        $("videoStatusText").textContent =
          videoInfo.message || "Local Video & Voice Mode active.";
        await beginInterview("video", false);
        return;
      }
      await connectLiveKitAvatar(videoInfo);
      await beginInterview("video", false);
    } catch (err) {
      $("videoStatusText").textContent = "Local Video & Voice Mode (cloud avatar unavailable).";
      showAlert(`${err.message} Continuing in local Video & Voice mode.`, true);
      await beginInterview("video", true);
    } finally {
      setLoading(false);
    }
  });

  async function connectLiveKitAvatar(videoInfo) {
    if (videoInfo.embed_url) {
      // Stop duplicate local camera preview since bey.chat already shows self-view
      if (state.localStream) {
        state.localStream.getVideoTracks().forEach((t) => t.stop());
      }
      const localVideo = $("localVideo");
      if (localVideo) {
        localVideo.srcObject = null;
        localVideo.classList.add("hidden");
      }
      const localStage = $("localStage");
      if (localStage) localStage.classList.add("hidden");
      const grid = $("videoStageGrid");
      if (grid) grid.classList.add("single-stage");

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
      $("videoStatusText").textContent = `Connected to Beyond Presence Avatar (${videoInfo.room_name})`;
    } catch {
      $("videoStatusText").textContent = "Could not connect to LiveKit room; using Local Video & Voice Mode.";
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
    const localStage = $("localStage");
    if (localStage) localStage.classList.remove("hidden");
    const grid = $("videoStageGrid");
    if (grid) grid.classList.remove("single-stage");
    const videoPanel = $("videoPanel");
    if (videoPanel && state.mode !== "video") {
      videoPanel.classList.add("hidden");
    }
    const avatarPlaceholder = $("avatarPlaceholder");
    if (avatarPlaceholder) {
      avatarPlaceholder.classList.remove("hidden");
    }
    if (state.localStream) {
      state.localStream.getTracks().forEach((t) => t.stop());
      state.localStream = null;
    }
    const localVideo = $("localVideo");
    if (localVideo) {
      localVideo.srcObject = null;
      localVideo.classList.add("hidden");
    }
    if ("speechSynthesis" in window) {
      window.speechSynthesis.cancel();
    }
    const avatarCircle = $("localAvatarVisual");
    if (avatarCircle) avatarCircle.classList.remove("speaking");
    const badge = $("speakingBadge");
    if (badge) badge.classList.add("hidden");
  }

  function pickNaturalVoice() {
    if (!("speechSynthesis" in window)) return null;
    const voices = window.speechSynthesis.getVoices() || [];
    if (!voices.length) return null;
    const preferredNames = [
      "Microsoft Guy Online",
      "Microsoft Andrew",
      "Microsoft Brian",
      "Google UK English Male",
      "Google US English",
      "Microsoft Mark",
      "Microsoft David",
    ];
    for (const name of preferredNames) {
      const match = voices.find((v) => v.name.includes(name));
      if (match) return match;
    }
    return voices.find((v) => v.lang && v.lang.toLowerCase().startsWith("en")) || voices[0];
  }

  function speakText(text) {
    if (state.mode !== "video" || state.remoteAvatarActive || !("speechSynthesis" in window) || !text) return;
    state.lastSpokenText = text;
    window.speechSynthesis.cancel();
    const utter = new SpeechSynthesisUtterance(text);
    const voice = pickNaturalVoice();
    if (voice) utter.voice = voice;
    utter.lang = "en-US";
    utter.rate = 0.98;
    utter.pitch = 1.0;

    const avatarFrame = $("localAvatarVisual");
    const badge = $("speakingBadge");
    utter.onstart = () => {
      if (avatarFrame) avatarFrame.classList.add("speaking");
      if (badge) badge.classList.remove("hidden");
    };
    const stopAnim = () => {
      if (avatarFrame) avatarFrame.classList.remove("speaking");
      if (badge) badge.classList.add("hidden");
    };
    utter.onend = stopAnim;
    utter.onerror = stopAnim;
    window.speechSynthesis.speak(utter);
  }

  if ("speechSynthesis" in window) {
    window.speechSynthesis.onvoiceschanged = () => pickNaturalVoice();
  }

  // Step 5: Interview Execution
  async function beginInterview(mode, preserveAlert = false) {
    if (!preserveAlert) clearAlert();
    state.mode = mode;
    try {
      setLoading(true, "Generating your personalised interview plan...");
      const data = await apiFetch(`/sessions/${state.sessionId}/interview/start`, {
        method: "POST",
        body: JSON.stringify({ mode, consent_given: true }),
      });
      state.currentQuestionId = data.current_question.question_id;
      state.questionNumber = data.question_number;
      state.totalQuestions = data.total_questions;

      $("chatLog").innerHTML = "";
      appendMessage("interviewer", data.intro_message);
      appendMessage("interviewer", data.current_question.question);
      updateInterviewHeader();
      goToStep(5);
      if (mode === "video") {
        speakText(`${data.intro_message} Here is your first question: ${data.current_question.question}`);
      }
    } catch (err) {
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
    $("questionProgress").textContent = `Question ${state.questionNumber} of ${state.totalQuestions}`;
  }

  function appendMessage(speaker, text) {
    const log = $("chatLog");
    const box = document.createElement("div");
    box.className = `chat-msg ${speaker}`;
    const label = document.createElement("span");
    label.className = "chat-speaker";
    label.textContent = speaker === "interviewer" ? "AI Interviewer" : "You";
    const body = document.createElement("div");
    body.textContent = text;
    box.appendChild(label);
    box.appendChild(body);
    log.appendChild(box);
    log.scrollTop = log.scrollHeight;
  }

  // Tear down Beyond Presence embed if the call inside the iframe ends
  window.addEventListener("message", (event) => {
    if (!event.origin || !event.origin.includes("bey.chat")) return;
    const payload = typeof event.data === "string" ? event.data.toLowerCase() : JSON.stringify(event.data || {}).toLowerCase();
    if (payload.includes("end") || payload.includes("hangup") || payload.includes("disconnect") || payload.includes("leave")) {
      const avatarFrame = $("avatarEmbedFrame");
      if (avatarFrame) {
        avatarFrame.src = "about:blank";
        avatarFrame.classList.add("hidden");
      }
      const placeholder = $("avatarPlaceholder");
      if (placeholder) placeholder.classList.remove("hidden");
      $("videoStatusText").textContent = "Avatar call ended. Continue with voice/text below or click End Interview.";
      state.remoteAvatarActive = false;
    }
  });

  $("replayAudioBtn").addEventListener("click", () => {
    if (state.lastSpokenText) {
      speakText(state.lastSpokenText);
    }
  });

  $("switchToTextBtn").addEventListener("click", () => {
    state.mode = "text";
    stopLocalMedia();
    updateInterviewHeader();
    showAlert("Switched to Text Interview mode. Your transcript is preserved.", true);
  });

  // Voice Recording + Groq Whisper Speech-to-Text for Video Mode
  $("micToggleBtn").addEventListener("click", async () => {
    clearAlert();

    // Stop active recording and transcribe + submit
    if (state.isListening && state.mediaRecorder) {
      state.mediaRecorder.stop();
      return;
    }

    if (typeof MediaRecorder === "undefined") {
      showAlert("Audio recording is not supported in this browser. Please type your answer below.", true);
      return;
    }

    try {
      let audioStream = state.localStream;
      if (!audioStream || !audioStream.getAudioTracks().length) {
        audioStream = await navigator.mediaDevices.getUserMedia({ audio: true });
      }
      const audioOnlyStream = new MediaStream(audioStream.getAudioTracks());
      const mimeType = MediaRecorder.isTypeSupported("audio/webm") ? "audio/webm" : "";
      const recorder = mimeType
        ? new MediaRecorder(audioOnlyStream, { mimeType })
        : new MediaRecorder(audioOnlyStream);

      state.audioChunks = [];
      state.mediaRecorder = recorder;

      recorder.ondataavailable = (event) => {
        if (event.data && event.data.size > 0) {
          state.audioChunks.push(event.data);
        }
      };

      recorder.onstart = () => {
        if ("speechSynthesis" in window) window.speechSynthesis.cancel();
        state.isListening = true;
        $("micToggleBtn").textContent = "Stop & Send Answer";
        $("micToggleBtn").classList.remove("btn-secondary");
        $("micToggleBtn").classList.add("btn-danger");
        $("micStatus").textContent = "Listening... speak your answer, then click Stop & Send Answer.";
      };

      recorder.onstop = async () => {
        state.isListening = false;
        $("micToggleBtn").textContent = "Start Speaking (Mic)";
        $("micToggleBtn").classList.remove("btn-danger");
        $("micToggleBtn").classList.add("btn-secondary");

        const blob = new Blob(state.audioChunks, { type: recorder.mimeType || "audio/webm" });
        state.audioChunks = [];
        if (blob.size < 100) {
          $("micStatus").textContent = "No audio captured. Try speaking again.";
          return;
        }

        try {
          $("micStatus").textContent = "Transcribing your voice...";
          setLoading(true, "Transcribing your voice answer...");
          const formData = new FormData();
          formData.append("file", blob, "answer.webm");
          const res = await apiFetch(`/sessions/${state.sessionId}/interview/transcribe`, {
            method: "POST",
            body: formData,
          });
          const transcript = (res.text || "").trim();
          if (!transcript) {
            $("micStatus").textContent = "Could not hear speech clearly. Please try again or type below.";
            return;
          }
          const existing = $("answerInput").value.trim();
          $("answerInput").value = existing ? `${existing} ${transcript}` : transcript;
          $("micStatus").textContent = "Transcribed! Submitting answer...";
          await sendAnswer(false);
          $("micStatus").textContent = "Microphone idle";
        } catch (err) {
          $("micStatus").textContent = "Voice transcription failed; you can type below.";
          showAlert(err.message);
        } finally {
          setLoading(false);
        }
      };

      recorder.start();
    } catch {
      $("micStatus").textContent = "Microphone access denied.";
      showAlert("Could not access your microphone. Please allow microphone permission or type below.");
    }
  });

  async function sendAnswer(skipped = false) {
    clearAlert();
    const answerText = $("answerInput").value.trim();
    if (!skipped && !answerText) {
      showAlert("Please enter an answer or click Skip Question.");
      return;
    }

    try {
      setLoading(true, skipped ? "Recording skip..." : "Submitting answer...");
      const res = await apiFetch(`/sessions/${state.sessionId}/interview/answer`, {
        method: "POST",
        body: JSON.stringify({
          question_id: state.currentQuestionId,
          answer_text: answerText,
          skipped,
        }),
      });

      appendMessage("candidate", skipped ? "[Skipped by candidate]" : answerText);
      $("answerInput").value = "";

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
        if (state.mode === "video") {
          speakText(res.next_question.question);
        }
      }
    } catch (err) {
      showAlert(err.message);
    } finally {
      setLoading(false);
    }
  }

  $("answerForm").addEventListener("submit", (e) => {
    e.preventDefault();
    sendAnswer(false);
  });

  $("skipQuestionBtn").addEventListener("click", () => sendAnswer(true));

  $("endInterviewBtn").addEventListener("click", async () => {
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
      box.className = "subcard";
      const scoreText = d.not_enough_evidence || d.score === null ? "Not enough evidence" : `${d.score} / 100`;
      box.innerHTML = `
        <h4>${d.dimension} (${d.weight}%)</h4>
        <p><strong>${scoreText}</strong></p>
        <p class="small-text muted"></p>
      `;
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
      item.className = "subcard";
      item.innerHTML = `
        <h4>${qf.question_id.toUpperCase()} — ${qf.skipped ? "Skipped/Unanswered" : `${qf.score} / ${qf.max_score}`}</h4>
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
    try {
      await apiFetch(`/sessions/${state.sessionId}`, { method: "DELETE" });
    } catch {
      // Ignore if already deleted
    }
    clearSessionStorage();
    location.reload();
  });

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
          appendMessage(m.speaker, m.message_text);
          if (m.speaker === "interviewer") lastQId = m.question_id;
        });
        state.mode = session.mode || "text";
        state.currentQuestionId = lastQId;
        state.questionNumber = (session.current_question_index || 0) + 1;
        state.totalQuestions = session.total_questions || 8;
        updateInterviewHeader();
        if (state.mode === "video") {
          $("videoStatusText").textContent = "Local Video & Voice Mode active.";
          if (navigator.mediaDevices && navigator.mediaDevices.getUserMedia) {
            navigator.mediaDevices
              .getUserMedia({ audio: true, video: true })
              .then((stream) => {
                state.localStream = stream;
                const localVideo = $("localVideo");
                localVideo.srcObject = stream;
                localVideo.classList.remove("hidden");
              })
              .catch(() => { });
          }
        }
        goToStep(5);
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

  restoreSession();
})();
