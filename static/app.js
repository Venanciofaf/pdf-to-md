const form = document.querySelector("#convert-form");
const input = document.querySelector("#pdfs");
const dropzone = document.querySelector("#dropzone");
const fileList = document.querySelector("#file-list");
const button = document.querySelector("#convert-button");
const statusText = document.querySelector("#status");

function formatSize(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  const kb = bytes / 1024;
  if (kb < 1024) return `${kb.toFixed(1)} KB`;
  return `${(kb / 1024).toFixed(1)} MB`;
}

function setStatus(message, kind = "") {
  statusText.textContent = message;
  statusText.className = `status ${kind}`.trim();
}

function renderFiles() {
  fileList.innerHTML = "";
  const files = Array.from(input.files || []);
  if (!files.length) return;

  for (const file of files) {
    const row = document.createElement("div");
    row.className = "file-row";

    const name = document.createElement("span");
    name.className = "file-name";
    name.textContent = file.name;

    const size = document.createElement("span");
    size.className = "file-size";
    size.textContent = formatSize(file.size);

    row.append(name, size);
    fileList.append(row);
  }
}

function setDroppedFiles(files) {
  const pdfs = Array.from(files).filter((file) => file.name.toLowerCase().endsWith(".pdf"));
  const transfer = new DataTransfer();
  for (const file of pdfs) transfer.items.add(file);
  input.files = transfer.files;
  renderFiles();
}

function getDownloadName(response) {
  const header = response.headers.get("Content-Disposition") || "";
  const match = header.match(/filename="?([^"]+)"?/i);
  return match ? match[1] : "pdfs_convertidos_md.zip";
}

input.addEventListener("change", renderFiles);

dropzone.addEventListener("dragover", (event) => {
  event.preventDefault();
  dropzone.classList.add("is-over");
});

dropzone.addEventListener("dragleave", () => {
  dropzone.classList.remove("is-over");
});

dropzone.addEventListener("drop", (event) => {
  event.preventDefault();
  dropzone.classList.remove("is-over");
  setDroppedFiles(event.dataTransfer.files);
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();

  if (!input.files.length) {
    setStatus("Selecione pelo menos um PDF.", "error");
    return;
  }

  button.disabled = true;
  setStatus("Convertendo...");

  try {
    const response = await fetch("/convert", {
      method: "POST",
      body: new FormData(form),
    });

    if (!response.ok) {
      let message = "Nao foi possivel converter.";
      const contentType = response.headers.get("Content-Type") || "";
      if (contentType.includes("application/json")) {
        const payload = await response.json();
        message = payload.error || message;
      }
      throw new Error(message);
    }

    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = getDownloadName(response);
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
    setStatus("Download pronto.", "success");
  } catch (error) {
    setStatus(error.message, "error");
  } finally {
    button.disabled = false;
  }
});
