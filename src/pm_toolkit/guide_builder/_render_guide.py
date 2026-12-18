# <anchor7 module="pm_toolkit.guide_builder._render_guide" layer="application" domain="workspace" classifiers="LAYER-APPLICATION, DOMAIN-WORKSPACE" summary="???????? DOCX ?? ?????????, ??????? ? ???????, ???????? ????? ? ?????? ???????.">
#   <invariant id="INV-GUIDE-BUILDER-RENDER-001" requirement="REQ-CLOSEOUT-001" checks="EXP-CLOSEOUT-001" accepts="bookmark_id,children_with_tag,find_sectpr_paras,set_title_text,p_style_el,set_style,set_nump,set_page_break_before,set_outline,add_run,run_xml,render_par,h1,h2,h3,body,bullet,step,hyperlink,add_bookmark,add_bookmark_run,add_ref_field,add_seq_field,figure,xref_block,set_cell_bg,table_matrix,toc_field,render_item,patch_zip" proof="manual">EXP-CLOSEOUT-001 ???????? ????????? ????? ? ?????? ???????, ???????? ??????? ? ?????? ?? ?????????.</invariant>
# </anchor7>
# -*- coding: utf-8 -*-
"""
Сборка «Руководства пользователя» административной панели ВНУТРЬ
корпоративного шаблона DOCX.

Используются логотип и вёрстка первого листа, страницы «СОДЕРЖАНИЕ», стили,
авто-нумерация заголовков (numId 3), маркированный список (numId 25), колонтитулы
и нумерация страниц исходного шаблона. Тело документа полностью заменяется
контентом руководства пользователя.
"""
import os, re, zipfile, sys
import docx
from docx import Document
from docx.shared import Pt, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

ROOT = os.path.dirname(os.path.abspath(__file__))
import json
import yaml
CONFIG = json.loads(sys.argv[1])
SCREENS = CONFIG['screens']
TEMPLATE = CONFIG['template']
OUT = CONFIG['output']
with open(CONFIG['content'], encoding='utf-8') as source:
    MANIFEST = yaml.safe_load(source)

FT = "Tahoma"          # шрифт тела/списков шаблона
FHEAD = "Tahoma"       # шрифт заголовков H1/H2 (Tahoma везде)

doc = Document(TEMPLATE)
body_el = doc.element.body
kids = list(body_el)
_bookmark_id = max((int(el.get(qn('w:id'))) for el in body_el.iter(qn('w:bookmarkStart'))), default=0)

def bookmark_id():
    global _bookmark_id
    _bookmark_id += 1
    return str(_bookmark_id)

# Независимая нумерация шагов без конфликта с numId шаблона.
numbering = doc.part.numbering_part.element
step_numid = max((int(el.get(qn('w:numId'))) for el in numbering.findall(qn('w:num'))), default=0) + 1
abstract_id = max((int(el.get(qn('w:abstractNumId'))) for el in numbering.findall(qn('w:abstractNum'))), default=0) + 1
abstract = OxmlElement('w:abstractNum'); abstract.set(qn('w:abstractNumId'), str(abstract_id))
level = OxmlElement('w:lvl'); level.set(qn('w:ilvl'), '0')
for tag, value in [('w:start', '1'), ('w:numFmt', 'decimal'), ('w:lvlText', '%1.')]:
    element = OxmlElement(tag); element.set(qn('w:val'), value); level.append(element)
abstract.append(level); numbering.append(abstract)
num = OxmlElement('w:num'); num.set(qn('w:numId'), str(step_numid))
abstract_ref = OxmlElement('w:abstractNumId'); abstract_ref.set(qn('w:val'), str(abstract_id))
num.append(abstract_ref); numbering.append(num)

# --------------------------------------------------------------------------
# 1. Обнаруживаем и сохраняем нужные элементы шаблона, остальное удаляем
# --------------------------------------------------------------------------
def children_with_tag():
    return list(body)

# найдём sectPr в параграфах (разрывы секций)
def find_sectpr_paras():
    res = []
    for i, el in enumerate(list(body_el)):
        tag = el.tag.split('}')[1]
        if tag == 'p':
            sp = el.findall('.//' + qn('w:sectPr'))
            if sp:
                res.append((i, el))
    return res

sect_paras = find_sectpr_paras()          # (index, el) для разрывов секций
final_sectpr = None
for el in list(body_el):
    if el.tag == qn('w:sectPr'):
        final_sectpr = el                 # финальный sectPr (конец документа)

# по порядку в документе sect_paras содержат разрывы; берём:
#   - первый разрыв -> заканчивает секцию 1 (титул+СОДЕРЖАНИЕ) — ОСТАВЛЯЕМ
#   - второй разрыв -> заканчивает секцию 2 (основной контент) — берём его sectPr как финальный
import copy
markers = [el for el in kids if ''.join(el.itertext()) and
           ''.join(t.text or '' for t in el.iter(qn('w:t'))).strip() == '{{GUIDE_CONTENT}}']
tail = []
if markers:
    if len(markers) != 1:
        raise ValueError('шаблон должен содержать одну метку {{GUIDE_CONTENT}}')
    first_break = markers[0]
    # Явная точка вставки: весь шаблон, включая секции после неё, сохраняется.
    tail = kids[kids.index(first_break) + 1:]
    for el in tail:
        body_el.remove(el)
    for el in list(first_break):
        if el.tag != qn('w:pPr'):
            first_break.remove(el)
elif sect_paras:
    first_break = sect_paras[0][1]
    # Совместимость с исходным шаблоном: титул до СОДЕРЖАНИЯ сохраняется.
    prefix = kids[:kids.index(first_break)]
    toc_heading = next((i for i, el in enumerate(prefix)
                        if ''.join(t.text or '' for t in el.iter(qn('w:t'))).strip().upper() == 'СОДЕРЖАНИЕ'), None)
    if toc_heading is None:
        raise ValueError('добавьте в шаблон метку {{GUIDE_CONTENT}}')
    for el in prefix[toc_heading + 1:]:
        body_el.remove(el)
    for el in kids[kids.index(first_break) + 1:]:
        body_el.remove(el)
        if el.tag == qn('w:sectPr') or el.findall('.//' + qn('w:sectPr')):
            if el.tag != qn('w:sectPr'):
                for child in list(el):
                    if child.tag != qn('w:pPr'):
                        el.remove(child)
            tail.append(el)
    for el in list(first_break):
        if el.tag != qn('w:pPr'):
            first_break.remove(el)
else:
    raise ValueError('односекционному шаблону нужна метка {{GUIDE_CONTENT}}')

# --------------------------------------------------------------------------
# 2. Меняем текст титула на наш
# --------------------------------------------------------------------------
def set_title_text(p_el, text):
    # оставляем первый run (с его rPr), меняем текст; лишние run'ы удаляем
    runs = p_el.findall(qn('w:r'))
    if not runs:
        return
    first = runs[0]
    ts = first.findall(qn('w:t'))
    if ts:
        ts[0].text = text
        for t in ts[1:]:
            first.remove(t)
    else:
        t = OxmlElement('w:t'); t.text = text; first.append(t)
    for r in runs[1:]:
        p_el.remove(r)

# Титул принадлежит шаблону; названия заказчика не подставляются из кода.

# --------------------------------------------------------------------------
# 3. Вспомогательные функции построения контента (добавляется в конец body,
#    т.е. в секцию 2 после first_break)
# --------------------------------------------------------------------------
def p_style_el(style_id):
    p = doc.add_paragraph()
    set_style(p, style_id)
    return p

def set_style(p, style_id):
    available = {el.get(qn('w:styleId')) for el in doc.styles.element}
    fallback = {'1': 'Heading1', '20': 'Heading2', 'ac': 'ListBullet',
                'affa': 'Normal', 'affff': 'Caption'}
    style_id = MANIFEST.get('styles', {}).get(style_id, style_id)
    if style_id not in available:
        style_id = fallback.get(style_id, 'Normal')
    pPr = p._p.get_or_add_pPr()
    st = pPr.find(qn('w:pStyle'))
    if st is None:
        st = OxmlElement('w:pStyle')
        pPr.insert(0, st)
    st.set(qn('w:val'), style_id)

def set_nump(p, numid, ilvl=0):
    pPr = p._p.get_or_add_pPr()
    numPr = OxmlElement('w:numPr')
    if ilvl or ilvl is not None:
        lv = OxmlElement('w:ilvl'); lv.set(qn('w:val'), str(ilvl)); numPr.append(lv)
    nid = OxmlElement('w:numId'); nid.set(qn('w:val'), str(numid)); numPr.append(nid)
    pPr.append(numPr)

def set_page_break_before(p):
    pPr = p._p.get_or_add_pPr()
    pb = OxmlElement('w:pageBreakBefore'); pPr.append(pb)

def set_outline(p, lvl):
    pPr = p._p.get_or_add_pPr()
    ol = OxmlElement('w:outlineLvl'); ol.set(qn('w:val'), str(lvl)); pPr.append(ol)

def add_run(p, text, font=FT, size=24, bold=False, italic=False):
    r = p.add_run(text)
    r.font.name = font
    r.font.size = Pt(size / 2)
    r.bold = bold
    r.italic = italic
    return r

def run_xml(p, text, font=FT, size=24, bold=False, italic=False, caps=False):
    """Добавляет run с явным w:rPr (для надёжного форматирования)."""
    r = p.add_run()
    rPr = OxmlElement('w:rPr')
    rf = OxmlElement('w:rFonts')
    rf.set(qn('w:ascii'), font); rf.set(qn('w:hAnsi'), font); rf.set(qn('w:cs'), font)
    rPr.append(rf)
    if bold:
        b = OxmlElement('w:b'); rPr.append(b)
    if italic:
        i = OxmlElement('w:i'); rPr.append(i)
    if caps:
        c = OxmlElement('w:caps'); rPr.append(c)
    sz = OxmlElement('w:sz'); sz.set(qn('w:val'), str(size)); rPr.append(sz)
    szcs = OxmlElement('w:szCs'); szcs.set(qn('w:val'), str(size)); rPr.append(szcs)
    r._r.insert(0, rPr)
    t = OxmlElement('w:t'); t.text = text; t.set(qn('xml:space'), 'preserve')
    r._r.append(t)
    return r

# --- перекрёстные ссылки на разделы/приложения (закладки + внутренние ссылки) ---
# паттерн: "раздел 5.11", "разделе 3.3", "Приложении А" и т.п.
_REF_RE = re.compile(
    r'раздел[а-яё]*\s+(\d+(?:\.\d+)*)|[Пп]риложени[а-яё]*\s+([А-Я])'
)
_RAZD_BM = {}        # номер раздела (например "5.11") -> имя закладки
_PRI_BM = {}         # буква приложения ("а"/"б") -> имя закладки

def _bm_for_ref(m):
    """Возвращает имя закладки для совпадения."""
    if m.group(1):                       # раздел N
        num = m.group(1)
        return 'razd_' + num.replace('.', '_')
    if m.group(2):                       # приложение А/Б
        letter = m.group(2)
        lat = {'А': 'a', 'Б': 'b', 'A': 'a', 'B': 'b'}
        return 'prilozhenie_' + lat.get(letter, letter.lower())
    return None

def render_par(p, text, font=FT, size=24, bold=False):
    """Заполняет абзац текстом, превращая «раздел N», «Приложение А/Б» в перекрёстные
    ссылки Word — поля REF с закладкой (синее подчёркнутое значение, переход по Ctrl+клик)."""
    pos = 0
    for m in _REF_RE.finditer(text):
        seg = text[pos:m.start()]
        if seg:
            run_xml(p, seg, font=font, size=size, bold=bold)
        whole = m.group(0)
        if m.group(1):                       # "раздел 3.3" -> "раздел " + REF("3.3")
            num = m.group(1)
            prefix = whole[:len(whole) - len(num)]
            if prefix:
                run_xml(p, prefix, font=font, size=size, bold=bold)
            add_ref_field(p, 'razd_' + num.replace('.', '_'), num)
        elif m.group(2):                     # "Приложении А" -> "Приложении " + REF("А")
            letter = m.group(2)
            prefix = whole[:-1]              # без последней буквы (номер приложения)
            if prefix:
                run_xml(p, prefix, font=font, size=size, bold=bold)
            lat = {'А': 'a', 'Б': 'b', 'A': 'a', 'B': 'b'}
            add_ref_field(p, 'prilozhenie_' + lat.get(letter, letter.lower()), letter)
        pos = m.end()
    if pos < len(text):
        run_xml(p, text[pos:], font=font, size=size, bold=bold)

# заголовки
_h1_first = {'n': 0}
_H = {'h1': 0, 'h2': 0, 'h3': 0}

def h1(text, page_break=True, numbered=True, book=None):
    _H['h1'] += 1; _H['h2'] = 0; _H['h3'] = 0
    p = doc.add_paragraph()
    set_style(p, '1')                       # heading 1 (Tahoma bold CAPS)
    set_outline(p, 0)                       # уровень оглавления 1 (для поля TOC)
    set_nump(p, 0, 0)                       # отключаем автонумерацию (цифры литеральные)
    if page_break and _h1_first['n'] > 0:
        set_page_break_before(p)
    _h1_first['n'] += 1
    if numbered:
        num = str(_H['h1'])
        rn = run_xml(p, num + ' ', font=FHEAD, size=24, bold=True)
        add_bookmark_run(p, rn._r, 'razd_%d' % _H['h1'])   # закладка вокруг номера
        _RAZD_BM[num] = 'razd_%d' % _H['h1']
        run_xml(p, text, font=FHEAD, size=24, bold=True)
    else:
        # «Приложение А. Заголовок» — закладка вокруг буквы приложения
        mm = re.match(r'Приложение ([А-Я])\.?\s*(.*)', text)
        if mm:
            letter = mm.group(1); rest = mm.group(2)
            run_xml(p, 'Приложение ', font=FHEAD, size=24, bold=True)
            rn = run_xml(p, letter, font=FHEAD, size=24, bold=True)
            add_bookmark_run(p, rn._r, book or ('prilozhenie_' + letter.lower()))
            run_xml(p, '. ' + rest if rest else '.', font=FHEAD, size=24, bold=True)
        else:
            run_xml(p, text, font=FHEAD, size=24, bold=True)
    return p

def h2(text):
    _H['h2'] += 1; _H['h3'] = 0
    p = doc.add_paragraph()
    set_style(p, '20')                      # _Основной_текст_абзац_нумерованный_2
    set_nump(p, 0, 0)
    set_outline(p, 1)
    num = '%d.%d' % (_H['h1'], _H['h2'])
    rn = run_xml(p, num + ' ', font=FT, size=22, bold=True)
    name = 'razd_%d_%d' % (_H['h1'], _H['h2'])
    _RAZD_BM[num] = name
    add_bookmark_run(p, rn._r, name)        # закладка вокруг номера
    run_xml(p, text, font=FT, size=22, bold=True)
    return p

def h3(text):
    _H['h3'] += 1
    p = doc.add_paragraph()
    set_style(p, '20')
    set_nump(p, 0, 0)
    set_outline(p, 2)
    num = '%d.%d.%d' % (_H['h1'], _H['h2'], _H['h3'])
    rn = run_xml(p, num + ' ', font=FT, size=22, bold=True)
    name = 'razd_%d_%d_%d' % (_H['h1'], _H['h2'], _H['h3'])
    _RAZD_BM[num] = name
    add_bookmark_run(p, rn._r, name)
    run_xml(p, text, font=FT, size=22, bold=True)
    return p

# абзац основного текста
def body(text, bold=False):
    p = doc.add_paragraph()
    p.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    render_par(p, text, font=FT, size=24, bold=bold)
    return p

# маркированный список (стиль _Маркированный_список, numId 25)
def bullet(text):
    p = doc.add_paragraph()
    set_style(p, 'ac')
    render_par(p, text, font=FT, size=24)
    return p

# нумерованный шаг (numId 48 -> будет добавлен в numbering.xml)
def step(text):
    p = doc.add_paragraph()
    set_style(p, 'affa')   # Body Text (без маркера)
    p.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    set_nump(p, step_numid, 0)
    render_par(p, text, font=FT, size=24)
    return p

def hyperlink(p, url, text):
    part = doc.part
    rid = part.relate_to(url, docx.opc.constants.RELATIONSHIP_TYPE.HYPERLINK, is_external=True)
    hl = OxmlElement('w:hyperlink'); hl.set(qn('r:id'), rid)
    r = OxmlElement('w:r'); rPr = OxmlElement('w:rPr')
    rf = OxmlElement('w:rFonts'); rf.set(qn('w:ascii'), FT); rf.set(qn('w:hAnsi'), FT)
    c = OxmlElement('w:color'); c.set(qn('w:val'), '0563C1')
    u = OxmlElement('w:u'); u.set(qn('w:val'), 'single')
    sz = OxmlElement('w:sz'); sz.set(qn('w:val'), '24')
    rPr.append(rf); rPr.append(c); rPr.append(u); rPr.append(sz)
    t = OxmlElement('w:t'); t.text = text; t.set(qn('xml:space'), 'preserve')
    r.append(rPr); r.append(t); hl.append(r)
    p._p.append(hl)

def add_bookmark(p, name):
    run = p.runs[-1]
    bid = bookmark_id()
    start = OxmlElement('w:bookmarkStart'); start.set(qn('w:id'), bid); start.set(qn('w:name'), name)
    end = OxmlElement('w:bookmarkEnd'); end.set(qn('w:id'), bid)
    run._r.addprevious(start); run._r.addnext(end)

def add_bookmark_run(p, run_el, name):
    """Закладка вокруг конкретного run (например, вокруг номера заголовка)."""
    bid = bookmark_id()
    start = OxmlElement('w:bookmarkStart'); start.set(qn('w:id'), bid); start.set(qn('w:name'), name)
    end = OxmlElement('w:bookmarkEnd'); end.set(qn('w:id'), bid)
    run_el.addprevious(start); run_el.addnext(end)

def add_ref_field(p, bookmark, cache_text):
    """Стандартная перекрёстная ссылка Word: { REF bookmark \\h } с синим подчёркнутым значением."""
    def _run(kind=None, text=None):
        r = OxmlElement('w:r')
        rPr = OxmlElement('w:rPr')
        rf = OxmlElement('w:rFonts')
        rf.set(qn('w:ascii'), FT); rf.set(qn('w:hAnsi'), FT); rf.set(qn('w:cs'), FT)
        rPr.append(rf)
        sz = OxmlElement('w:sz'); sz.set(qn('w:val'), '24'); rPr.append(sz)
        if text is not None:
            c = OxmlElement('w:color'); c.set(qn('w:val'), '0563C1'); rPr.append(c)
            u = OxmlElement('w:u'); u.set(qn('w:val'), 'single'); rPr.append(u)
        r.append(rPr)
        if kind == 'begin':
            f = OxmlElement('w:fldChar'); f.set(qn('w:fldCharType'), 'begin'); r.append(f)
        elif kind == 'separate':
            f = OxmlElement('w:fldChar'); f.set(qn('w:fldCharType'), 'separate'); r.append(f)
        elif kind == 'end':
            f = OxmlElement('w:fldChar'); f.set(qn('w:fldCharType'), 'end'); r.append(f)
        elif text is not None:
            t = OxmlElement('w:t'); t.text = text; t.set(qn('xml:space'), 'preserve'); r.append(t)
        return r
    r1 = _run('begin')
    r2 = _run(); it = OxmlElement('w:instrText'); it.set(qn('xml:space'), 'preserve')
    it.text = ' REF {0} \\h '.format(bookmark)
    r2.append(it)
    r3 = _run('separate')
    r4 = _run(text=cache_text)
    r5 = _run('end')
    for rr in (r1, r2, r3, r4, r5):
        p._p.append(rr)

def add_seq_field(p, seq_name, cache_text):
    """Поле автонумерации Word: { SEQ seq_name \\* ARABIC } с кэшированным значением cache_text.
    Число рисунков/таблиц Word обновляет автоматически (при F9), а не вручную, как в .build."""
    def _run(kind=None, text=None):
        r = OxmlElement('w:r')
        rPr = OxmlElement('w:rPr')
        rf = OxmlElement('w:rFonts')
        rf.set(qn('w:ascii'), FT); rf.set(qn('w:hAnsi'), FT); rf.set(qn('w:cs'), FT)
        rPr.append(rf)
        sz = OxmlElement('w:sz'); sz.set(qn('w:val'), '24'); rPr.append(sz)
        r.append(rPr)
        if kind == 'begin':
            f = OxmlElement('w:fldChar'); f.set(qn('w:fldCharType'), 'begin'); r.append(f)
        elif kind == 'separate':
            f = OxmlElement('w:fldChar'); f.set(qn('w:fldCharType'), 'separate'); r.append(f)
        elif kind == 'end':
            f = OxmlElement('w:fldChar'); f.set(qn('w:fldCharType'), 'end'); r.append(f)
        elif text is not None:
            t = OxmlElement('w:t'); t.text = text; t.set(qn('xml:space'), 'preserve'); r.append(t)
        return r
    r1 = _run('begin')
    r2 = _run(); it = OxmlElement('w:instrText'); it.set(qn('xml:space'), 'preserve')
    it.text = ' SEQ {0} \\* ARABIC '.format(seq_name)
    r2.append(it)
    r3 = _run('separate')
    r4 = _run(text=cache_text)
    r5 = _run('end')
    for rr in (r1, r2, r3, r4, r5):
        p._p.append(rr)
    return r1, r2, r3, r4, r5

_fig_counter = {'n': 0}
NFIG = sum('figure' in item for item in MANIFEST['content'])
_fig_bookmarks = {i: 'ris_{0}'.format(i) for i in range(1, NFIG + 1)}

def figure(img, caption):
    _fig_counter['n'] += 1
    n = _fig_counter['n']
    bm = 'ris_{0}'.format(n)
    path = os.path.join(SCREENS, img)
    pimg = doc.add_paragraph()
    pimg.alignment = WD_ALIGN_PARAGRAPH.CENTER
    pimg.paragraph_format.space_before = Pt(6)
    run_img = pimg.add_run()
    run_img.add_picture(path, width=Cm(15.0))
    p = doc.add_paragraph()
    set_style(p, 'affff')     # _Рисунок_Название (по центру)
    run_xml(p, "Рисунок ", font=FT, size=24)
    runs = add_seq_field(p, 'Рисунок', str(n))   # автонумерация SE
    # закладка вокруг всего поля SEQ: REF возвращает отображаемый номер рисунка
    bid = bookmark_id()
    bstart = OxmlElement('w:bookmarkStart'); bstart.set(qn('w:id'), bid); bstart.set(qn('w:name'), bm)
    bend = OxmlElement('w:bookmarkEnd'); bend.set(qn('w:id'), bid)
    runs[0].addprevious(bstart)
    runs[-1].addnext(bend)
    run_xml(p, " – ", font=FT, size=24)
    run_xml(p, caption, font=FT, size=24)
    return n, bm

def xref_block(numbers, prefix="(см. ", suffix=")."):
    p = doc.add_paragraph()
    p.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    if prefix:
        run_xml(p, prefix, font=FT, size=24)
    for i, n in enumerate(numbers):
        if i > 0:
            sep = " и " if i == len(numbers) - 1 else ", "
            run_xml(p, sep, font=FT, size=24)
        run_xml(p, "Рисунок ", font=FT, size=24)
        add_ref_field(p, _fig_bookmarks[n], str(n))
    if suffix:
        run_xml(p, suffix, font=FT, size=24)
    return p

def set_cell_bg(cell, color="D9E2F3"):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement('w:shd')
    shd.set(qn('w:val'), 'clear'); shd.set(qn('w:color'), 'auto'); shd.set(qn('w:fill'), color)
    tcPr.append(shd)

def _cell_format(cell, width_cm, header):
    """Оформление ячейки как в шаблоне: vAlign center, поля 40/80, рамки single 4px,
    заливка EDEDED для шапки."""
    tcPr = cell._tc.get_or_add_tcPr()
    tcW = OxmlElement('w:tcW')
    tcW.set(qn('w:type'), 'dxa'); tcW.set(qn('w:w'), str(int(round(width_cm * 567))))
    tcPr.append(tcW)
    va = OxmlElement('w:vAlign'); va.set(qn('w:val'), 'center'); tcPr.append(va)
    mar = OxmlElement('w:tcMar')
    for edge, val in (('top', '40'), ('left', '80'), ('bottom', '40'), ('right', '80')):
        e = OxmlElement('w:' + edge); e.set(qn('w:w'), val); e.set(qn('w:type'), 'dxa'); mar.append(e)
    tcPr.append(mar)
    br = OxmlElement('w:tcBorders')
    for edge in ('top', 'left', 'bottom', 'right'):
        e = OxmlElement('w:' + edge)
        e.set(qn('w:val'), 'single'); e.set(qn('w:sz'), '4'); e.set(qn('w:space'), '0'); e.set(qn('w:color'), '000000')
        br.append(e)
    tcPr.append(br)
    if header:
        shd = OxmlElement('w:shd')
        shd.set(qn('w:val'), 'clear'); shd.set(qn('w:color'), 'auto'); shd.set(qn('w:fill'), 'EDEDED')
        tcPr.append(shd)

def _cell_para(cell, text, header, align):
    p = cell.paragraphs[0]
    # чистые параметры абзаца
    pPr = p._p.get_or_add_pPr()
    for tag in ('w:spacing', 'w:jc'):
        el = pPr.find(qn(tag))
        if el is not None:
            pPr.remove(el)
    sp = OxmlElement('w:spacing')
    sp.set(qn('w:before'), '0'); sp.set(qn('w:after'), '0')
    sp.set(qn('w:line'), '240'); sp.set(qn('w:lineRule'), 'auto')
    pPr.insert(0, sp)
    jc = OxmlElement('w:jc'); jc.set(qn('w:val'), align); pPr.append(jc)
    p.paragraph_format.first_line_indent = None
    # run
    for r in list(p.runs):
        r._r.getparent().remove(r._r)
    render_par(p, text, font='Tahoma', size=_table_font_size, bold=header)

def table_matrix(rows, widths=None, font_size=18, header_bg="EDEDED"):
    """Таблица в формате шаблона: шапка с заливкой EDEDED (жирная, по центру, повторяется),
    ячейки с полями 40/80 и одинарными рамками, вертикальное центрирование,
    выравнивание текста по колонкам (короткие значения — по центру, длинные — по левому краю)."""
    global _table_font_size
    _table_font_size = font_size
    n_rows = len(rows); n_cols = len(rows[0])
    if widths is None:
        widths = [17.5 / n_cols] * n_cols
    t = doc.add_table(rows=n_rows, cols=n_cols)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    tblPr = t._tbl.tblPr
    # очищаем определённый python-docx tblStyle (если есть)
    for el in list(tblPr):
        if el.tag == qn('w:tblStyle'):
            tblPr.remove(el)
    tblW = OxmlElement('w:tblW')
    tblW.set(qn('w:w'), str(int(round(sum(widths) * 567)))); tblW.set(qn('w:type'), 'dxa')
    tblPr.append(tblW)
    layout = OxmlElement('w:tblLayout'); layout.set(qn('w:type'), 'fixed'); tblPr.append(layout)
    ind = OxmlElement('w:tblInd'); ind.set(qn('w:w'), '0'); ind.set(qn('w:type'), 'dxa'); tblPr.append(ind)
    look = OxmlElement('w:tblLook')
    look.set(qn('w:firstColumn'), '1'); look.set(qn('w:firstRow'), '1'); look.set(qn('w:lastColumn'), '0')
    look.set(qn('w:lastRow'), '0'); look.set(qn('w:noHBand'), '0'); look.set(qn('w:noVBand'), '1')
    look.set(qn('w:val'), '04A0')
    tblPr.append(look)

    # выравнивание по колонкам: короткие значения -> center, длинные -> left
    aligns = ['center'] * n_cols
    for j in range(n_cols):
        maxlen = 0
        for i in range(1, n_rows):
            maxlen = max(maxlen, len(str(rows[i][j])))
        if maxlen > 12:
            aligns[j] = 'left'

    for i in range(n_rows):
        tr = t.rows[i]._tr
        trPr = tr.get_or_add_trPr()
        if i == 0:
            cs = OxmlElement('w:cantSplit'); trPr.append(cs)
            th = OxmlElement('w:tblHeader'); trPr.append(th)
        for j in range(n_cols):
            cell = t.cell(i, j)
            _cell_format(cell, widths[j], header=(i == 0))
            _cell_para(cell, str(rows[i][j]), header=(i == 0), align=(aligns[j] if i else 'center'))
    return t

def toc_field():
    p = doc.add_paragraph()
    r1 = p.add_run(); f1 = OxmlElement('w:fldChar'); f1.set(qn('w:fldCharType'), 'begin'); f1.set(qn('w:dirty'), 'true'); r1._r.append(f1)
    r2 = p.add_run(); it = OxmlElement('w:instrText'); it.set(qn('xml:space'), 'preserve')
    it.text = ' TOC \\o "1-3" \\h \\z \\u '
    r2._r.append(it)
    r3 = p.add_run(); f3 = OxmlElement('w:fldChar'); f3.set(qn('w:fldCharType'), 'separate'); r3._r.append(f3)
    r4 = p.add_run("Содержание будет сформировано при обновлении полей (в MS Word: Ctrl+A, F9).")
    r4.font.name = FT; r4.font.size = Pt(12)
    r5 = p.add_run(); f5 = OxmlElement('w:fldChar'); f5.set(qn('w:fldCharType'), 'end'); r5._r.append(f5)
    return p

# --------------------------------------------------------------------------
# 4. Вставляем поле TOC после «СОДЕРЖАНИЕ» (в секцию 1, до first_break)
# --------------------------------------------------------------------------
first_break.addprevious(toc_field()._p)

# --------------------------------------------------------------------------
# 5. ИСТОРИЯ ИСПРАВЛЕНИЙ + весь контент (в секцию 2 — добавляется в конец body)
# --------------------------------------------------------------------------
# Контент читается из content.yaml (декларативный манифест) — «повторная
# перегенерация» как у manual-kit: правки делаются в YAML, а не в коде.
# --------------------------------------------------------------------------

def render_item(item):
    """Отрисовывает один элемент манифеста (1 элемент = 1 блок контента)."""
    for key, val in item.items():
        if key == 'front_heading':          # «ИСТОРИЯ ИСПРАВЛЕНИЙ» / «ПЕРЕЧЕНЬ СОКРАЩЕНИЙ»
            p = doc.add_paragraph()
            set_page_break_before(p)
            run_xml(p, val, font="Tahoma", size=24, bold=True, caps=True)
        elif key == 'h1':
            if isinstance(val, str):
                h1(val)
            else:
                h1(val.get('text'), page_break=val.get('page_break', True),
                   numbered=val.get('numbered', True), book=val.get('book'))
        elif key == 'h2':
            h2(val)
        elif key == 'h3':
            h3(val)
        elif key == 'body':
            body(val)
        elif key == 'bullet':
            bullet(val)
        elif key == 'step':
            step(val)
        elif key == 'link':                 # отдельный абзац-гиперссылка
            p = doc.add_paragraph()
            hyperlink(p, val['url'], val['text'])
        elif key == 'table':
            table_matrix(val['rows'], widths=val.get('widths'),
                         font_size=val.get('font_size', 18))
        elif key == 'figure':
            figure(val['file'], val['caption'])
        elif key == 'xref':                 # «(см. Рисунок N …)»
            xref_block(val)
        else:
            raise ValueError('неизвестный тип контента в content.yaml: ' + key)

for _item in MANIFEST['content']:
    render_item(_item)

# 5.x Финальный sectPr (копия sectPr второй секции шаблона) в конец body
# --------------------------------------------------------------------------
for el in tail:
    body_el.append(el)

# --------------------------------------------------------------------------
# 6. Сохранение + патчи: numbering (numId 48) и settings (updateFields)
# --------------------------------------------------------------------------
def patch_zip(OUT):
    """Добавляет в word/settings.xml w:updateFields и в word/numbering.xml numId 48."""
    tmp = OUT + ".tmp"
    with zipfile.ZipFile(OUT, 'r') as zin, zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED) as zout:
        for item in zin.namelist():
            data = zin.read(item)
            if item == 'word/settings.xml':
                s = data.decode('utf-8')
                if 'updateFields' not in s:
                    s = s.replace('</w:settings>', '<w:updateFields w:val="true"/></w:settings>')
                data = s.encode('utf-8')
            zout.writestr(item, data)
    os.replace(tmp, OUT)

doc.save(OUT)
patch_zip(OUT)

# --------------------------------------------------------------------------
# 7. Авто-обновление полей и оглавления через LibreOffice (UNO).
#    Поле TOC, номера рисунков (SEQ) и перекрёстные ссылки (REF) оказываются
#    уже заполненными — в Word остаётся только Ctrl+A -> F9 для пересчёта.
#    (наработка из OpenCode_workspase/.build/update_toc.py)
# --------------------------------------------------------------------------
if CONFIG.get('update_fields', True):
    import subprocess
    lo_script = os.path.join(ROOT, "_lo_update_toc.py")
    lo_tmp = os.path.join(os.path.dirname(OUT), 'updated.docx')
    if os.path.exists(lo_tmp):
        os.remove(lo_tmp)
    r = subprocess.run(
        [CONFIG.get('lo_python') or sys.executable, lo_script, OUT, lo_tmp],
        cwd=ROOT, timeout=180,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        env={**os.environ, **({'PM_TOOLKIT_SOFFICE': CONFIG['soffice']} if CONFIG.get('soffice') else {})},
    )
    print(r.stdout.decode('utf-8', 'replace').strip())
    if r.returncode == 0 and os.path.exists(lo_tmp):
        # LibreOffice пересохранил docx — возвращаем наши патчи settings/numbering
        os.replace(lo_tmp, OUT)
        patch_zip(OUT)
    else:
        raise RuntimeError('не удалось обновить оглавление и поля LibreOffice')

print("OK ->", OUT)
