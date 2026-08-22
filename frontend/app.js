/**
 * Coaching Mini App Frontend Client
 * Seamless Telegram WebApp Integration + Single Device Session Management
 */

const tg = window.Telegram?.WebApp;
if (tg) {
  tg.ready();
  tg.expand();
}

const state = {
  initData: tg?.initData || localStorage.getItem("dev_init_data") || "dev_user:{\"id\":999999999,\"first_name\":\"Demo User\",\"username\":\"demo\"}",
  role: null,
  name: "",
  telegram_id: null,
  sessionToken: localStorage.getItem("coaching_session_token") || null,
  currentBatchId: null,
  adminCoachings: [],
};

// API Helper
async function apiCall(endpoint, method = "GET", body = null) {
  const headers = { "Content-Type": "application/json" };
  const options = { method, headers };

  if (body) {
    options.body = JSON.stringify(body);
  }

  try {
    const res = await fetch(endpoint, options);
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.detail || data.message || "An error occurred");
    }
    return data;
  } catch (err) {
    showToast(err.message, true);
    throw err;
  }
}

// ---------------------------------------------------------------- Initialization
async function initApp() {
  showView("loadingScreen");
  hideElement("welcomeBanner");

  try {
    const authData = await apiCall("/auth/whoami", "POST", { init_data: state.initData });
    state.role = authData.role;
    state.name = authData.name;
    state.telegram_id = authData.telegram_id;

    if (authData.session_token) {
      state.sessionToken = authData.session_token;
      localStorage.setItem("coaching_session_token", authData.session_token);
    }

    // Update Header
    document.getElementById("headerName").textContent = state.name;
    const roleBadge = document.getElementById("headerRole");

    if (state.role === "owner") {
      roleBadge.textContent = "👑 Owner";
      showWelcome(authData.welcome);
      showView("ownerPortal");
      loadOwnerDashboard();
    } else if (state.role === "admin") {
      roleBadge.textContent = "👨‍🏫 Admin";
      showWelcome(authData.welcome);
      showView("adminPortal");
      loadAdminDashboard();
    } else if (state.role === "student") {
      roleBadge.textContent = "🎓 Student";
      showElement("logoutBtn");
      showWelcome(authData.welcome);
      showView("studentPortal");
      loadStudentPortal();
    } else {
      roleBadge.textContent = "👋 Unregistered";
      showView("claimScreen");
    }
  } catch (err) {
    console.error("Auth error:", err);
    document.getElementById("headerName").textContent = "Coaching App";
    document.getElementById("headerRole").textContent = "👋 Guest";
    showView("claimScreen");
  }
}

function showWelcome(text) {
  if (text) {
    const banner = document.getElementById("welcomeBanner");
    document.getElementById("welcomeText").textContent = text;
    banner.classList.remove("hidden");
  }
}

// ---------------------------------------------------------------- Authentication / Claim
async function claimAsOwner() {
  const btn = document.getElementById("claimSubmitBtn");
  if (btn) {
    btn.disabled = true;
    btn.textContent = "Unlocking Master Access...";
  }
  try {
    const res = await apiCall("/admin/claim", "POST", {
      init_data: state.initData,
      username: "owner",
    });
    showToast(res.message || "👑 Master Owner Access Unlocked!");
    setTimeout(() => {
      initApp();
    }, 600);
  } catch (err) {
    showToast(err.message || "Error claiming owner", true);
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.textContent = "🚀 Login / Activate";
    }
  }
}

async function handleClaimOrLogin(e) {
  e.preventDefault();
  const username = document.getElementById("claimUsername").value.trim();
  if (!username) return;

  const btn = document.getElementById("claimSubmitBtn");
  btn.disabled = true;
  btn.textContent = "Verifying...";

  try {
    // 1. Try as Admin/Owner claim first if entered admin/owner keywords
    if (["owner", "admin", "master", "root"].includes(username.toLowerCase())) {
      const adminRes = await apiCall("/admin/claim", "POST", {
        init_data: state.initData,
        username: username,
      });
      showToast(adminRes.message);
      initApp();
      return;
    }

    // 2. Try as student
    try {
      const studentRes = await apiCall("/student/login", "POST", {
        init_data: state.initData,
        username: username,
      });

      state.sessionToken = studentRes.session_token;
      localStorage.setItem("coaching_session_token", studentRes.session_token);
      showToast("Login Successful!");
      initApp();
      return;
    } catch (sErr) {
      // If student not found, try as Admin claim
      const adminRes = await apiCall("/admin/claim", "POST", {
        init_data: state.initData,
        username: username,
      });
      showToast(adminRes.message);
      initApp();
      return;
    }
  } catch (err) {
    // Error handled by apiCall toast
  } finally {
    btn.disabled = false;
    btn.textContent = "🚀 Login / Activate";
  }
}

async function handleLogout() {

  if (state.sessionToken) {
    await apiCall("/student/logout", "POST", { session_token: state.sessionToken });
    localStorage.removeItem("coaching_session_token");
    state.sessionToken = null;
  }
  hideElement("logoutBtn");
  initApp();
}

// ---------------------------------------------------------------- Student Portal
async function loadStudentPortal() {
  if (!state.sessionToken) {
    showView("claimScreen");
    return;
  }

  const container = document.getElementById("studentCoachingsContainer");
  container.innerHTML = `<div class="loader-container"><div class="spinner"></div></div>`;
  showStudentBatches();

  try {
    const coachings = await apiCall(`/student/coachings?session_token=${state.sessionToken}`);
    if (!coachings || coachings.length === 0) {
      container.innerHTML = `
        <div class="card auth-card">
          <h3>Koi Batch Assigned Nahi Hai 🔒</h3>
          <p class="subtitle">Aapke coaching admin se contact karein aur apna batch unlock karwayein.</p>
        </div>
      `;
      return;
    }

    let html = "";
    coachings.forEach(c => {
      c.batches.forEach(b => {
        const statusBadge = b.unlocked
          ? `<span class="badge badge-unlocked">🟢 Unlocked</span>`
          : `<span class="badge badge-locked">🔒 Locked</span>`;

        html += `
          <div class="batch-card" onclick="${b.unlocked ? `openStudentBatch('${b.id}', '${escapeHtml(b.name)}')` : `showToast('Ye batch locked hai. Admin se unlock karwayein.', true)`}">
            <div class="batch-header">
              <div>
                <div class="batch-title">${escapeHtml(b.name)}</div>
                <div class="coaching-tag">${escapeHtml(c.name)}</div>
              </div>
              ${statusBadge}
            </div>
            <div class="batch-badges">
              <span class="badge badge-count">📚 ${b.content_count || 0} Lectures/Notes</span>
            </div>
          </div>
        `;
      });
    });

    container.innerHTML = html;
  } catch (err) {
    container.innerHTML = `<div class="card"><p>Failed to load batches.</p></div>`;
  }
}

async function openStudentBatch(batchId, batchName) {
  state.currentBatchId = batchId;
  document.getElementById("currentBatchTitle").textContent = batchName;
  hideElement("studentCoachingsContainer");
  showElement("batchContentView");

  const list = document.getElementById("contentList");
  list.innerHTML = `<div class="loader-container"><div class="spinner"></div></div>`;

  try {
    const items = await apiCall(`/student/batches/${batchId}/content?session_token=${state.sessionToken}`);
    if (!items || items.length === 0) {
      list.innerHTML = `<div class="card auth-card"><p>Is batch me abhi koi lecture upload nahi hua hai.</p></div>`;
      return;
    }

    let html = "";
    items.forEach(item => {
      const isVideo = item.kind === "video";
      const icon = isVideo ? "▶️" : "📄";
      const durText = item.duration_seconds ? formatDuration(item.duration_seconds) : "";
      const sizeText = item.file_size ? formatFileSize(item.file_size) : "";

      html += `
        <div class="content-item-card">
          <div class="item-left">
            <div class="item-icon">${icon}</div>
            <div class="item-info">
              <h4>${escapeHtml(item.title)}</h4>
              <div class="item-meta">
                ${durText ? `<span>⏱️ ${durText}</span>` : ""}
                ${sizeText ? `<span>📦 ${sizeText}</span>` : ""}
              </div>
            </div>
          </div>
          <button class="btn btn-sm btn-primary" onclick="openMediaContent('${item.id}', '${item.kind}', '${escapeHtml(item.title)}')">
            ${isVideo ? "Watch" : "Open"}
          </button>
        </div>
      `;
    });

    list.innerHTML = html;
  } catch (err) {
    list.innerHTML = `<p>Error loading contents.</p>`;
  }
}

function showStudentBatches() {
  showElement("studentCoachingsContainer");
  hideElement("batchContentView");
}

function openMediaContent(contentId, kind, title) {
  const streamUrl = `/stream/${contentId}?session_token=${encodeURIComponent(state.sessionToken)}`;

  if (kind === "video") {
    const videoModal = document.getElementById("videoPlayerModal");
    const video = document.getElementById("mainVideoPlayer");
    document.getElementById("videoPlayerTitle").textContent = title;
    video.src = streamUrl;
    videoModal.classList.remove("hidden");
    video.play().catch(e => console.log("Auto-play prevented:", e));
  } else {
    const pdfModal = document.getElementById("pdfViewerModal");
    const iframe = document.getElementById("pdfIframe");
    document.getElementById("pdfViewerTitle").textContent = title;
    iframe.src = streamUrl;
    pdfModal.classList.remove("hidden");
  }
}

function closeVideoPlayer() {
  const video = document.getElementById("mainVideoPlayer");
  video.pause();
  video.src = "";
  document.getElementById("videoPlayerModal").classList.add("hidden");
}

function closePdfViewer() {
  document.getElementById("pdfIframe").src = "";
  document.getElementById("pdfViewerModal").classList.add("hidden");
}

function setVideoSpeed(speed) {
  const video = document.getElementById("mainVideoPlayer");
  video.playbackRate = speed;
  document.querySelectorAll(".speed-btn").forEach(btn => {
    btn.classList.toggle("active", parseFloat(btn.textContent) === speed);
  });
}

// ---------------------------------------------------------------- Admin Portal
function switchAdminTab(tab) {
  document.querySelectorAll(".tab-btn").forEach(b => b.classList.remove("active"));
  document.querySelectorAll(".tab-content").forEach(c => c.classList.add("hidden"));

  if (tab === "batches") {
    document.querySelector("button[onclick=\"switchAdminTab('batches')\"]").classList.add("active");
    document.getElementById("adminTabBatches").classList.remove("hidden");
    loadAdminBatches();
  } else if (tab === "students") {
    document.querySelector("button[onclick=\"switchAdminTab('students')\"]").classList.add("active");
    document.getElementById("adminTabStudents").classList.remove("hidden");
    loadAdminStudents();
  } else if (tab === "create") {
    document.querySelector("button[onclick=\"switchAdminTab('create')\"]").classList.add("active");
    document.getElementById("adminTabCreate").classList.remove("hidden");
    populateAdminFormDropdowns();
  }
}

async function loadAdminDashboard() {
  await loadAdminCoachings();
  switchAdminTab("batches");
}

async function loadAdminCoachings() {
  state.adminCoachings = await apiCall(`/admin/coachings?init_data=${encodeURIComponent(state.initData)}`);
}

async function loadAdminBatches() {
  const list = document.getElementById("adminBatchesList");
  list.innerHTML = `<div class="loader-container"><div class="spinner"></div></div>`;
  closeAdminBatchView();

  try {
    await loadAdminCoachings();
    if (state.adminCoachings.length === 0) {
      list.innerHTML = `
        <div class="card auth-card">
          <h4>Pehle Coaching Banayein 🏢</h4>
          <p class="subtitle">Batches add karne se pehle apni coaching create karein.</p>
          <button class="btn btn-primary" onclick="switchAdminTab('create')">+ Create Coaching</button>
        </div>
      `;
      return;
    }

    let allBatchesHtml = "";
    for (const c of state.adminCoachings) {
      const batches = await apiCall(`/admin/coachings/${c.id}/batches?init_data=${encodeURIComponent(state.initData)}`);
      batches.forEach(b => {
        allBatchesHtml += `
          <div class="batch-card" onclick="openAdminBatchView('${b.id}', '${escapeHtml(b.name)}')">
            <div class="batch-header">
              <div>
                <div class="batch-title">${escapeHtml(b.name)}</div>
                <div class="coaching-tag">${escapeHtml(c.name)} • Channel: ${escapeHtml(b.channel_ref)}</div>
              </div>
              <div style="display:flex; gap:6px;">
                <button class="btn btn-secondary btn-sm" onclick="event.stopPropagation(); diagnoseBatch('${b.id}')" title="Check Sync Status">🔍 Check</button>
                <button class="btn btn-secondary btn-sm" onclick="event.stopPropagation(); resyncAdminBatch('${b.id}')" title="Re-sync Channel">🔄 Sync</button>
                <button class="btn btn-danger btn-sm" onclick="event.stopPropagation(); deleteAdminBatch('${b.id}')">🗑️</button>
              </div>
            </div>
            <div class="batch-badges">
              <span class="badge badge-count">🎬 ${b.content_count || 0} Contents</span>
              <span class="badge badge-count">👥 ${b.students_count || 0} Students</span>
              <span class="badge ${b.backfilled ? 'badge-unlocked' : 'badge-count'}">${b.backfilled ? '✅ Synced' : '⏳ Syncing...'}</span>
            </div>
          </div>
        `;
      });
    }

    list.innerHTML = allBatchesHtml || `<div class="card"><p>Koi batch nahi mila. Naya batch banayein.</p></div>`;
  } catch (err) {
    list.innerHTML = `<p>Error loading batches.</p>`;
  }
}

async function diagnoseBatch(batchId) {
  showToast("Testing Telegram connection & Channel access...", false);
  try {
    const d = await apiCall(`/admin/batches/${batchId}/diagnose?init_data=${encodeURIComponent(state.initData)}`);
    let msg = `📊 Sync Diagnostics for "${d.batch_name}":\n\n`;
    if (d.telethon_authorized && d.telethon_user) {
      msg += `✅ Bot User: ${d.telethon_user.name} (@${d.telethon_user.username || 'No username'})\n`;
    } else {
      msg += `❌ Bot Status: Not Authorized / Invalid Session\n`;
    }

    if (d.channel_resolved) {
      msg += `✅ Channel Found: "${d.channel_title}"\n`;
      msg += `📹 Videos/PDFs in Channel: ${d.media_found} (out of last ${d.total_seen} messages)\n`;
      msg += `💾 Database Content Count: ${d.content_count}\n`;
    } else {
      msg += `❌ Channel Status: Could not access channel\n`;
    }

    if (d.error) {
      msg += `\n⚠️ Error Details: ${d.error}\n`;
    }

    alert(msg);
  } catch (err) {
    alert("Diagnostic error: " + err.message);
  }
}


async function resyncAdminBatch(batchId) {
  try {
    const res = await apiCall(`/admin/batches/${batchId}/resync`, "POST", { init_data: state.initData });
    showToast(res.message || "Sync started in background!");
    setTimeout(() => {
      loadAdminBatches();
    }, 3000);
  } catch (err) {
    showToast(err.message || "Sync failed", true);
  }
}


async function openAdminBatchView(batchId, batchName) {
  document.getElementById("adminCurrentBatchName").textContent = batchName;
  hideElement("adminBatchesList");
  showElement("adminBatchItemsView");

  const list = document.getElementById("adminContentItemsList");
  list.innerHTML = `<div class="loader-container"><div class="spinner"></div></div>`;

  try {
    const items = await apiCall(`/admin/batches/${batchId}/content?init_data=${encodeURIComponent(state.initData)}`);
    if (items.length === 0) {
      list.innerHTML = `<div class="card"><p>Channel me koi lecture nahi mila ya sync chalu hai.</p></div>`;
      return;
    }

    let html = "";
    items.forEach(i => {
      html += `
        <div class="content-item-card">
          <div class="item-left">
            <div class="item-icon">${i.kind === 'video' ? '▶️' : '📄'}</div>
            <div class="item-info">
              <h4>${escapeHtml(i.title)}</h4>
              <div class="item-meta">
                <span>${i.duration_seconds ? formatDuration(i.duration_seconds) : ''}</span>
                <span>${i.file_size ? formatFileSize(i.file_size) : ''}</span>
              </div>
            </div>
          </div>
          <button class="btn btn-danger btn-sm" onclick="deleteAdminContent('${i.id}', '${batchId}', '${escapeHtml(batchName)}')">Delete</button>
        </div>
      `;
    });
    list.innerHTML = html;
  } catch (err) {
    list.innerHTML = `<p>Error loading contents.</p>`;
  }
}

function closeAdminBatchView() {
  showElement("adminBatchesList");
  hideElement("adminBatchItemsView");
}

async function deleteAdminBatch(batchId) {
  if (!confirm("Kya aap is batch ko delete karna chahte hain?")) return;
  await apiCall(`/admin/batches/${batchId}`, "DELETE", { init_data: state.initData });
  showToast("Batch delete ho gaya");
  loadAdminBatches();
}

async function deleteAdminContent(contentId, batchId, batchName) {
  if (!confirm("Delete this content item?")) return;
  await apiCall(`/admin/content/${contentId}`, "DELETE", { init_data: state.initData });
  showToast("Content item deleted");
  openAdminBatchView(batchId, batchName);
}

async function loadAdminStudents() {
  const container = document.getElementById("adminStudentsList");
  container.innerHTML = `<div class="loader-container"><div class="spinner"></div></div>`;

  try {
    const students = await apiCall(`/admin/students?init_data=${encodeURIComponent(state.initData)}`);
    if (students.length === 0) {
      container.innerHTML = `<div class="card"><p>Abhi koi student register nahi hai.</p></div>`;
      return;
    }

    let html = `
      <table>
        <thead>
          <tr>
            <th>Name</th>
            <th>Username</th>
            <th>Status</th>
            <th>Batches</th>
            <th>Actions</th>
          </tr>
        </thead>
        <tbody>
    `;

    students.forEach(s => {
      const batchNames = s.batches.map(b => b.name).join(", ") || "None";
      const statusText = s.claimed ? (s.is_active ? "🟢 Active" : "🟡 Claimed") : "⚪ Unclaimed";

      html += `
        <tr>
          <td><b>${escapeHtml(s.name)}</b></td>
          <td><code>${escapeHtml(s.username)}</code></td>
          <td>${statusText}</td>
          <td>${escapeHtml(batchNames)}</td>
          <td>
            <button class="btn btn-secondary btn-sm" onclick="resetStudentSession('${s.id}')" title="Unlock Device">🔄 Reset</button>
            <button class="btn btn-danger btn-sm" onclick="deleteStudent('${s.id}')">🗑️</button>
          </td>
        </tr>
      `;
    });

    html += `</tbody></table>`;
    container.innerHTML = html;
  } catch (err) {
    container.innerHTML = `<p>Error loading students.</p>`;
  }
}

async function resetStudentSession(studentId) {
  const res = await apiCall(`/admin/students/${studentId}/reset-session`, "POST", { init_data: state.initData });
  showToast(res.message);
  loadAdminStudents();
}

async function deleteStudent(studentId) {
  if (!confirm("Student ko delete karein?")) return;
  await apiCall(`/admin/students/${studentId}`, "DELETE", { init_data: state.initData });
  showToast("Student deleted");
  loadAdminStudents();
}

async function populateAdminFormDropdowns() {
  await loadAdminCoachings();
  const coachingSelects = [
    document.getElementById("batchCoachingSelect"),
    document.getElementById("studentCoachingSelect"),
  ];

  coachingSelects.forEach(select => {
    if (!select) return;
    select.innerHTML = state.adminCoachings.map(c => `<option value="${c.id}">${escapeHtml(c.name)}</option>`).join("");
  });

  if (state.adminCoachings.length > 0) {
    loadBatchesForStudentForm(state.adminCoachings[0].id);
  }
}

async function loadBatchesForStudentForm(coachingId) {
  const container = document.getElementById("studentBatchCheckboxes");
  container.innerHTML = "Loading batches...";

  const batches = await apiCall(`/admin/coachings/${coachingId}/batches?init_data=${encodeURIComponent(state.initData)}`);
  if (batches.length === 0) {
    container.innerHTML = "Is coaching me koi batch nahi hai. Pehle batch banayein.";
    return;
  }

  container.innerHTML = batches.map(b => `
    <label class="checkbox-item">
      <input type="checkbox" name="studentBatches" value="${b.id}" checked>
      <span>${escapeHtml(b.name)}</span>
    </label>
  `).join("");
}

async function handleCreateCoaching(e) {
  e.preventDefault();
  const name = document.getElementById("newCoachingName").value.trim();
  const category = document.getElementById("newCoachingCategory").value.trim();

  await apiCall("/admin/coachings", "POST", {
    init_data: state.initData,
    name,
    category,
  });

  showToast("Coaching Successfully Created!");
  document.getElementById("newCoachingName").value = "";
  document.getElementById("newCoachingCategory").value = "";
  populateAdminFormDropdowns();
  switchAdminTab("batches");
}

async function handleCreateBatch(e) {
  e.preventDefault();
  const coaching_id = document.getElementById("batchCoachingSelect").value;
  const name = document.getElementById("newBatchName").value.trim();
  const channel_ref = document.getElementById("newBatchChannel").value.trim();

  const res = await apiCall("/admin/batches", "POST", {
    init_data: state.initData,
    coaching_id,
    name,
    channel_ref,
  });

  showToast(res.message);
  document.getElementById("newBatchName").value = "";
  document.getElementById("newBatchChannel").value = "";
  switchAdminTab("batches");
}

async function handleRegisterStudent(e) {
  e.preventDefault();
  const name = document.getElementById("newStudentName").value.trim();
  const username = document.getElementById("newStudentUsername").value.trim();
  const coaching_id = document.getElementById("studentCoachingSelect").value;

  const checkedBoxes = document.querySelectorAll("input[name='studentBatches']:checked");
  const batch_ids = Array.from(checkedBoxes).map(cb => cb.value);

  if (batch_ids.length === 0) {
    showToast("Kam se kam 1 batch select karein!", true);
    return;
  }

  const res = await apiCall("/students/register", "POST", {
    init_data: state.initData,
    name,
    username,
    coaching_id,
    batch_ids,
  });

  showToast(res.message);
  document.getElementById("newStudentName").value = "";
  document.getElementById("newStudentUsername").value = "";
  switchAdminTab("students");
}

// ---------------------------------------------------------------- Owner Portal
async function loadOwnerDashboard() {
  try {
    const stats = await apiCall(`/owner/stats?init_data=${encodeURIComponent(state.initData)}`);
    document.getElementById("statAdmins").textContent = stats.total_admins;
    document.getElementById("statCoachings").textContent = stats.total_coachings;
    document.getElementById("statBatches").textContent = stats.total_batches;
    document.getElementById("statContent").textContent = stats.total_content_items;
    document.getElementById("statStudents").textContent = stats.total_students;
    document.getElementById("statActiveSessions").textContent = stats.active_sessions;

    const admins = await apiCall(`/owner/admins?init_data=${encodeURIComponent(state.initData)}`);
    const list = document.getElementById("ownerAdminsList");

    if (admins.length === 0) {
      list.innerHTML = `<p>Koi admin nahi banaya gaya hai.</p>`;
      return;
    }

    let html = `
      <table>
        <thead>
          <tr>
            <th>Name</th>
            <th>Username</th>
            <th>Status</th>
            <th>Coachings</th>
            <th>Students</th>
            <th>Action</th>
          </tr>
        </thead>
        <tbody>
    `;

    admins.forEach(a => {
      html += `
        <tr>
          <td><b>${escapeHtml(a.name)}</b></td>
          <td><code>${escapeHtml(a.username)}</code></td>
          <td>${a.is_claimed ? '🟢 Claimed' : '⚪ Unclaimed'}</td>
          <td>${a.coachings_count}</td>
          <td>${a.students_count}</td>
          <td>
            <button class="btn btn-danger btn-sm" onclick="ownerDeleteAdmin('${a.id}')">Delete</button>
          </td>
        </tr>
      `;
    });

    html += `</tbody></table>`;
    list.innerHTML = html;
  } catch (err) {
    console.error("Owner load error:", err);
  }
}

async function handleOwnerCreateAdmin(e) {
  e.preventDefault();
  const name = document.getElementById("ownerAdminName").value.trim();
  const username = document.getElementById("ownerAdminUsername").value.trim();

  const res = await apiCall("/owner/admins", "POST", {
    init_data: state.initData,
    name,
    username,
  });

  showToast(res.message);
  document.getElementById("ownerAdminName").value = "";
  document.getElementById("ownerAdminUsername").value = "";
  loadOwnerDashboard();
}

async function ownerDeleteAdmin(adminId) {
  if (!confirm("Admin aur unka saara data delete karein?")) return;
  await apiCall(`/owner/admins/${adminId}`, "DELETE", { init_data: state.initData });
  showToast("Admin deleted");
  loadOwnerDashboard();
}

// ---------------------------------------------------------------- Utilities
function showView(viewId) {
  document.querySelectorAll(".view-section").forEach(sec => sec.classList.add("hidden"));
  const target = document.getElementById(viewId);
  if (target) target.classList.remove("hidden");
}

function showElement(id) {
  document.getElementById(id)?.classList.remove("hidden");
}

function hideElement(id) {
  document.getElementById(id)?.classList.add("hidden");
}

function showToast(msg, isError = false) {
  const toast = document.getElementById("toast");
  toast.textContent = msg;
  toast.style.borderColor = isError ? "var(--danger)" : "var(--success)";
  toast.classList.remove("hidden");
  setTimeout(() => toast.classList.add("hidden"), 3500);
}

function formatDuration(sec) {
  if (!sec) return "";
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  return `${m}m ${s < 10 ? '0' : ''}${s}s`;
}

function formatFileSize(bytes) {
  if (!bytes) return "";
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + " KB";
  return (bytes / (1024 * 1024)).toFixed(1) + " MB";
}

function escapeHtml(str) {
  if (!str) return "";
  return str.replace(/[&<>"']/g, m => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#039;'
  })[m]);
}

// Start
document.addEventListener("DOMContentLoaded", initApp);
