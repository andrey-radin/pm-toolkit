# <anchor7 module="scripts.b6.export" layer="test" domain="research" classifiers="LAYER-TEST, DOMAIN-RESEARCH" summary="Готовит контрольный выпуск Word и PDF для B6.">
#   <invariant id="INV-B6-EXPORT-001" requirement="REQ-COMPOSE-001" checks="EXP-B6-PILOT-001" accepts="option, export" proof="manual">EXP-B6-PILOT-001 экспортирует PDF из повторно открытого DOCX</invariant>
# </anchor7>
"""Обновление учебного DOCX и экспорт сохранённой редакции через Python LibreOffice."""

import os
import subprocess
import sys
import time
from pathlib import Path
from uuid import uuid4

import uno
from com.sun.star.beans import PropertyValue
from com.sun.star.connection import NoConnectException


def option(name, value):
    item = PropertyValue()
    item.Name, item.Value = name, value
    return item


def export(folder: Path) -> None:
    channel = f'pipe,name=b6{uuid4().hex};urp;StarOffice.ComponentContext'
    office = subprocess.Popen([
        os.environ.get('SOFFICE', 'soffice'), '--headless', '--norestore', '--nodefault',
        f'-env:UserInstallation={(folder / "profile").as_uri()}', f'--accept={channel}',
    ])
    desktop = None
    try:
        local = uno.getComponentContext()
        resolver = local.ServiceManager.createInstanceWithContext('com.sun.star.bridge.UnoUrlResolver', local)
        for _ in range(100):
            try:
                context = resolver.resolve('uno:' + channel)
                break
            except NoConnectException:
                time.sleep(0.2)
        else:
            raise TimeoutError('LibreOffice не запустился')
        desktop = context.ServiceManager.createInstanceWithContext('com.sun.star.frame.Desktop', context)
        hidden = (option('Hidden', True),)
        doc = desktop.loadComponentFromURL((folder / 'draft.docx').as_uri(), '_blank', 0, hidden)
        indexes = doc.getDocumentIndexes()
        if indexes.getCount() != 1:
            raise ValueError('В учебном документе требуется одно оглавление')
        indexes.getByIndex(0).update()
        target = (folder / 'guide.docx').as_uri()
        doc.storeAsURL(target, (option('FilterName', 'Office Open XML Text'),))
        doc.close(True)
        saved = desktop.loadComponentFromURL(target, '_blank', 0, hidden)
        saved.storeToURL((folder / 'guide.pdf').as_uri(), (option('FilterName', 'writer_pdf_Export'),))
        saved.close(True)
    finally:
        if desktop is not None:
            desktop.terminate()
        try:
            office.wait(timeout=10)
        except subprocess.TimeoutExpired:
            office.kill()
            office.wait()


if __name__ == '__main__':
    export(Path(sys.argv[1]).resolve())
