const form = document.querySelector("#upload-form");
const input = document.querySelector("#image");
const fileName = document.querySelector("#file-name");
const submit = document.querySelector("#submit");
const statusPanel = document.querySelector("#status");
const statusTitle = document.querySelector("#status-title");
const statusDetail = document.querySelector("#status-detail");
const statusLink = document.querySelector("#status-link");
const results = document.querySelector("#results");
const original = document.querySelector("#original");
const thumbnail = document.querySelector("#thumbnail");

const jobLabels = {
  queued: ["Queued", "Waiting for the worker to pick up your job."],
  processing: ["Processing", "The worker is resizing your image."],
  completed: ["Completed", "Your thumbnail is ready."],
  failed: ["Failed", "The thumbnail could not be created."],
};

input.addEventListener("change", () => {
  fileName.textContent = input.files[0]?.name || "Choose an image";
});

function showStatus(state, title, detail) {
  statusPanel.dataset.state = state;
  if (statusTitle.textContent !== title) {
    statusTitle.textContent = title;
  }
  if (statusDetail.textContent !== detail) {
    statusDetail.textContent = detail;
  }
}

function renderJob(job) {
  const [title, detail] = jobLabels[job.status];
  showStatus(job.status, title, job.error || detail);
  statusLink.href = job.status_url;
  statusLink.hidden = false;

  if (job.status === "completed") {
    original.src = job.original_url;
    thumbnail.src = job.thumbnail_url;
    results.hidden = false;
  }
}

async function pollJob(url) {
  try {
    const response = await fetch(url, { cache: "no-store" });
    if (!response.ok) {
      throw new Error("Status could not be retrieved.");
    }
    const job = await response.json();
    renderJob(job);
    if (job.status === "completed" || job.status === "failed") {
      submit.disabled = false;
      return;
    }
    window.setTimeout(() => pollJob(url), 700);
  } catch {
    showStatus("idle", "Status temporarily unavailable", "Trying again in a moment.");
    window.setTimeout(() => pollJob(url), 2000);
  }
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  submit.disabled = true;
  results.hidden = true;
  statusLink.hidden = true;
  showStatus("processing", "Uploading", "Saving your photo.");

  try {
    const response = await fetch(form.action, { method: "POST", body: new FormData(form) });
    const job = await response.json().catch(() => ({}));
    if (!response.ok) {
      if (job.status_url) {
        renderJob(job);
      } else {
        showStatus("failed", "Upload failed", job.error || "Refresh the page and try again.");
      }
      submit.disabled = false;
      return;
    }
    renderJob(job);
    pollJob(job.status_url);
  } catch {
    showStatus("failed", "Upload failed", "Could not reach the server. Try again.");
    submit.disabled = false;
  }
});
