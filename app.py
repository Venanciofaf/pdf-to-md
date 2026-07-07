from __future__ import annotations
 
import io
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path
 
from flask import Flask, jsonify, render_template, request, send_file
from werkzeug.datastructures import FileStorage
from werkzeug.utils import secure_filename
 
 
APP_ROOT = Path(__file__).resolve().parent
MAX_UPLOAD_MB = 500
 
app = Flask(__name__, template_folder="templates", static_folder="static")
app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_MB * 1024 * 1024
 
 
@dataclass(frozen=True)
class ConvertOptions:
    image_mode: str
    ocr_mode: str
    ocr_language: str
    dpi: int
    table_strategy: str
    page_separators: bool
 
 
def load_converter():
    try:
        try:
            import pymupdf.layout  # noqa: F401
        except Exception:
            pass
        import pymupdf4llm
    except ImportError as exc:
        raise RuntimeError(
            "Dependencia ausente. Rode: python -m pip install -r tools\\pdf_md_app\\requirements.txt"
        ) from exc
    return pymupdf4llm
 
 
def parse_options() -> ConvertOptions:
    image_mode = request.form.get("image_mode", "none")
    if image_mode not in {"none", "files", "embed"}:
        image_mode = "none"
 
    ocr_mode = request.form.get("ocr_mode", "auto")
    if ocr_mode not in {"auto", "force", "off"}:
        ocr_mode = "auto"
 
    table_strategy = request.form.get("table_strategy", "lines_strict")
    if table_strategy not in {"lines", "lines_strict", "text"}:
        table_strategy = "lines_strict"
 
    try:
        dpi = int(request.form.get("dpi", "200"))
    except ValueError:
        dpi = 200
    dpi = max(72, min(dpi, 400))
 
    ocr_language = request.form.get("ocr_language", "por+eng").strip() or "por+eng"
 
    return ConvertOptions(
        image_mode=image_mode,
        ocr_mode=ocr_mode,
        ocr_language=ocr_language,
        dpi=dpi,
        table_strategy=table_strategy,
        page_separators=request.form.get("page_separators") == "on",
    )
 
 
def unique_filename(raw_name: str, seen: set[str]) -> str:
    safe_name = secure_filename(raw_name) or "document.pdf"
    path = Path(safe_name)
    if path.suffix.lower() != ".pdf":
        safe_name = f"{path.stem}.pdf"
        path = Path(safe_name)
 
    candidate = safe_name
    counter = 2
    while candidate.lower() in seen:
        candidate = f"{path.stem}-{counter}{path.suffix}"
        counter += 1
    seen.add(candidate.lower())
    return candidate
 
 
def valid_pdf(file: FileStorage) -> bool:
    return bool(file.filename) and Path(file.filename).suffix.lower() == ".pdf"
 
 
def normalize_markdown_image_paths(
    markdown: str, image_abs_dir: Path, image_rel_dir: Path
) -> str:
    rel = image_rel_dir.as_posix()
    variants = {
        image_abs_dir.as_posix(),
        str(image_abs_dir),
        str(image_abs_dir).replace("\\", "/"),
    }
    for variant in variants:
        markdown = markdown.replace(variant, rel)
    return markdown
 
 
def convert_pdf(
    pymupdf4llm,
    pdf_path: Path,
    output_dir: Path,
    options: ConvertOptions,
) -> Path:
    write_images = options.image_mode == "files"
    embed_images = options.image_mode == "embed"
 
    image_rel_dir = Path("_attachments") / "pdf_to_md" / pdf_path.stem
    image_abs_dir = output_dir / image_rel_dir
    if write_images:
        image_abs_dir.mkdir(parents=True, exist_ok=True)
 
    markdown = pymupdf4llm.to_markdown(
        str(pdf_path),
        write_images=write_images,
        embed_images=embed_images,
        image_path=image_abs_dir.as_posix() if write_images else "",
        image_format="png",
        dpi=options.dpi,
        use_ocr=options.ocr_mode != "off",
        force_ocr=options.ocr_mode == "force",
        ocr_language=options.ocr_language,
        page_separators=options.page_separators,
        table_strategy=options.table_strategy,
        show_progress=False,
    )
 
    if write_images:
        markdown = normalize_markdown_image_paths(markdown, image_abs_dir, image_rel_dir)
 
    md_path = output_dir / f"{pdf_path.stem}.md"
    md_path.write_text(markdown, encoding="utf-8", newline="\n")
    return md_path
 
 
def zip_output(output_dir: Path) -> io.BytesIO:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(output_dir.rglob("*")):
            if path.is_file():
                archive.write(path, path.relative_to(output_dir).as_posix())
    buffer.seek(0)
    return buffer
 
 
@app.get("/")
def index():
    return render_template("index.html", max_upload_mb=MAX_UPLOAD_MB)
 
 
@app.post("/convert")
def convert():
    files = [file for file in request.files.getlist("pdfs") if file.filename]
    pdf_files = [file for file in files if valid_pdf(file)]
    if not pdf_files:
        return jsonify(error="Envie pelo menos um PDF valido."), 400
 
    try:
        pymupdf4llm = load_converter()
    except RuntimeError as exc:
        return jsonify(error=str(exc)), 500
 
    options = parse_options()
 
    with tempfile.TemporaryDirectory(prefix="pdf-md-") as temp_name:
        temp_dir = Path(temp_name)
        upload_dir = temp_dir / "uploads"
        output_dir = temp_dir / "converted"
        upload_dir.mkdir()
        output_dir.mkdir()
 
        seen: set[str] = set()
        converted = 0
        errors: list[str] = []
 
        for file in pdf_files:
            filename = unique_filename(file.filename, seen)
            pdf_path = upload_dir / filename
            file.save(pdf_path)
 
            try:
                convert_pdf(pymupdf4llm, pdf_path, output_dir, options)
                converted += 1
            except Exception as exc:
                errors.append(f"- {filename}: {exc}")
 
        if errors:
            error_text = "# Erros de conversao\n\n" + "\n".join(errors) + "\n"
            (output_dir / "_erros_de_conversao.md").write_text(
                error_text, encoding="utf-8", newline="\n"
            )
 
        if converted == 0:
            details = "\n".join(errors) if errors else "Nenhum arquivo convertido."
            return jsonify(error=details), 500
 
        archive = zip_output(output_dir)
 
    return send_file(
        archive,
        mimetype="application/zip",
        as_attachment=True,
        download_name="pdfs_convertidos_md.zip",
    )
 
 
if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5057, debug=False)