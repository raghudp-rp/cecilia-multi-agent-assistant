// React state controls the prototype interface until the existing FastAPI service is connected.
import { useMemo, useState } from 'react'
import './App.css'

// Keep this list empty for a genuine new-session welcome state.
// Questions are added to this in-memory list when the user submits the prototype form.
const initialHistory = []

// Temporary CSS illustration reserves the approved boardroom artwork area.
// A final animated GIF can replace this component without changing the page structure.
function BoardroomIllustration() {
  const people = ['one', 'two', 'three', 'four', 'five']

  return (
    <div className="boardroom-art" role="img" aria-label="Illustrated executive boardroom">
      <div className="art-window" />
      <div className="art-wall-line" />
      <div className="art-people">
        {people.map((person) => (
          <div className={`person person-${person}`} key={person}>
            <i />
            <b />
          </div>
        ))}
      </div>
      <div className="conference-table">
        <div className="table-highlight" />
        <div className="table-leg" />
      </div>
      <div className="table-base" />
      <div className="art-caption">EXECUTIVE BOARDROOM</div>
    </div>
  )
}

// The dashboard continues to display its available values while Frost only changes visibility.
// This prototype uses placeholders until the observability API is integrated.
function MiniDashboard({ frost, onFrostChange }) {
  const metrics = [
    ['Model / Provider', 'Awaiting request'],
    ['Tokens', '—'],
    ['Latency', '—'],
    ['Subtotal', '₹ —'],
    ['Total', '₹ —'],
  ]

  return (
    <aside className="mini-dashboard" aria-label="Live activity dashboard">
      <div className="dashboard-heading-row">
        <div className="panel-heading"><span className="live-dot" /> LIVE ACTIVITY</div>
        <label className="frost-control">
          <span>Frost</span>
          <input
            type="checkbox"
            role="switch"
            checked={frost}
            onChange={(event) => onFrostChange(event.target.checked)}
            aria-label="Toggle dashboard frost"
          />
          <span className="switch-track" aria-hidden="true"><span /></span>
        </label>
      </div>

      {/* Only this values region is blurred; the Frost control remains clear and usable. */}
      <div className={`dashboard-values ${frost ? 'is-frosted' : ''}`} aria-live="polite">
        {metrics.map(([label, value], index) => (
          <div className={`metric-row ${index === 3 ? 'metric-break' : ''}`} key={label}>
            <span>{label}</span>
            <strong>{value}</strong>
          </div>
        ))}
        <div className="dashboard-foot">Usage metrics will populate from Cecilia's observability data.</div>
      </div>
    </aside>
  )
}

// Main page shell. The submit handler remains local until the FastAPI integration phase.
function App() {
  const [question, setQuestion] = useState('')
  const [history, setHistory] = useState(initialHistory)
  const [activeId, setActiveId] = useState(null)
  const [historyOpen, setHistoryOpen] = useState(false)
  const [expanded, setExpanded] = useState(false)
  // Frost is a user preference and deliberately does not reset after question submission.
  const [frost, setFrost] = useState(true)

  const activeItem = useMemo(
    () => history.find((item) => item.id === activeId) ?? null,
    [history, activeId],
  )

  // Prototype-only submission: the next phase will replace this with POST /chat.
  function submitQuestion(event) {
    event.preventDefault()
    const trimmedQuestion = question.trim()
    if (!trimmedQuestion) return

    // This ID is sufficient for the current in-memory demonstration only.
    const newItem = {
      id: Date.now(),
      question: trimmedQuestion,
      answer: 'Your question has been added to this prototype session. The existing Cecilia backend will be connected in the next phase.',
    }

    setHistory((items) => [newItem, ...items])
    setActiveId(newItem.id)
    setHistoryOpen(false)
    setQuestion('')
  }

  function selectHistoryItem(itemId) {
    setActiveId(itemId)
    setHistoryOpen(false)
  }

  return (
    <main className={`app-shell ${expanded ? 'is-expanded' : ''}`}>
      <header className="topbar">
        <div className="brand-lockup">
          <span className="brand-mark">RF</span>
          <span>RainForest <small>RF</small></span>
        </div>
        <div className="topbar-center">
          <span className="topbar-kicker">INTELLIGENCE AT THE TABLE</span>
          <strong>Executive Command Centre</strong>
        </div>
        <div className="cecilia-brand">
          <span className="cecilia-orbit">C</span>
          <span>cecilia<small>Multi-agent intelligence</small></span>
        </div>
      </header>

      <section className="workspace">
        {/* Desktop order is prompt, projection, dashboard. CSS reorders the mobile view. */}
        {!expanded && (
          <aside className="assistant-column">
            <div className="assistant-heading">
              <div className="assistant-avatar">C</div>
              <div><strong>Ask Cecilia</strong><small>Your executive assistant</small></div>
              <span className="online-indicator" />
            </div>
            <div className="assistant-intro">Good to have you here. What would you like the team to look into?</div>
            <form className="prompt-box" onSubmit={submitQuestion}>
              <textarea
                value={question}
                onChange={(event) => setQuestion(event.target.value)}
                placeholder="Ask Cecilia anything..."
                rows={4}
                aria-label="Ask Cecilia a question"
              />
              <div className="prompt-actions">
                <span>Enter to send</span>
                <button type="submit" disabled={!question.trim()}>Send <span>↗</span></button>
              </div>
            </form>
            <div className="quick-hint"><span>✦</span> Cecilia coordinates the right specialist for each request.</div>
            <div className="side-actions">
              <button type="button" onClick={() => window.alert('Execution Logs will be connected in a later phase.')}>☷ <span>Logs</span></button>
              <button type="button" onClick={() => window.alert('PDF and DOCX upload will be connected in a later phase.')}>＋ <span>Upload Doc</span></button>
            </div>
            <div className="specialist-list">
              <div className="specialist-heading">YOUR SPECIALIST TEAM</div>
              <div><i className="specialist-dot sales" /> Sally <span>Sales</span></div>
              <div><i className="specialist-dot finance" /> Lakshmi <span>Finance</span></div>
              <div><i className="specialist-dot support" /> Carol <span>Customer Support</span></div>
            </div>
          </aside>
        )}

        <section className="stage">
          <div className="stage-label"><span /> CECILIA LIVE SESSION <span className="stage-rule" /></div>
          <div className="projection-frame">
            <div className="projection-top">
              <span>PROJECTION BOARD</span>
              <span className="screen-status"><i /> {activeItem ? 'SESSION ACTIVE' : 'READY'}</span>
            </div>

            <div className="projection-content">
              {/* History is shown on desktop when expanded by the user. On mobile it opens from the bubble. */}
              {history.length > 0 && historyOpen && (
                <aside className="history-panel" aria-label="Session history">
                  <div className="history-title">
                    SESSION HISTORY
                    <button type="button" onClick={() => setHistoryOpen(false)} aria-label="Close history">×</button>
                  </div>
                  {history.map((item) => (
                    <button
                      type="button"
                      key={item.id}
                      className={`history-item ${item.id === activeId ? 'active' : ''}`}
                      onClick={() => selectHistoryItem(item.id)}
                    >
                      {item.question}
                    </button>
                  ))}
                </aside>
              )}

              <article className="answer-area">
                {history.length > 0 && !historyOpen && (
                  <button className="history-reopen" type="button" onClick={() => setHistoryOpen(true)}>
                    ‹ History
                  </button>
                )}
                <div className="answer-eyebrow">CECILIA'S RESPONSE</div>
                {activeItem ? (
                  <>
                    <h1>{activeItem.question}</h1>
                    <p>{activeItem.answer}</p>
                    <div className="answer-placeholder" aria-hidden="true">
                      <span className="placeholder-line wide" />
                      <span className="placeholder-line" />
                      <span className="placeholder-line short" />
                    </div>
                  </>
                ) : (
                  <div className="welcome-state">
                    <div className="welcome-mark">C</div>
                    <h1>Welcome to Cecilia</h1>
                    <p>Your executive intelligence team is ready. Ask a question to begin a new session.</p>
                  </div>
                )}

                {/* The history bubble appears only when this session contains previous questions. */}
                {history.length > 0 && !historyOpen && (
                  <button
                    type="button"
                    className="history-bubble"
                    onClick={() => setHistoryOpen(true)}
                    aria-label={`Show ${history.length} previous questions`}
                  >
                    <span className="bubble-count">{history.length}</span>
                    <span className="bubble-label">Previous questions</span>
                  </button>
                )}
              </article>
            </div>

            <div className="projection-bottom">
              <span>RAINFOREST • PRIVATE WORKSPACE</span>
              <button type="button" onClick={() => setExpanded((value) => !value)}>
                {expanded ? '↙ Return to boardroom' : '⛶ Expand projection'}
              </button>
            </div>
          </div>
          {!expanded && <BoardroomIllustration />}
        </section>

        {!expanded && <MiniDashboard frost={frost} onFrostChange={setFrost} />}
      </section>

      <footer className="footer">
        <span>RAINFOREST - RF</span>
        <span>CECILIA • MULTI-AGENT ASSISTANT</span>
        <span>LOCAL DEVELOPMENT PREVIEW</span>
      </footer>
    </main>
  )
}

export default App
