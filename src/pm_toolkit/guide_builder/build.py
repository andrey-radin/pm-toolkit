# <anchor7 module="pm_toolkit.guide_builder.build" layer="application" domain="workspace" classifiers="LAYER-APPLICATION, DOMAIN-WORKSPACE" summary="???????? ??????????? ? ????????? ???????? ? ????????? DOCX ?????? ????? ????????.">
#   <invariant id="INV-GUIDE-BUILD-001" requirement="REQ-CLOSEOUT-001" checks="EXP-CLOSEOUT-001" accepts="release_lock,build_guide,main" proof="manual">EXP-CLOSEOUT-001 ?????? ?????????? ?????????? ???????, ??????? ????????? ? ?? ???????? ??????? DOCX ??? ??????.</invariant>
# </anchor7>
"""Сборка руководства; build_guide() — поддерживаемый интерфейс для интеграции."""
import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import yaml

from release import digest, inspect_docx, source_digest, write_receipt

ROOT = Path(__file__).resolve().parent


@contextmanager
def release_lock(path):
    with path.open('x'):
        pass
    try:
        yield
    finally:
        path.unlink()


def build_guide(content, template, screens, output, *, update_fields=True, lo_python=None,
                soffice=None):
    """Возвращает абсолютный Path. При ошибке бросает исключение, старый выпуск сохраняет.

    Один output — одно задание; разные output можно собирать параллельно.
    update_fields=False публикует черновик, который verify отклонит до заполнения TOC.
    """
    content, template, screens, output = map(lambda p: Path(p).resolve(),
                                             (content, template, screens, output))
    output.parent.mkdir(parents=True, exist_ok=True)
    lock = Path(str(output) + '.lock')
    # Не позволяем двум заданиям менять один выпуск и его запись результата.
    with release_lock(lock):
        try:
            write_receipt(output, {'status': 'building'})
            manifest = yaml.safe_load(content.read_text(encoding='utf-8'))
            before = source_digest(content, screens, template, manifest)
            count = sum('figure' in item for item in manifest['content'])
            if any(type(n) is not int or not 1 <= n <= count
                   for item in manifest['content'] for n in item.get('xref', [])):
                raise ValueError('xref ссылается на несуществующий рисунок')
            with tempfile.TemporaryDirectory(prefix='.guide-', dir=output.parent) as temporary:
                candidate = Path(temporary) / 'candidate.docx'
                config = dict(content=str(content), template=str(template), screens=str(screens),
                              output=str(candidate), update_fields=update_fields,
                              lo_python=str(lo_python) if lo_python else None,
                              soffice=str(soffice) if soffice else None)
                result = subprocess.run([sys.executable, str(ROOT / '_render_guide.py'),
                                         json.dumps(config, ensure_ascii=False)],
                                        capture_output=True, text=True, encoding='utf-8',
                                        errors='replace', timeout=240,
                                        env={**os.environ, 'PYTHONIOENCODING': 'utf-8'})
                if result.returncode:
                    raise RuntimeError(result.stdout + result.stderr)
                if update_fields:
                    errors = inspect_docx(candidate, manifest, screens)
                    if errors:
                        raise ValueError('; '.join(errors))
                if source_digest(content, screens, template, manifest) != before:
                    raise RuntimeError('исходники изменились во время сборки; повторите выпуск')
                receipt = dict(status='ready' if update_fields else 'draft',
                               source_sha256=before, docx_sha256=digest(candidate))
                candidate.replace(output)
                write_receipt(output, receipt)
            return output
        except Exception as exc:
            write_receipt(output, {'status': 'failed', 'error': str(exc)})
            raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--content', required=True)
    parser.add_argument('--template', required=True)
    parser.add_argument('--screens', required=True)
    parser.add_argument('--output', required=True)
    parser.add_argument('--lo-python', help='Python с модулем uno')
    parser.add_argument('--skip-fields', action='store_true', help='собрать только черновик')
    args = parser.parse_args()
    try:
        output = build_guide(args.content, args.template, args.screens, args.output,
                             update_fields=not args.skip_fields, lo_python=args.lo_python)
    except Exception as exc:
        print('ОШИБКА:', exc, file=sys.stderr)
        return 1
    print(('ЧЕРНОВИК ->' if args.skip_fields else 'OK ->'), output)
    return 0


if __name__ == '__main__':
    sys.exit(main())
