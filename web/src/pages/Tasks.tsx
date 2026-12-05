import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { TaskList } from '../components/TaskList'
import { Card, ErrorBox, Loading, PageHead } from '../components/ui'
import { api } from '../lib/api'
import type { Task } from '../lib/types'

export default function Tasks() {
  const { t } = useTranslation()
  const q = useQuery({ queryKey: ['tasks'], queryFn: () => api.get<Task[]>('/v1/tasks') })
  return (
    <>
      <PageHead title={t('tasks.title')} lead={t('tasks.lead')} />
      <Card>
        {q.isLoading ? <Loading /> : q.error ? <ErrorBox error={q.error} /> : <TaskList tasks={q.data!} />}
      </Card>
    </>
  )
}
