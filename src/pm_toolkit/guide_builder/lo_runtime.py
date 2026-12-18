# <anchor7 module="pm_toolkit.guide_builder.lo_runtime" layer="infrastructure" domain="workspace" classifiers="LAYER-INFRASTRUCTURE, DOMAIN-WORKSPACE" summary="??????? ???????? ????????? ??????? ? ???????????? DOCX ? PDF ????? LibreOffice.">
#   <invariant id="INV-GUIDE-BUILDER-LO-001" requirement="REQ-CLOSEOUT-001" checks="EXP-CLOSEOUT-001" accepts="short_workspace,export_pdf" proof="manual">EXP-CLOSEOUT-001 ??????? PDF ?????????? ????????????? ??????? ? ????????? ????????? ??????????.</invariant>
# </anchor7>
"""Короткие изолированные пути LibreOffice, независимо от каталога выпуска."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


def short_workspace():
    configured = os.environ.get('PM_TOOLKIT_LO_TEMP')
    if configured:
        base = Path(configured).resolve()
        base.mkdir(parents=True, exist_ok=True)
    elif os.name == 'nt' and Path('C:/Temp/opencode').is_dir():
        base = Path('C:/Temp/opencode')
    else:
        base = Path(tempfile.gettempdir())
    return tempfile.TemporaryDirectory(prefix='gl-', dir=base)


def export_pdf(source, destination, soffice):
    """LibreOffice видит только короткие пути. destination — ещё не опубликованный файл."""
    with short_workspace() as temporary:
        work = Path(temporary)
        local_source = work / 'guide.docx'
        shutil.copyfile(source, local_source)
        conversion = subprocess.run(
            [str(soffice), '-env:UserInstallation=' + (work / 'p').as_uri(),
             '--headless', '--convert-to', 'pdf', str(local_source), '--outdir', str(work)],
            cwd=work, env={**os.environ, 'TEMP': str(work), 'TMP': str(work)},
            capture_output=True, text=True, errors='replace', timeout=180)
        pdf = work / 'guide.pdf'
        if conversion.returncode or not pdf.exists() or not pdf.read_bytes().startswith(b'%PDF-'):
            raise RuntimeError('экспорт PDF не выполнен: ' + conversion.stdout + conversion.stderr)
        shutil.copyfile(pdf, destination)
