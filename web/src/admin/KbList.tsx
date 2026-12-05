/**
 * Baza wiedzy w panelu zespołu: lista artykułów i zakładanie nowego (api/app/platform_kb.py, docs/KB-CMS.md).
 * Status mówi, co widać na vaglio.one; „Zmiany czekają” to wersja robocza różna od opublikowanej.
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { KB_GROUP_LABEL, KB_STATUS, fmtDateTime, kbErrorText, papi, type KbFull, type KbListRow } from './api'
import './kb.css'

export default function KbList() {
  const q = useQuery({ queryKey: ['p-kb'], queryFn: () => papi.get<KbListRow[]>('/kb/articles') })
  const client = useQueryClient()
  const navigate = useNavigate()
  const [group, setGroup] = useState<KbListRow['group']>('start')
  const create = useMutation({
    mutationFn: () => papi.post<KbFull>('/kb/articles', { group }),
    onSuccess: (a) => { client.invalidateQueries({ queryKey: ['p-kb'] }); navigate(`/kb/${a.id}`) },
  })
  return (
    <>
      <div className="page-head row between" style={{ alignItems: 'flex-end', gap: 16, flexWrap: 'wrap' }}>
        <div>
          <h1>Baza wiedzy</h1>
          <p className="lead">Poradniki na vaglio.one w PL i EN. Zapis zmienia tylko wersję roboczą; stronę zmienia „Opublikuj”.
            Po publikacji vaglio.one odświeża się automatycznie w ciągu ok. 10 minut.</p>
        </div>
        <form className="row" style={{ gap: 8 }} onSubmit={(e) => { e.preventDefault(); create.mutate() }}>
          <label className="sr-only" htmlFor="kb-new-group">Grupa nowego artykułu</label>
          <select id="kb-new-group" value={group} onChange={(e) => setGroup(e.target.value as KbListRow['group'])} style={{ width: 'auto' }}>
            {Object.entries(KB_GROUP_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
          <button className="btn" type="submit" disabled={create.isPending}>Nowy artykuł</button>
        </form>
      </div>
      {create.error && <div className="notice fail" role="alert">{kbErrorText(create.error)}</div>}
      <section className="card">
        <div className="card-head"><h2>Artykuły ({q.data?.length ?? 0})</h2></div>
        {q.isLoading && <p className="muted">Wczytywanie…</p>}
        {q.error && <div className="notice fail" role="alert">{kbErrorText(q.error)}</div>}
        {q.data && (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Artykuł</th><th>Grupa</th><th>Status</th><th>Adresy</th><th>Ostatnia zmiana</th></tr></thead>
              <tbody>
                {q.data.map((a) => {
                  const st = KB_STATUS[a.status]
                  return (
                    <tr key={a.id}>
                      <td>
                        <Link to={`/kb/${a.id}`}><strong>{a.draft.pl.h1 || a.draft.en.h1 || '(bez tytułu)'}</strong></Link>
                        <div className="muted small">{a.draft.en.h1 || '(brak tytułu EN)'}</div>
                      </td>
                      <td className="small">{KB_GROUP_LABEL[a.group]}<div className="muted">pozycja {a.position}</div></td>
                      <td>
                        <span className={`badge ${st.tone}`}>{st.label}</span>
                        {a.changed && <div><span className="badge warn kb-badge-gap">Zmiany czekają na publikację</span></div>}
                      </td>
                      <td className="small mono">
                        {a.published ? <>/{a.published.pl.slug}<br />/{a.published.en.slug}</> : <span className="muted">jeszcze nieopublikowany</span>}
                      </td>
                      <td className="small">{fmtDateTime(a.updated_at)}<div className="muted">{a.updated_by}</div></td>
                    </tr>
                  )
                })}
                {q.data.length === 0 && <tr><td colSpan={5} className="muted">Brak artykułów.</td></tr>}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  )
}
