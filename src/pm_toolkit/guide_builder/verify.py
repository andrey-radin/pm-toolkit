# <anchor7 module="pm_toolkit.guide_builder.verify" layer="interface" domain="workspace" classifiers="LAYER-INTERFACE, DOMAIN-WORKSPACE" summary="????????? ???????? ? ????????? DOCX ?? ??????????, ???????, ??????? ? ????????.">
#   <invariant id="INV-GUIDE-BUILDER-VERIFY-001" requirement="REQ-CLOSEOUT-001" checks="EXP-CLOSEOUT-001" accepts="err,warn,ok,ref_regex_repo" proof="manual">EXP-CLOSEOUT-001 ?????? ???????? ??????? ??????????? ??????? ??? ?????????? ?????????, ???????????? ?????????? ??? ????? ???????.</invariant>
# </anchor7>
# -*- coding: utf-8 -*-
"""QA-проверка руководства перед/после сборки.

Проверяет:
 1. content.yaml — синтаксис и согласованность:
      - у каждого рисунка есть файл в screens/;
      - нет «осиротевших» скриншотов (есть файлы, не упомянутые в манифесте);
      - xref-номера рисунков в диапазоне 1..N;
      - «раздел N» / «Приложени.. X» в тексте ссылаются на существующие заголовки;
 2. собранный .docx (если есть):
      - каждая ссылка REF указывает на существующую закладку (битых нет);
      - число полей SEQ == числу рисунков в манифесте;
      - оглавление заполнено;

Опции:
  --pdf   дополнительно проверить число страниц (через LibreOffice, ~10-20 c).
  exit code: 0 — ошибок нет (допустимы предупреждения), 1 — есть ошибки.
"""
import os
import re
import sys
import subprocess
import argparse
import json
from pathlib import Path
from release import digest, inspect_docx, receipt_path, source_digest

import yaml
import docx
from docx.oxml.ns import qn

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--content', required=True)
parser.add_argument('--screens', required=True)
parser.add_argument('--template', required=True)
parser.add_argument('--output', required=True)
parser.add_argument('--pdf', action='store_true')
args = parser.parse_args()
YAML, SCREENS, OUT = args.content, args.screens, args.output

errors = []
warnings = []


def err(msg):
    errors.append(msg)
    print("  [ОШИБКА]", msg)


def warn(msg):
    warnings.append(msg)
    print("  [warning]", msg)


def ok(msg):
    print("  [ok]", msg)


def ref_regex_repo():
    "Разделы/приложения, упоминаемые в тексте: 'раздел 3.3', 'Приложении Б' и т.п."
    return re.compile(r'раздел[а-яё]*\s+(\d+(?:\.\d+)*)|[Пп]риложени[а-яё]*\s+([А-Я])')


# ---------------------------------------------------------------------------
print("=== 1. content.yaml ===")
with open(YAML, encoding="utf-8") as f:
    manifest = yaml.safe_load(f)
if not isinstance(manifest, dict) or "content" not in manifest:
    err("в content.yaml нет ключа 'content'")
    sys.exit(1)
items = manifest["content"]
fig_files = [it["figure"]["file"] for it in items if "figure" in it]
print("элементов:", len(items), "| рисунков по манифесту:", len(fig_files))

# рисунки: файлы существуют
missing = [fn for fn in fig_files if not os.path.exists(os.path.join(SCREENS, fn))]
if missing:
    err("нет файлов в screens/: " + ", ".join(missing))
else:
    ok("все файлы рисунков на месте (" + str(len(fig_files)) + ")")

# лишние скриншоты
used = set(fig_files)
extra = sorted(
    fn for fn in (os.listdir(SCREENS) if os.path.isdir(SCREENS) else [])
    if os.path.isfile(os.path.join(SCREENS, fn)) and not fn.startswith(".") and fn not in used
)
if extra:
    warn("файлы в screens/ не используются манифестом: " + ", ".join(extra))

# xref-номера
xref_nums = [n for it in items for n in it.get("xref", [])]
bad_xref = [n for n in xref_nums if type(n) is not int or not (1 <= n <= len(fig_files))]
if bad_xref:
    err("xref-ссылки на несуществующие рисунки: " + str(bad_xref))
else:
    ok("xref-номера в диапазоне 1..%d" % len(fig_files))

# заголовки (нумерация как в рендерере: h1->1, h2->h1.h2, h3->h1.h2.h3)
H = {"h1": 0, "h2": 0, "h3": 0}
headings = set()
appendix_letters = set()
for raw in items:
    for key, val in raw.items():
        if key == "h1":
            H["h1"] += 1; H["h2"] = 0; H["h3"] = 0
            numbered = val if isinstance(val, str) else val.get("numbered", True)
            if numbered:
                headings.add(str(H["h1"]))
            else:
                text = val if isinstance(val, str) else val.get("text", "")
                mm = re.match(r"Приложение ([А-Я])", text)
                if mm:
                    appendix_letters.add(mm.group(1))
        elif key == "h2":
            H["h2"] += 1; H["h3"] = 0
            headings.add("%d.%d" % (H["h1"], H["h2"]))
        elif key == "h3":
            H["h3"] += 1
            headings.add("%d.%d.%d" % (H["h1"], H["h2"], H["h3"]))

# упоминания в тексте -> существуют ли заголовки
bad_refs = []
for raw in items:
    for key, val in raw.items():
        if key in ("body", "bullet", "step") and isinstance(val, str):
            for m in ref_regex_repo().finditer(val):
                if m.group(1) and m.group(1) not in headings:
                    bad_refs.append(m.group(1))
                if m.group(2) and m.group(2) not in appendix_letters:
                    bad_refs.append("Прил." + m.group(2))
if bad_refs:
    err("в тексте ссылки на отсутствующие заголовки: " + ", ".join(sorted(set(bad_refs))))
else:
    ok("все «раздел N» / «Приложение X» ссылки валидны")

# ---------------------------------------------------------------------------
print("=== 2. собранный .docx ===")
if not os.path.exists(OUT):
    err("нет собранного документа — запустите сборку руководства")
else:
    try:
        receipt = json.loads(receipt_path(OUT).read_text(encoding='utf-8'))
        if receipt.get('status') not in ('ready', 'draft'):
            err('последняя сборка не завершилась: ' + receipt.get('status', '?'))
        if receipt.get('docx_sha256') != digest(OUT):
            err('DOCX изменён после сборки или принадлежит другому выпуску')
        if receipt.get('source_sha256') != source_digest(YAML, SCREENS, args.template, manifest):
            err('DOCX устарел относительно YAML, шаблона или рисунков')
    except (OSError, ValueError, KeyError) as exc:
        err('нет проверяемой записи сборки: ' + str(exc))
    try:
        for message in inspect_docx(OUT, manifest, SCREENS):
            err(message)
    except Exception as exc:
        err('DOCX не читается: ' + str(exc))
    if errors:
        sys.exit(1)
    d = docx.Document(OUT)
    bx = d.element.body
    bms = {b.get(qn("w:name")) for b in bx.findall(".//" + qn("w:bookmarkStart"))}
    instrs = [t.text for t in bx.findall(".//" + qn("w:instrText")) if t.text]
    ref_targets = set()
    for t in instrs:
        m = re.search(r"REF\s+(\S+?)\s", t)
        if m:
            ref_targets.add(m.group(1))
    broken = [r for r in ref_targets if r not in bms]
    if broken:
        err("битые REF (нет закладки): " + ", ".join(broken))
    else:
        ok("REF-ссылок: %d, все цели существуют" % len(ref_targets))
    seq = len([t for t in instrs if "SEQ" in t])
    if seq != len(fig_files):
        err("полей SEQ: %d, а рисунков по манифесту: %d" % (seq, len(fig_files)))
    else:
        ok("полей SEQ: %d = рисунков в манифесте" % seq)
    ok('оглавление заполнено, содержание и цели рисунков соответствуют выпуску')

# ---------------------------------------------------------------------------
if args.pdf and os.path.exists(OUT):
    print("=== 3. число страниц (LibreOffice) ===")
    from lo_runtime import export_pdf, short_workspace
    from workspace import libreoffice_paths
    try:
        with short_workspace() as temporary:
            pdf = Path(temporary) / 'guide.pdf'
            _, soffice = libreoffice_paths()
            export_pdf(OUT, pdf, soffice)
            out = subprocess.run(['pdfinfo', str(pdf)], capture_output=True, text=True).stdout
            m = re.search(r'Pages:\s+(\d+)', out)
            ok('страниц в PDF: %s' % (m.group(1) if m else '?'))
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
        err('не удалось получить число страниц: ' + str(exc))

# ---------------------------------------------------------------------------
print()
if errors:
    print("ПРОВАЛ: %d ошибок" % len(errors))
    sys.exit(1)
print("OK: ошибок нет%s" % (" (%d предупреждений)" % len(warnings) if warnings else ""))
sys.exit(0)
