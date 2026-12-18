# <anchor7 module="pm_toolkit.guide_builder._lo_update_toc" layer="application" domain="workspace" classifiers="LAYER-APPLICATION, DOMAIN-WORKSPACE" summary="????????? ???? DOCX ????? LibreOffice ? ????????? ???????? ???????.">
#   <invariant id="INV-GUIDE-BUILDER-TOC-001" requirement="REQ-CLOSEOUT-001" checks="EXP-CLOSEOUT-001" proof="manual">EXP-CLOSEOUT-001 ?????????? ????? ??????????? ? ????????????? ???????? ? ?? ????????? ?????????? ???????.</invariant>
# </anchor7>
# -*- coding: utf-8 -*-
"""Обновление полей и оглавления в .docx через LibreOffice (headless, UNO).

Описание:
  - открывает документ SRC в скрытом LibreOffice;
  - обновляет все индексы (оглавления) и все текстовые поля (SEQ/REF/PAGEREF),
    чтобы номера рисунков, перекрёстные ссылки и содержание были уже заполненными;
  - сохраняет как MS Word 2007 XML в DST.

Аналог update_toc.py из прежнего рабочего каталога сборки,
но с обновлением и текстовых полей (нужно для SEQ-нумерации рисунков).

Использование: python3 _lo_update_toc.py <SRC.docx> <DST.docx>
"""
import os
import subprocess
import sys
import time
import shutil
import uuid
from pathlib import Path
from lo_runtime import short_workspace

import uno
from com.sun.star.beans import PropertyValue

SRC = os.path.abspath(sys.argv[1])
DST = os.path.abspath(sys.argv[2])
workspace = short_workspace()
work = Path(workspace.name)
local_src = work / 'in.docx'
local_dst = work / 'out.docx'
shutil.copyfile(SRC, local_src)
PROFILE = (work / 'p').as_uri()
PIPE = 'guide_' + uuid.uuid4().hex
desktop = None

bundled_soffice = Path(sys.executable).parent / ('soffice.exe' if os.name == 'nt' else 'soffice')
proc = subprocess.Popen([
    os.environ.get('PM_TOOLKIT_SOFFICE') or (str(bundled_soffice) if bundled_soffice.exists() else 'soffice'),
    "--headless", "--norestore", "--nologo", "--nodefault",
    "-env:UserInstallation=" + PROFILE,
    '--accept=pipe,name=' + PIPE + ';urp;StarOffice.ComponentContext',
], cwd=work, env={**os.environ, 'TEMP': str(work), 'TMP': str(work)}
)
try:
    local = uno.getComponentContext()
    resolver = local.ServiceManager.createInstanceWithContext(
        "com.sun.star.bridge.UnoUrlResolver", local)
    ctx = None
    for _ in range(90):           # до ~45 c на старт LO
        try:
            ctx = resolver.resolve(
                'uno:pipe,name=' + PIPE + ';urp;StarOffice.ComponentContext')
            break
        except Exception:
            if proc.poll() is not None:
                raise RuntimeError('LibreOffice завершился до подключения, код ' + str(proc.returncode))
            time.sleep(0.5)
    if ctx is None:
        raise SystemExit("не удалось подключиться к LibreOffice")

    desktop = ctx.ServiceManager.createInstanceWithContext("com.sun.star.frame.Desktop", ctx)
    p = PropertyValue(); p.Name = "Hidden"; p.Value = True
    doc = desktop.loadComponentFromURL(
        uno.systemPathToFileUrl(str(local_src)), "_blank", 0, (p,))
    if doc is None:
        raise RuntimeError('LibreOffice не открыл исходный DOCX')

    # обновляем оглавления/индексы
    n_idx = 0
    try:
        indexes = doc.getDocumentIndexes()
        n_idx = indexes.getCount()
        for i in range(n_idx):
            indexes.getByIndex(i).update()
    except Exception as e:
        raise RuntimeError('не удалось обновить оглавление') from e

    # обновляем все текстовые поля (SEQ, REF, PAGEREF, ...)
    try:
        doc.getTextFields().refresh()
    except Exception as e:
        raise RuntimeError('не удалось обновить поля') from e
    finally:
        try:
            doc.refresh()
        except Exception:
            pass

    print("оглавлений обновлено:", n_idx)
    if not n_idx:
        raise RuntimeError('LibreOffice не обнаружил оглавление')

    p2 = PropertyValue(); p2.Name = "FilterName"; p2.Value = "MS Word 2007 XML"
    doc.storeToURL(uno.systemPathToFileUrl(str(local_dst)), (p2,))
    doc.close(True)
    shutil.copyfile(local_dst, DST)
    print("сохранено:", DST)
finally:
    try:
        desktop.terminate()
    except Exception:
        pass
    try:
        proc.wait(timeout=30)
    except Exception:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
    workspace.cleanup()
