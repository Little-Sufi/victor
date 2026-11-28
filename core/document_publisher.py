"""VICTOR Document & PDF Compilation Engine (Zero-pdflatex Dependency).

Compiles Markdown (.md), HTML (.html), and LaTeX (.tex) documents into
polished publication-grade PDFs using tiered backends:
1. TeX engine (pdflatex / xelatex / tectonic) for raw .tex when installed
2. Pandoc -> Styled HTML -> Headless Chromium (--print-to-pdf)
3. Pure-Python PySide6 QTextDocument + QPdfWriter (100% offline cross-platform fallback)

Every output is strictly verified on disk (exists + non-zero bytes) before success is reported.
"""

from __future__ import annotations

import html
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any


_DEFAULT_CSS = """
@page { size: A4; margin: 20mm 18mm; }
body {
    font-family: 'DejaVu Serif', 'Liberation Serif', Georgia, serif;
    font-size: 11pt;
    line-height: 1.65;
    color: #1a202c;
    max-width: 780px;
    margin: 0 auto;
    padding: 12px 16px;
}
h1, h2, h3 {
    font-family: 'DejaVu Sans', 'Liberation Sans', Arial, sans-serif;
    color: #0f172a;
    margin-top: 1.4em;
    margin-bottom: 0.5em;
}
h1 {
    font-size: 22pt;
    border-bottom: 2px solid #0284c7;
    padding-bottom: 6px;
}
h2 { font-size: 15pt; color: #0369a1; }
code, pre {
    font-family: 'DejaVu Sans Mono', monospace;
    background: #f1f5f9;
    padding: 2px 5px;
    border-radius: 4px;
}
blockquote {
    border-left: 4px solid #0284c7;
    margin: 1em 0;
    padding: 0.4em 1em;
    background: #f8fafc;
}
"""


def _verified_pdf(pdf_path: Path) -> bool:
    return pdf_path.is_file() and pdf_path.stat().st_size > 200


class DocumentPublisher:
    """Reliable multi-backend Markdown/LaTeX/HTML to PDF publisher."""

    @staticmethod
    def _compile_with_qt(content: str, is_html: bool, output_pdf: Path) -> dict[str, Any]:
        """Renders via PySide6 QTextDocument + QPdfWriter safely inside an isolated subprocess."""
        helper_script = (
            "import sys\n"
            "from PySide6.QtWidgets import QApplication\n"
            "from PySide6.QtGui import QTextDocument, QPdfWriter, QPageSize\n"
            "app = QApplication.instance() or QApplication(sys.argv)\n"
            "src_path, is_html_flag, out_pdf = sys.argv[1], sys.argv[2] == '1', sys.argv[3]\n"
            "text = open(src_path, 'r', encoding='utf-8', errors='replace').read()\n"
            "doc = QTextDocument()\n"
            "if is_html_flag:\n"
            "    doc.setHtml(text)\n"
            "else:\n"
            "    doc.setMarkdown(text)\n"
            "writer = QPdfWriter(out_pdf)\n"
            "writer.setPageSize(QPageSize(QPageSize.A4))\n"
            "writer.setResolution(300)\n"
            "doc.print_(writer)\n"
        )
        tmp_src = Path(tempfile.gettempdir()) / f"victor_pdf_src_{os.getpid()}.txt"
        tmp_src.write_text(content, encoding="utf-8")
        try:
            env = os.environ.copy()
            env.setdefault("QT_QPA_PLATFORM", "offscreen")
            res = subprocess.run(
                [sys.executable, "-c", helper_script, str(tmp_src), "1" if is_html else "0", str(output_pdf)],
                capture_output=True,
                text=True,
                env=env,
                timeout=30,
            )
            if res.returncode == 0 and _verified_pdf(output_pdf):
                return {"status": "success", "backend": "qt_pdfwriter"}
            return {"status": "error", "message": (res.stderr or res.stdout or "Qt PDF write failed").strip()}
        finally:
            try:
                tmp_src.unlink(missing_ok=True)
            except Exception:
                pass

    @staticmethod
    def _compile_with_pandoc_chromium(src_file: Path, output_pdf: Path, title: str = "") -> dict[str, Any]:
        pandoc = shutil.which("pandoc")
        chrome = shutil.which("chromium") or shutil.which("google-chrome") or shutil.which("chromium-browser")
        if not pandoc or not chrome:
            return {"status": "unavailable"}

        tmp_html = Path(tempfile.gettempdir()) / f"victor_doc_{os.getpid()}.html"
        tmp_css = Path(tempfile.gettempdir()) / f"victor_doc_{os.getpid()}.css"
        try:
            tmp_css.write_text(_DEFAULT_CSS, encoding="utf-8")
            cmd = [pandoc, str(src_file), "-s", "--css", str(tmp_css), "-o", str(tmp_html)]
            if title:
                cmd.extend(["--metadata", f"title={title}"])
            p_res = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
            if p_res.returncode != 0 or not tmp_html.is_file():
                return {"status": "error", "message": p_res.stderr.strip()}

            c_res = subprocess.run(
                [
                    chrome,
                    "--headless",
                    "--no-sandbox",
                    "--disable-gpu",
                    "--no-pdf-header-footer",
                    f"--print-to-pdf={str(output_pdf)}",
                    f"file://{tmp_html}",
                ],
                capture_output=True,
                text=True,
                timeout=30,
            )
            if _verified_pdf(output_pdf):
                return {"status": "success", "backend": "pandoc_chromium"}
            return {"status": "error", "message": (c_res.stderr or "Chromium headless print failed").strip()}
        except Exception as e:
            return {"status": "error", "message": str(e)}
        finally:
            for p in (tmp_html, tmp_css):
                try:
                    p.unlink(missing_ok=True)
                except Exception:
                    pass

    @staticmethod
    def _compile_with_pandoc_weasyprint(src_file: Path, output_pdf: Path, title: str = "") -> dict[str, Any]:
        pandoc = shutil.which("pandoc")
        weasy = shutil.which("weasyprint")
        if not pandoc or not weasy:
            return {"status": "unavailable"}

        tmp_html = Path(tempfile.gettempdir()) / f"victor_weasy_{os.getpid()}.html"
        tmp_css = Path(tempfile.gettempdir()) / f"victor_weasy_{os.getpid()}.css"
        try:
            tmp_css.write_text(_DEFAULT_CSS, encoding="utf-8")
            cmd = [pandoc, str(src_file), "-s", "--css", str(tmp_css), "-o", str(tmp_html)]
            if title:
                cmd.extend(["--metadata", f"title={title}"])
            p_res = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
            if p_res.returncode != 0 or not tmp_html.is_file():
                return {"status": "error", "message": p_res.stderr.strip()}

            w_res = subprocess.run([weasy, str(tmp_html), str(output_pdf)], capture_output=True, text=True, timeout=30)
            if w_res.returncode == 0 and _verified_pdf(output_pdf):
                return {"status": "success", "backend": "pandoc_weasyprint"}
            return {"status": "error", "message": (w_res.stderr or w_res.stdout or "WeasyPrint failed").strip()}
        except Exception as e:
            return {"status": "error", "message": str(e)}
        finally:
            for p in (tmp_html, tmp_css):
                try:
                    p.unlink(missing_ok=True)
                except Exception:
                    pass

    @classmethod
    def compile_to_pdf(cls, input_path: str, output_path: str = "", title: str = "") -> dict[str, Any]:
        """Compiles a Markdown, LaTeX, or HTML file into a verified PDF without requiring pdflatex."""
        src = Path(os.path.abspath(os.path.expanduser(input_path.strip())))
        if not src.is_file():
            return {"status": "error", "message": f"Source file not found: {src}"}

        out_pdf = (
            Path(os.path.abspath(os.path.expanduser(output_path.strip())))
            if output_path.strip()
            else src.with_suffix(".pdf")
        )
        out_pdf.parent.mkdir(parents=True, exist_ok=True)

        ext = src.suffix.lower()

        # 1. Native TeX engine if source is .tex and TeX compiler exists
        if ext == ".tex":
            for tex_bin in ("pdflatex", "xelatex", "lualatex", "tectonic"):
                exe = shutil.which(tex_bin)
                if exe:
                    try:
                        cmd = (
                            [exe, "-o", str(out_pdf.parent), str(src)]
                            if tex_bin == "tectonic"
                            else [exe, "-interaction=nonstopmode", f"-output-directory={out_pdf.parent}", str(src)]
                        )
                        res = subprocess.run(cmd, capture_output=True, text=True, timeout=45)
                        if res.returncode == 0 and _verified_pdf(out_pdf):
                            return {
                                "status": "success",
                                "backend": tex_bin,
                                "source": str(src),
                                "pdf_path": str(out_pdf),
                                "bytes": out_pdf.stat().st_size,
                            }
                    except Exception:
                        pass

        # 2. Pandoc + Headless Chromium / WeasyPrint (works seamlessly for .md, .tex, .html with rich CSS)
        resolved_title = title or src.stem.replace("_", " ")
        pc_res = cls._compile_with_pandoc_chromium(src, out_pdf, title=resolved_title)
        if pc_res.get("status") == "success" and _verified_pdf(out_pdf):
            return {
                "status": "success",
                "backend": pc_res["backend"],
                "source": str(src),
                "pdf_path": str(out_pdf),
                "bytes": out_pdf.stat().st_size,
            }

        pw_res = cls._compile_with_pandoc_weasyprint(src, out_pdf, title=resolved_title)
        if pw_res.get("status") == "success" and _verified_pdf(out_pdf):
            return {
                "status": "success",
                "backend": pw_res["backend"],
                "source": str(src),
                "pdf_path": str(out_pdf),
                "bytes": out_pdf.stat().st_size,
            }

        # 3. Pure-Python PySide6 QTextDocument + QPdfWriter (zero external binaries needed)
        raw_content = src.read_text(encoding="utf-8", errors="replace")
        is_html = ext in {".html", ".htm"}
        if ext == ".tex":
            # Strip basic LaTeX wrapper into readable paragraphs if pandoc wasn't available
            is_html = False
        qt_res = cls._compile_with_qt(raw_content, is_html=is_html, output_pdf=out_pdf)
        if qt_res.get("status") == "success" and _verified_pdf(out_pdf):
            return {
                "status": "success",
                "backend": qt_res["backend"],
                "source": str(src),
                "pdf_path": str(out_pdf),
                "bytes": out_pdf.stat().st_size,
            }

        return {
            "status": "error",
            "message": qt_res.get("message") or pc_res.get("message") or "All PDF backends failed.",
            "source": str(src),
        }

    @classmethod
    def create_pdf_document(cls, title: str, markdown_content: str, output_path: str = "") -> dict[str, Any]:
        """Writes Markdown source and compiles it directly into a verified PDF on disk."""
        safe_name = "".join(c if (c.isalnum() or c in "-_") else "_" for c in (title or "document")).strip("_") or "document"
        if output_path.strip():
            pdf_target = Path(os.path.abspath(os.path.expanduser(output_path.strip())))
            if pdf_target.suffix.lower() != ".pdf":
                pdf_target = pdf_target.with_suffix(".pdf")
            md_target = pdf_target.with_suffix(".md")
        else:
            docs_dir = Path.home() / "Downloads"
            docs_dir.mkdir(parents=True, exist_ok=True)
            md_target = docs_dir / f"{safe_name}.md"
            pdf_target = docs_dir / f"{safe_name}.pdf"

        md_target.parent.mkdir(parents=True, exist_ok=True)
        md_target.write_text(markdown_content, encoding="utf-8")
        compile_res = cls.compile_to_pdf(str(md_target), str(pdf_target), title=title)
        if compile_res.get("status") == "success":
            compile_res["markdown_path"] = str(md_target)
        return compile_res
