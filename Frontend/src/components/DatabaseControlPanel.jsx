import { useCallback, useEffect, useState } from 'react'
import {
  ChevronLeft,
  ChevronRight,
  Database,
  Download,
  Pencil,
  Play,
  Plus,
  RefreshCw,
  Search,
  Terminal,
  Trash2,
  X,
} from 'lucide-react'
import api, { getErrorMessage } from '../services/api'

function formatCellValue(value) {
  if (value === null || value === undefined) return 'NULL'
  if (typeof value === 'boolean') return value ? 'true' : 'false'
  if (typeof value === 'object') return JSON.stringify(value)
  const str = String(value)
  return str.length > 80 ? `${str.slice(0, 77)}…` : str
}

function RowEditorModal({ mode, columns, initialValues, onClose, onSubmit, saving, error }) {
  const [formValues, setFormValues] = useState(() => {
    const next = {}
    for (const col of columns) {
      if (col.primary_key && mode === 'create') continue
      const raw = initialValues?.[col.name]
      if (raw === null || raw === undefined) next[col.name] = ''
      else if (typeof raw === 'object') next[col.name] = JSON.stringify(raw, null, 2)
      else next[col.name] = String(raw)
    }
    return next
  })

  function handleSubmit(event) {
    event.preventDefault()
    onSubmit(formValues)
  }

  return (
    <div className="db-modal-backdrop" role="dialog" aria-modal="true" aria-label={mode === 'create' ? 'Insert row' : 'Edit row'}>
      <form className="db-modal" onSubmit={handleSubmit}>
        <div className="db-modal-head">
          <div>
            <span className="eyebrow">DATABASE CONTROL</span>
            <h3>{mode === 'create' ? 'Insert new row' : 'Edit row'}</h3>
          </div>
          <button type="button" className="icon-button" onClick={onClose} aria-label="Close">
            <X size={16} />
          </button>
        </div>

        {error && <div className="page-alert" role="alert">{error}</div>}

        <div className="db-modal-fields">
          {columns
            .filter((col) => !(col.primary_key && mode === 'create'))
            .map((col) => (
              <label key={col.name}>
                <span>
                  <strong>{col.name}</strong>
                  <small>{col.type}{col.nullable ? ' · nullable' : ''}{col.primary_key ? ' · PK' : ''}</small>
                </span>
                <input
                  value={formValues[col.name] ?? ''}
                  disabled={col.primary_key}
                  placeholder={col.sensitive ? 'Leave unchanged or enter new value' : col.nullable ? 'NULL' : ''}
                  onChange={(event) =>
                    setFormValues((current) => ({ ...current, [col.name]: event.target.value }))
                  }
                />
              </label>
            ))}
        </div>

        <div className="db-modal-actions">
          <button type="button" className="button button-secondary" onClick={onClose}>Cancel</button>
          <button className="button button-primary" disabled={saving}>
            {saving ? 'Saving…' : mode === 'create' ? 'Insert row' : 'Save changes'}
          </button>
        </div>
      </form>
    </div>
  )
}

export default function DatabaseControlPanel({ onNotify }) {
  const [mode, setMode] = useState('explorer')
  const [tables, setTables] = useState([])
  const [selectedTable, setSelectedTable] = useState('')
  const [tableData, setTableData] = useState(null)
  const [search, setSearch] = useState('')
  const [offset, setOffset] = useState(0)
  const [orderBy, setOrderBy] = useState(null)
  const [orderDir, setOrderDir] = useState('desc')
  const [loadingTables, setLoadingTables] = useState(true)
  const [loadingRows, setLoadingRows] = useState(false)
  const [confirmDeleteId, setConfirmDeleteId] = useState(null)
  const [modalState, setModalState] = useState(null)
  const [modalSaving, setModalSaving] = useState(false)
  const [modalError, setModalError] = useState('')
  const [sqlText, setSqlText] = useState('SELECT id, name, account_status, subscription_plan, subscription_status FROM businesses ORDER BY id DESC LIMIT 20')
  const [sqlResult, setSqlResult] = useState(null)
  const [sqlRunning, setSqlRunning] = useState(false)
  const [error, setError] = useState('')

  const limit = 25

  const loadTables = useCallback(async () => {
    setLoadingTables(true)
    try {
      const { data } = await api.get('/platform-admin/db/tables')
      setTables(data)
      setSelectedTable((current) =>
        current && data.some((t) => t.name === current) ? current : data[0]?.name || '',
      )
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    } finally {
      setLoadingTables(false)
    }
  }, [])

  const loadRows = useCallback(async () => {
    if (!selectedTable) return
    setLoadingRows(true)
    setError('')
    try {
      const { data } = await api.get(`/platform-admin/db/tables/${selectedTable}`, {
        params: {
          search: search.trim() || undefined,
          order_by: orderBy || undefined,
          order_dir: orderDir,
          limit,
          offset,
        },
      })
      setTableData(data)
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    } finally {
      setLoadingRows(false)
    }
  }, [selectedTable, search, orderBy, orderDir, offset])

  // Load table list on mount.
  // oxlint-disable-next-line react/set-state-in-effect
  useEffect(() => { loadTables() }, [loadTables])
  useEffect(() => {
    // oxlint-disable-next-line react/set-state-in-effect
    loadRows()
  }, [loadRows])

  function selectTable(name) {
    setSelectedTable(name)
    setOffset(0)
    setOrderBy(null)
    setOrderDir('desc')
    setConfirmDeleteId(null)
  }

  function toggleSort(columnName) {
    if (orderBy === columnName) {
      setOrderDir((d) => (d === 'desc' ? 'asc' : 'desc'))
    } else {
      setOrderBy(columnName)
      setOrderDir('desc')
    }
    setOffset(0)
  }

  async function submitModal(values) {
    if (!modalState) return
    setModalSaving(true)
    setModalError('')
    try {
      if (modalState.mode === 'create') {
        await api.post(`/platform-admin/db/tables/${selectedTable}/rows`, { values })
        onNotify?.(`Inserted row into ${selectedTable}.`)
      } else {
        const pk = tableData.primary_key
        const rowId = modalState.row[pk]
        await api.patch(`/platform-admin/db/tables/${selectedTable}/rows/${rowId}`, { values })
        onNotify?.(`Updated row #${rowId} in ${selectedTable}.`)
      }
      setModalState(null)
      await Promise.all([loadRows(), loadTables()])
    } catch (requestError) {
      setModalError(getErrorMessage(requestError))
    } finally {
      setModalSaving(false)
    }
  }

  async function deleteRow(rowId) {
    setError('')
    try {
      await api.delete(`/platform-admin/db/tables/${selectedTable}/rows/${rowId}`)
      setConfirmDeleteId(null)
      onNotify?.(`Deleted row #${rowId} from ${selectedTable}.`)
      await Promise.all([loadRows(), loadTables()])
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    }
  }

  async function exportTable(format) {
    if (!selectedTable) return
    try {
      const response = await api.get(`/platform-admin/db/tables/${selectedTable}/export`, {
        params: { format },
        responseType: 'blob',
      })
      const url = window.URL.createObjectURL(new Blob([response.data]))
      const link = document.createElement('a')
      link.href = url
      link.setAttribute('download', `${selectedTable}.${format}`)
      document.body.appendChild(link)
      link.click()
      link.remove()
      window.URL.revokeObjectURL(url)
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    }
  }

  async function runQuery(event) {
    event.preventDefault()
    setSqlRunning(true)
    setError('')
    try {
      const { data } = await api.post('/platform-admin/db/query', { sql: sqlText })
      setSqlResult(data)
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    } finally {
      setSqlRunning(false)
    }
  }

  return (
    <section className="platform-panel db-control-panel">
      <div className="platform-panel-heading">
        <div>
          <h2>Database control</h2>
          <p>Inspect tables, edit or delete records, export data, and run read-only SQL queries.</p>
        </div>
        <div className="db-mode-tabs" role="tablist">
          <button
            type="button"
            role="tab"
            aria-selected={mode === 'explorer'}
            className={`platform-chip ${mode === 'explorer' ? 'is-active' : ''}`}
            onClick={() => setMode('explorer')}
          >
            <Database size={12} /> Table Explorer
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={mode === 'sql'}
            className={`platform-chip ${mode === 'sql' ? 'is-active' : ''}`}
            onClick={() => setMode('sql')}
          >
            <Terminal size={12} /> SQL Inspector
          </button>
        </div>
      </div>

      {error && <div className="page-alert" role="alert">{error}</div>}

      {mode === 'explorer' ? (
        <div className="db-explorer-grid">
          <div className="db-table-list">
            <div className="db-table-list-head">
              <span>Tables ({tables.length})</span>
              <button type="button" className="icon-button" onClick={loadTables} title="Refresh tables">
                <RefreshCw size={13} />
              </button>
            </div>
            {loadingTables ? (
              <div className="crm-muted">Loading tables…</div>
            ) : (
              tables.map((t) => (
                <button
                  type="button"
                  key={t.name}
                  className={`db-table-btn ${selectedTable === t.name ? 'is-active' : ''}`}
                  onClick={() => selectTable(t.name)}
                >
                  <span>{t.name}</span>
                  <small>{t.row_count}</small>
                </button>
              ))
            )}
          </div>

          <div className="db-table-viewer">
            <div className="db-viewer-toolbar">
              <div className="platform-search-input-wrap">
                <Search size={13} className="platform-search-icon" />
                <input
                  aria-label="Search table rows"
                  placeholder={`Search ${selectedTable || 'table'}…`}
                  value={search}
                  onChange={(event) => {
                    setSearch(event.target.value)
                    setOffset(0)
                  }}
                />
                {search && (
                  <button
                    type="button"
                    className="platform-search-clear"
                    onClick={() => { setSearch(''); setOffset(0) }}
                    aria-label="Clear search"
                  >
                    <X size={12} />
                  </button>
                )}
              </div>
              <div className="db-viewer-actions">
                <button
                  type="button"
                  className="button button-secondary button-small"
                  onClick={() => exportTable('csv')}
                  disabled={!selectedTable}
                >
                  <Download size={13} /> CSV
                </button>
                <button
                  type="button"
                  className="button button-secondary button-small"
                  onClick={() => exportTable('json')}
                  disabled={!selectedTable}
                >
                  <Download size={13} /> JSON
                </button>
                <button
                  type="button"
                  className="button button-primary button-small"
                  disabled={!tableData}
                  onClick={() => {
                    setModalError('')
                    setModalState({ mode: 'create', row: null })
                  }}
                >
                  <Plus size={13} /> Insert row
                </button>
              </div>
            </div>

            {loadingRows ? (
              <div className="page-loading">Loading rows…</div>
            ) : tableData?.rows?.length ? (
              <>
                <div className="table-scroll db-table-scroll">
                  <table className="data-table db-data-table">
                    <thead>
                      <tr>
                        <th>Actions</th>
                        {tableData.columns.map((col) => (
                          <th key={col.name}>
                            <button
                              type="button"
                              className="db-sort-btn"
                              onClick={() => toggleSort(col.name)}
                            >
                              {col.name}
                              {orderBy === col.name ? (orderDir === 'desc' ? ' ↓' : ' ↑') : ''}
                            </button>
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {tableData.rows.map((row) => {
                        const pkVal = row[tableData.primary_key]
                        return (
                          <tr key={pkVal}>
                            <td className="db-row-actions-cell">
                              {confirmDeleteId === pkVal ? (
                                <span className="platform-inline-confirm">
                                  <button
                                    type="button"
                                    className="button button-small platform-danger-btn"
                                    onClick={() => deleteRow(pkVal)}
                                  >
                                    Confirm
                                  </button>
                                  <button
                                    type="button"
                                    className="button button-secondary button-small"
                                    onClick={() => setConfirmDeleteId(null)}
                                  >
                                    Cancel
                                  </button>
                                </span>
                              ) : (
                                <span className="db-row-icon-actions">
                                  <button
                                    type="button"
                                    className="icon-button"
                                    title="Edit row"
                                    onClick={() => {
                                      setModalError('')
                                      setModalState({ mode: 'edit', row })
                                    }}
                                  >
                                    <Pencil size={13} />
                                  </button>
                                  <button
                                    type="button"
                                    className="icon-button danger-icon-btn"
                                    title="Delete row"
                                    onClick={() => setConfirmDeleteId(pkVal)}
                                  >
                                    <Trash2 size={13} />
                                  </button>
                                </span>
                              )}
                            </td>
                            {tableData.columns.map((col) => (
                              <td
                                key={col.name}
                                className={row[col.name] === null ? 'db-null-cell' : ''}
                                title={row[col.name] === null ? 'NULL' : String(row[col.name])}
                              >
                                {formatCellValue(row[col.name])}
                              </td>
                            ))}
                          </tr>
                        )
                      })}
                    </tbody>
                  </table>
                </div>
                <div className="db-pagination">
                  <span>
                    Showing {offset + 1}–{Math.min(offset + limit, tableData.total)} of {tableData.total}
                  </span>
                  <div className="db-pagination-btns">
                    <button
                      type="button"
                      className="button button-secondary button-small"
                      disabled={offset === 0}
                      onClick={() => setOffset((o) => Math.max(0, o - limit))}
                    >
                      <ChevronLeft size={14} /> Prev
                    </button>
                    <button
                      type="button"
                      className="button button-secondary button-small"
                      disabled={offset + limit >= tableData.total}
                      onClick={() => setOffset((o) => o + limit)}
                    >
                      Next <ChevronRight size={14} />
                    </button>
                  </div>
                </div>
              </>
            ) : (
              <div className="empty-state">
                <strong>No rows found</strong>
                <p>This table has no matching records.</p>
              </div>
            )}
          </div>
        </div>
      ) : (
        <div className="db-sql-console">
          <div className="db-sql-presets">
            <button
              type="button"
              className="platform-chip"
              onClick={() => setSqlText('SELECT id, name, account_status, subscription_plan, subscription_status FROM businesses ORDER BY id DESC LIMIT 20')}
            >
              Businesses
            </button>
            <button
              type="button"
              className="platform-chip"
              onClick={() => setSqlText('SELECT status, count(*) AS total FROM appointments GROUP BY status')}
            >
              Appointment counts
            </button>
            <button
              type="button"
              className="platform-chip"
              onClick={() => setSqlText('SELECT id, business_id, plan, interval, amount_inr, status, created_at FROM payment_transactions ORDER BY id DESC LIMIT 20')}
            >
              Recent payments
            </button>
          </div>
          <form className="db-sql-form" onSubmit={runQuery}>
            <textarea
              className="code-input"
              rows={4}
              value={sqlText}
              onChange={(event) => setSqlText(event.target.value)}
              spellCheck="false"
            />
            <div className="db-sql-actions">
              <small>Read-only SELECT / WITH / EXPLAIN queries (capped at 200 rows). Sensitive columns are redacted.</small>
              <button className="button button-primary button-small" disabled={sqlRunning}>
                <Play size={13} /> {sqlRunning ? 'Running…' : 'Run query'}
              </button>
            </div>
          </form>
          {sqlResult && (
            <div className="db-sql-results">
              <div className="db-sql-meta">
                <span>{sqlResult.row_count} row(s){sqlResult.truncated ? ' (truncated at 200)' : ''}</span>
                <span>{sqlResult.duration_ms} ms</span>
              </div>
              {sqlResult.rows.length ? (
                <div className="table-scroll db-table-scroll">
                  <table className="data-table db-data-table">
                    <thead>
                      <tr>
                        {sqlResult.columns.map((col) => <th key={col}>{col}</th>)}
                      </tr>
                    </thead>
                    <tbody>
                      {sqlResult.rows.map((row, idx) => (
                        <tr key={idx}>
                          {sqlResult.columns.map((col) => (
                            <td key={col} className={row[col] === null ? 'db-null-cell' : ''}>
                              {formatCellValue(row[col])}
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <div className="empty-inline">Query returned 0 rows.</div>
              )}
            </div>
          )}
        </div>
      )}

      {modalState && tableData && (
        <RowEditorModal
          mode={modalState.mode}
          columns={tableData.columns}
          initialValues={modalState.row}
          onClose={() => setModalState(null)}
          onSubmit={submitModal}
          saving={modalSaving}
          error={modalError}
        />
      )}
    </section>
  )
}
