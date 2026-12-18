import { Button, Group, Stack } from '@mantine/core';
import { openCount, Props } from './project';
import { rub, schedule } from './offer';

export function Overview({ p, go }: Props) {
  const latest = p.versions.at(-1);
  const material = p.sources.at(-1);
  return <Stack gap="xl" className="overview">
    <section className="next-action">
      <small>Следующий шаг</small>
      <h2>{!p.sources.length ? 'Добавьте обращение клиента' : latest ? 'Смета готова к обсуждению' : 'Подготовьте предварительную смету'}</h2>
      <p>{!p.sources.length ? 'Начните с письма, брифа или файла.' : latest ? 'Скачайте предложение или уточните оценку перед отправкой клиенту.' : 'Составьте список работ и укажите часы. Уточнить требования и сроки можно по ходу работы.'}</p>
      <Button onClick={() => go(p.sources.length ? 'Смета' : 'Входные данные')}>
        {!p.sources.length ? 'Добавить материал' : latest ? 'Открыть смету и КП' : 'Подготовить смету'}
      </Button>
    </section>
    <div className="overview-grid">
      <section>
        <Group justify="space-between"><h2>Материалы · {p.sources.length}</h2><Button variant="subtle" onClick={() => go('Документы')}>Все материалы</Button></Group>
        {material ? <><b>{material.title}</b><p className="overview-excerpt">{material.text || material.fileName || 'Файл добавлен в проект'}</p></> : <p>Материалы ещё не добавлены.</p>}
      </section>
      <section>
        <h2>Требует внимания</h2>
        <p>{openCount(p) ? `Открытых вопросов: ${openCount(p)}` : 'Открытых вопросов пока нет.'}</p>
        {latest && <p>Смета № {p.versions.length}: {rub(latest.amountWithVat ?? latest.amount)} · {schedule(latest)}{latest.approvedAt ? ' · согласована' : ' · ожидает согласования'}</p>}
        <Button variant="default" onClick={() => go('Вопросы')}>Вопросы клиенту</Button>
      </section>
    </div>
    <section className="overview-secondary">
      <h2>Исследование и документация</h2>
      <Group><Button variant="default" onClick={() => go('Доска')}>Доска этапов</Button><Button variant="subtle" onClick={() => go('Рабочий день')}>Рабочий день</Button><Button variant="subtle" onClick={() => go('Инструменты')}>Все инструменты</Button></Group>
    </section>
  </Stack>;
}
