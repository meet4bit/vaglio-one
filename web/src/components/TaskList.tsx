import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'
import { fmtDate } from '../lib/format'
import type { Task } from '../lib/types'
import { Empty, SeverityBadge } from './ui'

function href(task: Task) {
  switch (task.object) {
    case 'validation':
      return `/validations/${task.id}`
    case 'finding':
      return `/validations/${task.id}?tab=findings`
    case 'risk':
      return `/risks/${task.id}`
    case 'exception':
      return `/exceptions/${task.id}`
    case 'incident':
      return `/incidents/${task.id}`
    case 'change':
      return `/changes/${task.id}`
    default:
      return `/systems/${task.id}`
  }
}

export function TaskList({ tasks, limit }: { tasks: Task[]; limit?: number }) {
  const { t } = useTranslation()
  const items = limit ? tasks.slice(0, limit) : tasks
  if (!items.length) return <Empty>{t('tasks.empty')}</Empty>
  return (
    <ul className="stack" style={{ listStyle: 'none', padding: 0, margin: 0 }}>
      {items.map((task, i) => (
        <li key={`${task.kind}-${task.ref}-${i}`} className="row between" style={{ borderBottom: '1px solid var(--color-divider)', paddingBottom: 10 }}>
          <div style={{ minWidth: 0, flex: 1 }}>
            <div className="row" style={{ gap: 8 }}>
              <strong>{t(`task.${task.kind}.title`)}</strong>
              {task.severity && <SeverityBadge value={task.severity} />}
            </div>
            <div className="muted small">
              {task.ref}
              {task.title ? ` · ${task.title}` : ''}
              {task.system ? ` · ${task.system.name}` : ''}
              {task.due ? ` · ${t('tasks.due', { date: fmtDate(task.due) })}` : ''}
            </div>
          </div>
          <Link className="btn secondary small" to={href(task)}>{t(`task.${task.kind}.verb`)}</Link>
        </li>
      ))}
    </ul>
  )
}
