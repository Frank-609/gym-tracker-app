import { useEffect, useMemo, useState } from 'react'
import { motion, AnimatePresence } from 'framer-motion'
import {
  Activity, Bell, CalendarDays, ChevronLeft, ChevronRight, Dumbbell,
  Filter, History, LayoutDashboard, Menu,
  Search, Settings, Trophy, X, Zap, Check, AlertTriangle, RefreshCw,
  ArrowRight, Clock3, TrendingUp, SlidersHorizontal, Play, CheckCircle2
} from 'lucide-react'
import {
  Area, AreaChart, Bar, BarChart, CartesianGrid, Line, LineChart as RechartsLine,
  ResponsiveContainer, Tooltip, XAxis, YAxis
} from 'recharts'
import './App.css'

type Page = 'overview' | 'history' | 'progress' | 'plateau' | 'next' | 'settings'

const navItems: { id: Page; label: string; icon: typeof LayoutDashboard }[] = [
  { id: 'overview', label: 'Overview', icon: LayoutDashboard },
  { id: 'history', label: 'Workout History', icon: History },
  { id: 'progress', label: 'Progress & Records', icon: Trophy },
  { id: 'plateau', label: 'Plateau Detection', icon: Activity },
  { id: 'next', label: 'Next Workout', icon: Dumbbell },
  { id: 'settings', label: 'Settings', icon: Settings },
]
const pagePaths: Record<Page, string> = {
  overview: '/', history: '/history', progress: '/progress', plateau: '/plateau', next: '/next-workout', settings: '/settings',
}
const pageFromPath = (pathname: string): Page =>
  pathname === '/next-session' ? 'next'
    : pathname === '/records' ? 'progress'
      : navItems.find(item => pagePaths[item.id] === pathname)?.id ?? 'overview'
const formatWeight = (weightKg: number, units: 'kg' | 'lb') =>
  `${units === 'lb' ? Math.round(weightKg * 2.20462 * 10) / 10 : weightKg} ${units}`
const formatPrevious = (value: string, units: 'kg' | 'lb') =>
  `${formatWeight(Number.parseFloat(value), units)} × ${value.split('×')[1]?.trim() ?? ''}`

const weekly = [
  { day: 'Mon', sessions: 1 }, { day: 'Tue', sessions: 0 }, { day: 'Wed', sessions: 1 },
  { day: 'Thu', sessions: 1 }, { day: 'Fri', sessions: 0 }, { day: 'Sat', sessions: 1 }, { day: 'Sun', sessions: 0 },
]

const strength = [
  { week: 'Sep 30', bench: 72, squat: 88 }, { week: 'Oct 7', bench: 76, squat: 92 },
  { week: 'Oct 14', bench: 75, squat: 95 }, { week: 'Oct 21', bench: 80, squat: 98 },
  { week: 'Oct 28', bench: 82, squat: 96 }, { week: 'Nov 4', bench: 85, squat: 102 },
]

const exercises = [
  { name: 'Bench Press', weight: 82.5, reps: 8, sets: 4, previous: '80 kg × 8', status: 'stable' },
  { name: 'Lat Pulldown', weight: 70, reps: 10, sets: 3, previous: '70 kg × 10', status: 'progressing' },
  { name: 'Overhead Press', weight: 32, reps: 10, sets: 3, previous: '32 kg × 10', status: 'stable' },
  { name: 'Dumbbell Row', weight: 35, reps: 12, sets: 3, previous: '32.5 kg × 12', status: 'progressing' },
  { name: 'Bicep Curl', weight: 12.5, reps: 10, sets: 3, previous: '12.5 kg × 10', status: 'progressing' },
]
const exerciseNames = ['Bench Press', 'Squat', 'Deadlift', 'Overhead Press', 'Lat Pulldown', 'Dumbbell Row', 'Leg Press', 'Bicep Curl']

const workouts = [
  { name: 'Upper Body A', date: 'Nov 26, 2026', exercises: 5, duration: '48 min', sets: 16, status: 'Completed', preview: 'Bench · Pulldown · Shoulder press', type: 'Upper' },
  { name: 'Lower Body', date: 'Nov 25, 2026', exercises: 6, duration: '52 min', sets: 18, status: 'Completed', preview: 'Squat · Leg press · Extensions', type: 'Lower' },
  { name: 'Upper Body B', date: 'Nov 24, 2026', exercises: 5, duration: '46 min', sets: 15, status: 'Completed', preview: 'Incline press · Rows · Triceps', type: 'Upper' },
]

function Metric({ label, value, detail, icon: Icon, spark, onClick }: {
  label: string; value: string; detail: string; icon: typeof Trophy; spark: number[]; onClick: () => void
}) {
  return (
    <motion.article className="metric-card" whileHover={{ y: -4 }} transition={{ duration: .18 }}>
      <div className="metric-top">
        <span className="metric-icon"><Icon size={18} /></span>
        <button className="icon-button" aria-label={`View ${label}`} title={`View ${label}`} onClick={onClick}><ArrowRight size={16} /></button>
      </div>
      <div className="metric-value">{value}</div>
      <div className="metric-label">{label}</div>
      <div className="metric-detail"><TrendingUp size={13} /> {detail}</div>
      <div className="spark">
        {spark.map((n, i) => <i key={i} style={{ height: `${n}%` }} />)}
      </div>
    </motion.article>
  )
}

function StatusBadge({ status }: { status: string }) {
  const normalized = status.toLowerCase()
  const className = normalized.includes('plateau') || normalized.includes('review') ? 'warning'
    : normalized.includes('stable') || normalized.includes('demo') ? 'blue' : 'success'
  return <span className={`status-badge ${className}`}>{status}</span>
}

function App() {
  const [page, setPage] = useState<Page>(() => pageFromPath(window.location.pathname))
  const [collapsed, setCollapsed] = useState(false)
  const [mobileOpen, setMobileOpen] = useState(false)
  const [period, setPeriod] = useState('3M')
  const [toast, setToast] = useState('')
  const [profileOpen, setProfileOpen] = useState(false)
  const [syncing, setSyncing] = useState(false)
  const [selectedExercise, setSelectedExercise] = useState('Bench Press')
  const [sessionOpen, setSessionOpen] = useState(false)
  const [globalSearch, setGlobalSearch] = useState('')
  const [mobileSearchOpen, setMobileSearchOpen] = useState(false)
  const [syncToken, setSyncToken] = useState('')
  const [units, setUnits] = useState<'kg' | 'lb'>('kg')
  const [chartRange, setChartRange] = useState('3M')

  useEffect(() => {
    if (!toast) return
    const timeout = window.setTimeout(() => setToast(''), 2600)
    return () => window.clearTimeout(timeout)
  }, [toast])
  useEffect(() => {
    const handlePopState = () => setPage(pageFromPath(window.location.pathname))
    window.addEventListener('popstate', handlePopState)
    return () => window.removeEventListener('popstate', handlePopState)
  }, [])

  const dateLabel = useMemo(() => new Intl.DateTimeFormat('en-US', {
    weekday: 'short', month: 'short', day: 'numeric'
  }).format(new Date()), [])

  const notify = (message: string) => setToast(message)
  const navigate = (next: Page) => {
    if (window.location.pathname !== pagePaths[next]) window.history.pushState({ page: next }, '', pagePaths[next])
    setPage(next)
    setMobileOpen(false)
  }
  const sync = async () => {
    setSyncing(true)
    try {
      const body = new URLSearchParams({ token: syncToken })
      const response = await fetch('/sync', {
        method: 'POST',
        headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
        body,
      })
      if (response.status === 303 || response.redirected) notify('Sync request queued for the worker')
      else if (response.status === 403) notify('Sync rejected: enter a valid admin token in Settings')
      else if (!response.ok) notify(`Sync request failed (${response.status})`)
      else if (response.ok) notify('Sync request queued for the worker')
    } catch {
      notify('Could not reach the sync service')
    } finally {
      setSyncing(false)
    }
  }
  const searchResults = globalSearch.trim() ? [
    ...navItems.filter(item => item.label.toLowerCase().includes(globalSearch.toLowerCase())).map(item => ({ label: item.label, page: item.id, exercise: '' })),
    ...exerciseNames.filter(name => name.toLowerCase().includes(globalSearch.toLowerCase())).map(name => ({ label: name, page: 'progress' as Page, exercise: name })),
    ...workouts.filter(item => item.name.toLowerCase().includes(globalSearch.toLowerCase())).map(item => ({ label: item.name, page: 'history' as Page, exercise: '' })),
  ].slice(0, 6) : []
  const selectSearchResult = (result: { label: string; page: Page; exercise: string }) => {
    if (result.exercise) setSelectedExercise(result.exercise)
    navigate(result.page)
    setGlobalSearch('')
    setMobileSearchOpen(false)
  }

  return (
    <div className={`app-shell ${collapsed ? 'sidebar-collapsed' : ''}`}>
      <aside className={`sidebar ${mobileOpen ? 'mobile-open' : ''}`}>
        <div className="brand">
          <div className="brand-mark"><Dumbbell size={21} /></div>
          {!collapsed && <div><b>GYM TRACKER</b><small>Train. Track. Progress.</small></div>}
        </div>
        <button className="sidebar-toggle" onClick={() => setCollapsed(!collapsed)} aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}>
          {collapsed ? <ChevronRight size={17} /> : <ChevronLeft size={17} />}
        </button>
        <nav className="side-nav" aria-label="Main navigation">
          {navItems.map(({ id, label, icon: Icon }) => (
            <button key={id} className={page === id ? 'active' : ''} onClick={() => navigate(id)} title={collapsed ? label : undefined}>
              <Icon size={19} /><span>{label}</span>
            </button>
          ))}
        </nav>
        <button className="sync-widget" onClick={sync} title="Google Sheets → Azure Worker → Gym Tracker">
          <span className={syncing ? 'sync-dot syncing' : 'sync-dot'} />
          {!collapsed && <span><b>{syncing ? 'Requesting sync...' : 'Sync service'}</b><small>Google Sheets → worker</small></span>}
          {!collapsed && <RefreshCw size={14} className={syncing ? 'spin' : ''} />}
        </button>
      </aside>

      {mobileOpen && <button className="mobile-backdrop" aria-label="Close menu" onClick={() => setMobileOpen(false)} />}

      <main className="main">
        <header className="topbar">
          <div className="header-left">
            <button className="mobile-menu" onClick={() => setMobileOpen(true)} aria-label="Open menu"><Menu size={20} /></button>
            <div>
              <span className="eyebrow">GYM TRACKER</span>
              <h1>{navItems.find(item => item.id === page)?.label}</h1>
            </div>
          </div>
          <div className="header-actions">
            <button className="mobile-search-toggle" aria-label={mobileSearchOpen ? 'Close search' : 'Open search'} onClick={() => { setMobileSearchOpen(!mobileSearchOpen); setGlobalSearch('') }}><Search size={17} /></button>
            <div className={`global-search${mobileSearchOpen ? ' mobile-search-open' : ''}`}>
              <label className="search-box"><Search size={16} /><input value={globalSearch} placeholder="Search pages, workouts..." aria-label="Search pages and workouts" onChange={event => setGlobalSearch(event.target.value)} onKeyDown={event => { if (event.key === 'Enter' && searchResults[0]) selectSearchResult(searchResults[0]); if (event.key === 'Escape') { setGlobalSearch(''); setMobileSearchOpen(false) } }} /></label>
              {searchResults.length > 0 && <div className="search-results">{searchResults.map((result, index) => <button key={`${result.page}-${result.label}-${index}`} onClick={() => selectSearchResult(result)}>{result.label}<ArrowRight size={13}/></button>)}</div>}
              {globalSearch.trim() && searchResults.length === 0 && <div className="search-results"><span>No matching pages or exercises</span></div>}
            </div>
            <span className="date-label"><CalendarDays size={15} /> {dateLabel}</span>
            <button className="icon-button notification" aria-label="Notifications" onClick={() => notify('No new alerts')}><Bell size={18} /><i /></button>
            <div className="profile-wrap">
              <button className="profile" onClick={() => setProfileOpen(!profileOpen)} aria-expanded={profileOpen}>
                <span>F</span><b>Franco</b>
              </button>
              {profileOpen && <div className="profile-menu"><button onClick={() => { setProfileOpen(false); navigate('settings') }}>Profile settings</button><button onClick={() => { setProfileOpen(false); navigate('settings') }}>Account settings</button></div>}
            </div>
          </div>
        </header>

        <AnimatePresence mode="wait">
          <motion.div key={page} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -5 }} transition={{ duration: .22 }}>
            {page === 'overview' && <Overview onNavigate={navigate} onToast={notify} period={period} setPeriod={setPeriod} onSession={() => setSessionOpen(true)} />}
            {page === 'history' && <HistoryPage units={units} />}
            {page === 'progress' && <ProgressPage selected={selectedExercise} setSelected={setSelectedExercise} onToast={notify} units={units} period={chartRange} setPeriod={setChartRange} />}
            {page === 'plateau' && <PlateauPage onNavigate={navigate} onToast={notify} onSelectExercise={setSelectedExercise} />}
            {page === 'next' && <NextWorkout onSession={() => setSessionOpen(true)} units={units} />}
            {page === 'settings' && <SettingsPage onToast={notify} syncToken={syncToken} setSyncToken={setSyncToken} onSync={sync} units={units} setUnits={setUnits} range={chartRange} setRange={setChartRange} />}
          </motion.div>
        </AnimatePresence>
      </main>

      <AnimatePresence>{toast && <motion.div className="toast" initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: 12 }}><CheckCircle2 size={17} />{toast}</motion.div>}</AnimatePresence>
      {sessionOpen && <SessionModal onClose={() => setSessionOpen(false)} onToast={notify} units={units} />}
    </div>
  )
}

function Overview({ onNavigate, onToast, period, setPeriod, onSession }: {
  onNavigate: (page: Page) => void; onToast: (message: string) => void; period: string;
  setPeriod: (period: string) => void; onSession: () => void
}) {
  const chartPointCount: Record<string, number> = { '1M': 2, '3M': 3, '6M': 5, '1Y': 6 }
  const chartData = strength.slice(-chartPointCount[period])
  return (
    <div className="page">
      <section className="welcome">
        <div><p className="good-morning">Good morning, Franco.</p><h2>Your progress, one session at a time.</h2></div>
        <button className="ghost-button" onClick={() => onToast('One session at a time. Keep showing up.')}><Zap size={15} /> Stay consistent</button>
      </section>

      <motion.section className="next-hero" whileHover={{ y: -3 }} transition={{ duration: .18 }}>
        <div className="hero-grid" />
        <div className="hero-content">
          <span className="hero-kicker">NEXT SESSION</span>
          <h2>Upper Body A</h2>
          <p><span>5 exercises</span><i /><span>~45 minutes</span><i /><span>Last: Nov 26</span></p>
        </div>
        <div className="hero-actions">
          <button className="hero-secondary" onClick={() => onNavigate('next')}>View workout <ArrowRight size={16} /></button>
          <button className="hero-primary" onClick={onSession}><Play size={16} fill="currentColor" /> Start session</button>
        </div>
        <div className="hero-orbit"><Dumbbell size={38} /></div>
      </motion.section>

      <section className="metrics-grid">
        <Metric label="Total workouts" value="24" detail="+3 this month" icon={Dumbbell} spark={[35,48,42,61,58,76,84]} onClick={() => onNavigate('history')} />
        <Metric label="Personal records" value="8" detail="2 new this month" icon={Trophy} spark={[20,24,28,35,48,62,78]} onClick={() => onNavigate('progress')} />
        <Metric label="Exercises tracked" value="12" detail="Across 4 muscle groups" icon={Activity} spark={[45,45,52,52,64,64,72]} onClick={() => onNavigate('progress')} />
        <Metric label="Training consistency" value="85%" detail="+6% vs last month" icon={CalendarDays} spark={[38,55,50,68,72,65,82]} onClick={() => onNavigate('history')} />
      </section>

      <section className="analytics-grid">
        <article className="panel activity-panel">
          <div className="panel-header"><div><span className="panel-kicker">THIS WEEK</span><h3>Weekly activity</h3></div><span className="chart-caption">Sessions completed</span></div>
          <div className="activity-chart">
            <ResponsiveContainer width="100%" height={180}>
              <BarChart data={weekly}>
                <XAxis dataKey="day" axisLine={false} tickLine={false} tick={{ fill: '#657181', fontSize: 12 }} />
                <Tooltip cursor={{ fill: 'rgba(182,243,106,.04)' }} contentStyle={{ background: '#1B222D', border: '1px solid #252C36', borderRadius: 10 }} />
                <Bar dataKey="sessions" radius={[7,7,2,2]} fill="#B6F36A" barSize={28} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </article>
        <article className="panel strength-panel">
          <div className="panel-header"><div><span className="panel-kicker">PERFORMANCE</span><h3>Strength progress</h3></div><div className="period-tabs">{['1M','3M','6M','1Y'].map(p => <button key={p} className={period === p ? 'active' : ''} onClick={() => setPeriod(p)}>{p}</button>)}</div></div>
          <div className="legend"><span><i className="lime" /> Bench</span><span><i className="blue" /> Squat</span></div>
          <div className="strength-chart">
            <ResponsiveContainer width="100%" height={210}>
              <RechartsLine data={chartData} margin={{ top: 8, right: 8, bottom: 0, left: -24 }}>
                <CartesianGrid stroke="#222833" strokeDasharray="4 5" vertical={false} />
                <XAxis dataKey="week" axisLine={false} tickLine={false} tick={{ fill: '#657181', fontSize: 11 }} />
                <YAxis axisLine={false} tickLine={false} tick={{ fill: '#657181', fontSize: 11 }} />
                <Tooltip contentStyle={{ background: '#1B222D', border: '1px solid #252C36', borderRadius: 10 }} />
                <Line type="monotone" dataKey="bench" stroke="#B6F36A" strokeWidth={3} dot={{ r: 3, fill: '#B6F36A' }} activeDot={{ r: 5 }} />
                <Line type="monotone" dataKey="squat" stroke="#60A5FA" strokeWidth={2} dot={false} />
              </RechartsLine>
            </ResponsiveContainer>
          </div>
        </article>
      </section>

      <section className="section-block">
        <div className="section-heading"><div><span className="panel-kicker">RECENT</span><h3>Workout activity</h3></div><button className="text-button" onClick={() => onNavigate('history')}>View history <ArrowRight size={15} /></button></div>
        <div className="workout-row">
          {workouts.map((workout) => (
            <motion.article className="workout-card clickable-card" key={workout.name} whileHover={{ y: -4 }} role="button" tabIndex={0} aria-label={`View ${workout.name} in workout history`} onClick={() => onNavigate('history')} onKeyDown={event => { if (event.key === 'Enter' || event.key === ' ') onNavigate('history') }}>
              <div className="workout-card-top"><span className="workout-icon"><Dumbbell size={18} /></span><StatusBadge status={workout.status} /></div>
              <h4>{workout.name}</h4><p>{workout.date}</p>
              <div className="workout-meta"><span>{workout.exercises} exercises</span><i /><span>{workout.duration}</span></div>
              <small>{workout.preview}</small>
            </motion.article>
          ))}
        </div>
      </section>

      <section className="section-block">
        <div className="section-heading"><div><span className="panel-kicker warning-text">DEMO INSIGHT</span><h3>Exercises needing attention</h3></div><button className="text-button" onClick={() => onNavigate('plateau')}>View analysis <ArrowRight size={15} /></button></div>
        <div className="plateau-grid">
          {[['Bench Press','Stable range','No measurable progress in 3 sessions'],['Squat','Review','Progress trend needs review'],['Overhead Press','Monitoring','Performance has been stable']].map(([name,status,copy]) => (
            <article className="plateau-card" key={name}>
              <div><StatusBadge status={status} /><h4>{name}</h4><p>{copy}</p></div>
              <div className="mini-chart"><ResponsiveContainer width="100%" height={54}><AreaChart data={[1,1.2,1.1,1.3,1.2].map((v,i)=>({i,v}))}><Area type="monotone" dataKey="v" stroke="#FBBF24" fill="rgba(251,191,36,.08)" /></AreaChart></ResponsiveContainer></div>
            </article>
          ))}
        </div>
      </section>
    </div>
  )
}

function HistoryPage({ units }: { units: 'kg' | 'lb' }) {
  const [query, setQuery] = useState('')
  const [expanded, setExpanded] = useState(0)
  const [dateRange, setDateRange] = useState('30')
  const [type, setType] = useState('All')
  const [sort, setSort] = useState('newest')
  const filtered = workouts
    .filter(workout => workout.name.toLowerCase().includes(query.toLowerCase()))
    .filter(workout => type === 'All' || workout.type === type)
    .filter(workout => dateRange === 'All' || (Date.now() - new Date(workout.date).getTime()) / 86400000 <= Number(dateRange))
    .sort((a, b) => sort === 'newest'
      ? new Date(b.date).getTime() - new Date(a.date).getTime()
      : new Date(a.date).getTime() - new Date(b.date).getTime())
  return (
    <div className="page">
      <div className="page-heading"><div><span className="panel-kicker">TRAINING LOG</span><h2>Workout History</h2><p>Review your training sessions.</p></div></div>
      <div className="filter-bar">
        <label><Search size={15} /><input value={query} onChange={e => setQuery(e.target.value)} placeholder="Search workouts" /></label>
        <label className="select-filter"><CalendarDays size={15} /><select aria-label="Filter by date" value={dateRange} onChange={event => setDateRange(event.target.value)}><option value="30">Last 30 days</option><option value="90">Last 90 days</option><option value="All">All time</option></select></label>
        <label className="select-filter"><Filter size={15} /><select aria-label="Filter by workout type" value={type} onChange={event => setType(event.target.value)}><option>All</option><option>Upper</option><option>Lower</option></select></label>
        <label className="select-filter"><SlidersHorizontal size={15} /><select aria-label="Sort workout history" value={sort} onChange={event => setSort(event.target.value)}><option value="newest">Newest first</option><option value="oldest">Oldest first</option></select></label>
        {(query || type !== 'All' || dateRange !== '30' || sort !== 'newest') && <button className="clear-filter" onClick={() => { setQuery(''); setType('All'); setDateRange('30'); setSort('newest') }}>Clear filters</button>}
      </div>
      <div className="history-list">
        {filtered.map((workout, index) => (
          <motion.article layout className="history-card" key={workout.name}>
            <button className="history-summary" onClick={() => setExpanded(expanded === index ? -1 : index)}>
              <span className="workout-icon"><Dumbbell size={18} /></span>
              <span className="history-name"><b>{workout.name}</b><small>{workout.date}</small></span>
              <span><small>Exercises</small><b>{workout.exercises}</b></span>
              <span><small>Duration</small><b>{workout.duration}</b></span>
              <span><small>Sets</small><b>{workout.sets}</b></span>
              <ChevronRight size={18} className={expanded === index ? 'rotate' : ''} />
            </button>
            <AnimatePresence>{expanded === index && (
              <motion.div className="history-details" initial={{ height: 0, opacity: 0 }} animate={{ height: 'auto', opacity: 1 }} exit={{ height: 0, opacity: 0 }}>
                {['Bench Press','Lat Pulldown','Overhead Press'].map((exercise, i) => (
                  <div className="set-row" key={exercise}><b>{exercise}</b><span>{[4,3,3][i]} sets</span><span>{[8,10,10][i]} reps</span><span>{formatWeight([82.5,70,32][i], units)}</span><small>Previous: {i === 0 ? formatWeight(80, units) : i === 1 ? formatWeight(70, units) : formatWeight(32, units)} × {[8,10,10][i]}</small></div>
                ))}
              </motion.div>
            )}</AnimatePresence>
          </motion.article>
        ))}
        {filtered.length === 0 && <div className="empty-state"><Search size={25}/><h3>No workouts match these filters</h3><button onClick={() => { setQuery(''); setType('All'); setDateRange('30'); setSort('newest') }}>Clear filters</button></div>}
      </div>
    </div>
  )
}

function ProgressPage({ selected, setSelected, onToast, units, period, setPeriod }: {
  selected: string; setSelected: (exercise: string) => void; onToast: (message: string) => void
  units: 'kg' | 'lb'; period: string; setPeriod: (period: string) => void
}) {
  const baseWeights: Record<string, number> = {
    'Bench Press': 72, Squat: 88, Deadlift: 112, 'Overhead Press': 28,
    'Lat Pulldown': 60, 'Dumbbell Row': 25, 'Leg Press': 110, 'Bicep Curl': 10,
  }
  const values = [0, 4, 3, 8, 10, 13].map(offset => Math.round((baseWeights[selected] + offset) * 2) / 2)
  const allData = strength.map((item, i) => ({ ...item, value: units === 'lb' ? Math.round(values[i] * 2.20462 * 10) / 10 : values[i] }))
  const periodCount: Record<string, number> = { '1M': 2, '3M': 3, '6M': 6, '1Y': 6, All: 6 }
  const data = allData.slice(-periodCount[period])
  const best = Math.max(...data.map(item => item.value))
  const latest = data[data.length - 1]?.value ?? 0
  const start = data[0]?.value ?? latest
  const trend = start === 0 ? 0 : Math.round(((latest - start) / start) * 100)
  return (
    <div className="page">
      <div className="page-heading"><div><span className="panel-kicker">PERFORMANCE ANALYTICS</span><h2>Progress & Records</h2><p>Explore your training performance over time.</p></div></div>
      <div className="exercise-toolbar">
        <label><Search size={15} /><select value={selected} onChange={e => { setSelected(e.target.value); onToast(`${e.target.value} data loaded`) }} aria-label="Select exercise">{exerciseNames.map(name => <option key={name}>{name}</option>)}</select></label>
        <div className="period-tabs">{['1M','3M','6M','1Y','All'].map(p => <button key={p} className={period === p ? 'active' : ''} onClick={() => setPeriod(p)}>{p}</button>)}</div>
      </div>
      <section className="progress-grid">
        <article className="panel large-chart">
          <div className="panel-header"><div><span className="panel-kicker">RECORDED WEIGHT</span><h3>{selected} progression</h3></div></div>
          <ResponsiveContainer width="100%" height={300}><AreaChart data={data} margin={{ top: 12, right: 8, bottom: 0, left: -18 }}><defs><linearGradient id="progressFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#B6F36A" stopOpacity={.28}/><stop offset="100%" stopColor="#B6F36A" stopOpacity={0}/></linearGradient></defs><CartesianGrid stroke="#222833" strokeDasharray="4 5" vertical={false}/><XAxis dataKey="week" axisLine={false} tickLine={false} tick={{ fill:'#657181',fontSize:11 }}/><YAxis axisLine={false} tickLine={false} tick={{ fill:'#657181',fontSize:11 }}/><Tooltip contentStyle={{background:'#1B222D',border:'1px solid #252C36',borderRadius:10}}/><Area type="monotone" dataKey="value" stroke="#B6F36A" strokeWidth={3} fill="url(#progressFill)" /></AreaChart></ResponsiveContainer>
        </article>
        <div className="stats-stack">
          {[[`${best} ${units}`,'Best recorded','Trophy'],[`${latest} ${units}`,'Latest performance','Activity'],[String(data.length),'Sessions in range','History'],[`${trend >= 0 ? '+' : ''}${trend}%`,'Recorded trend','TrendingUp']].map(([value,label,icon]) => (
            <article className="stat-mini" key={label}><span>{icon === 'Trophy' ? <Trophy size={17}/> : icon === 'History' ? <History size={17}/> : icon === 'TrendingUp' ? <TrendingUp size={17}/> : <Activity size={17}/>}</span><div><b>{value}</b><small>{label}</small></div></article>
          ))}
        </div>
      </section>
      <div className="records-strip">
        {['Bench Press — 85 kg','Squat — 102 kg','Deadlift — 128 kg','Overhead Press — 45 kg'].map((record, i) => (
          <article className="record-card" key={record}><Trophy size={20}/><div><small>Personal record</small><b>{record}</b></div><span>#{i+1}</span></article>
        ))}
      </div>
    </div>
  )
}

function PlateauPage({ onNavigate, onToast, onSelectExercise }: { onNavigate: (page: Page) => void; onToast: (message: string) => void; onSelectExercise: (exercise:string)=>void }) {
  const [filter, setFilter] = useState('All')
  const [selected, setSelected] = useState(0)
  const items = [
    { name:'Bench Press', status:'Plateau suspected', sessions:3, observation:'Recorded performance remained within a similar range across the last 3 sessions.', color:'warning' },
    { name:'Overhead Press', status:'Stable', sessions:4, observation:'Performance is stable; a small progression attempt may be appropriate.', color:'blue' },
    { name:'Lat Pulldown', status:'Progressing', sessions:5, observation:'Recent session records show consistent upward movement.', color:'success' },
  ]
  const visible = filter === 'All' ? items : items.filter(item => item.status === filter)
  const current = visible[selected] || visible[0]
  return (
    <div className="page">
      <div className="page-heading"><div><span className="panel-kicker">RULE-BASED INSIGHT</span><h2>Plateau Detection</h2><p>Identify lifts where performance has stopped progressing.</p></div></div>
      <div className="plateau-overview"><article><TrendingUp size={18}/><b>1</b><span>Progressing</span></article><article><Activity size={18}/><b>1</b><span>Stable</span></article><article><AlertTriangle size={18}/><b>1</b><span>Requires review</span></article></div>
      <div className="period-tabs filter-tabs">{['All','Progressing','Stable','Plateau suspected'].map(value => <button key={value} className={filter === value ? 'active' : ''} onClick={() => { setFilter(value); setSelected(0) }}>{value}</button>)}</div>
      {visible.length ? <div className="plateau-layout"><div className="plateau-list">{visible.map((item, i) => <button className={selected === i ? 'selected' : ''} key={item.name} onClick={() => setSelected(i)}><span><b>{item.name}</b><small>{item.sessions} sessions evaluated</small></span><StatusBadge status={item.status}/></button>)}</div>{current && <article className="analysis-detail"><div className="panel-header"><div><span className="panel-kicker">WHY WAS THIS FLAGGED?</span><h3>{current.name}</h3></div><StatusBadge status={current.status}/></div><p>{current.observation}</p><div className="detail-chart"><ResponsiveContainer width="100%" height={150}><RechartsLine data={[82,82.5,82.5,82,82.5].map((v,i)=>({i:i+1,v}))}><CartesianGrid stroke="#222833" strokeDasharray="4 5" vertical={false}/><XAxis dataKey="i" axisLine={false} tickLine={false} tick={{fill:'#657181',fontSize:11}}/><YAxis axisLine={false} tickLine={false} tick={{fill:'#657181',fontSize:11}}/><Tooltip contentStyle={{background:'#1B222D',border:'1px solid #252C36',borderRadius:10}}/><Line type="monotone" dataKey="v" stroke="#FBBF24" strokeWidth={3}/></RechartsLine></ResponsiveContainer></div><button className="lime-button" onClick={() => { onSelectExercise(current.name); onNavigate('progress'); onToast(`${current.name} opened in Progress`) }}>View in Progress <ArrowRight size={15}/></button></article>}</div> : <div className="empty-state"><Search size={25}/><h3>No exercises match this filter</h3><button onClick={() => setFilter('All')}>Clear filter</button></div>}
    </div>
  )
}

function NextWorkout({ onSession, units }: { onSession: () => void; units: 'kg' | 'lb' }) {
  const [index, setIndex] = useState(0)
  const [detailsExpanded, setDetailsExpanded] = useState(false)
  const exercise = exercises[index]
  return (
    <div className="page">
      <div className="page-heading"><div><span className="panel-kicker">TRAINING PLAN</span><h2>Your Next Session</h2><p>Your next training session, based on recent demo records.</p></div><button className="lime-button" onClick={onSession}><Play size={16} fill="currentColor"/> Start session</button></div>
      <article className="workout-overview"><div><span>NEXT WORKOUT</span><h3>Upper Body A</h3><p><Clock3 size={14}/> ~45 min <i/><Dumbbell size={14}/> 5 exercises <i/><CalendarDays size={14}/> Nov 26, 2026</p></div><div className="overview-progress"><small>Planned progression</small><b>+2.5%</b></div></article>
      <section className="next-layout">
        <div className="exercise-list">{exercises.map((item, i) => <button key={item.name} className={index === i ? 'active' : ''} onClick={() => setIndex(i)}><span>{i+1}</span><div><b>{item.name}</b><small>{item.sets} × {item.reps} · {formatWeight(item.weight, units)}</small></div><ChevronRight size={16}/></button>)}</div>
        <AnimatePresence mode="wait"><motion.article className="exercise-focus" key={exercise.name} initial={{opacity:0,x:12}} animate={{opacity:1,x:0}} exit={{opacity:0,x:-12}}>
          <div className="exercise-focus-top"><StatusBadge status={exercise.status}/><span>{index+1} / {exercises.length}</span></div>
          <h3>{exercise.name}</h3><div className="target-row"><div><span>Recommended target</span><b>{formatWeight(exercise.weight, units)} × {exercise.reps}</b></div><div><span>Previous</span><b>{formatPrevious(exercise.previous, units)}</b></div></div>
          <div className="exercise-spark"><ResponsiveContainer width="100%" height={150}><AreaChart data={[70,72,76,75,80,82,exercise.weight].map((v,i)=>({i,v}))}><defs><linearGradient id="exerciseFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#B6F36A" stopOpacity=".25"/><stop offset="1" stopColor="#B6F36A" stopOpacity="0"/></linearGradient></defs><CartesianGrid stroke="#222833" vertical={false}/><XAxis dataKey="i" hide/><YAxis hide/><Tooltip contentStyle={{background:'#1B222D',border:'1px solid #252C36',borderRadius:10}}/><Area type="monotone" dataKey="v" stroke="#B6F36A" strokeWidth={3} fill="url(#exerciseFill)"/></AreaChart></ResponsiveContainer></div>
          <p className="demo-note">Demo recommendation based on recent mock records.</p>
          {detailsExpanded && <div className="exercise-extra"><b>Previous performance</b><p>{formatPrevious(exercise.previous, units)} · {exercise.sets} working sets</p><p>Recommendation is a demo suggestion based on the displayed training history.</p></div>}
          <div className="carousel-controls"><button onClick={() => { setIndex(index === 0 ? exercises.length-1 : index-1); setDetailsExpanded(false) }} aria-label="Previous exercise"><ChevronLeft size={17}/></button><button aria-expanded={detailsExpanded} onClick={() => setDetailsExpanded(!detailsExpanded)}>{detailsExpanded ? 'Hide details' : 'Exercise details'}</button><button onClick={() => { setIndex((index+1)%exercises.length); setDetailsExpanded(false) }} aria-label="Next exercise"><ChevronRight size={17}/></button></div>
        </motion.article></AnimatePresence>
      </section>
    </div>
  )
}

function SettingsPage({ onToast, syncToken, setSyncToken, onSync, units, setUnits, range, setRange }: {
  onToast:(message:string)=>void; syncToken:string; setSyncToken:(token:string)=>void; onSync:()=>Promise<void>
  units:'kg'|'lb'; setUnits:(units:'kg'|'lb')=>void; range:string; setRange:(range:string)=>void
}) {
  const [editingProfile, setEditingProfile] = useState(false)
  const [profileName, setProfileName] = useState('Franco')
  return (
    <div className="page">
      <div className="page-heading"><div><span className="panel-kicker">PREFERENCES</span><h2>Settings</h2><p>Manage your profile and demo data preferences.</p></div></div>
      <div className="settings-grid">
        <article className="panel settings-profile"><div className="profile-avatar">{profileName.slice(0,1).toUpperCase()}</div><div>{editingProfile ? <><label className="profile-edit"><span>Name</span><input value={profileName} onChange={event=>setProfileName(event.target.value)} maxLength={40}/></label><p>franco@example.com</p></> : <><h3>{profileName}</h3><p>franco@example.com</p></>}<span className="status-badge success">Athlete profile</span></div>{editingProfile ? <div className="profile-edit-actions"><button className="lime-button" onClick={()=>{setEditingProfile(false);onToast('Profile name updated for this session')}}>Save</button><button className="ghost-button" onClick={()=>{setProfileName('Franco');setEditingProfile(false)}}>Cancel</button></div> : <button className="ghost-button" onClick={() => setEditingProfile(true)}>Edit profile</button>}</article>
        <article className="panel"><h3>Preferences</h3><label className="setting-row"><span><b>Metric units</b><small>Applied to workout and progress weights</small></span><div className="period-tabs"><button className={units==='kg'?'active':''} onClick={()=>setUnits('kg')}>kg</button><button className={units==='lb'?'active':''} onClick={()=>setUnits('lb')}>lb</button></div></label><label className="setting-row"><span><b>Chart range</b><small>Default progress chart window</small></span><select value={range} onChange={e=>setRange(e.target.value)}><option>1M</option><option>3M</option><option>6M</option><option>1Y</option><option>All</option></select></label></article>
        <article className="panel"><h3>Data integration</h3><div className="integration-row"><span className="sheet-icon">S</span><div><b>Google Sheets</b><small>Sync requests go to the configured worker; demo dashboard values are separate.</small></div><StatusBadge status="Demo dashboard"/></div><div className="sync-info"><span><small>Worker polling</small><b>Every 15 minutes</b></span><span><small>Cloud status</small><b>Not verified here</b></span></div><label className="token-field"><span>Admin token <small>Only required when the server protects sync requests.</small></span><input type="password" autoComplete="off" value={syncToken} onChange={event=>setSyncToken(event.target.value)} placeholder="Enter token if required"/></label><button className="lime-button" onClick={()=>void onSync()}><RefreshCw size={15}/> Queue sync request</button></article>
        <article className="panel infrastructure"><h3>Cloud infrastructure</h3>{[['Hosting','Microsoft Azure'],['Infrastructure','Terraform'],['CI/CD','GitHub Actions'],['Monitoring','Azure monitoring']].map(([key,value])=><div key={key}><span>{key}</span><b><Check size={14}/>{value}</b></div>)}</article>
      </div>
    </div>
  )
}

function SessionModal({ onClose, onToast, units }: { onClose:()=>void; onToast:(message:string)=>void; units:'kg'|'lb' }) {
  const [exerciseIndex,setExerciseIndex] = useState(0)
  const [completed,setCompleted] = useState<number[]>([])
  const [targets,setTargets] = useState<Record<number,{reps:number;weight:number}>>({})
  const [confirmExit,setConfirmExit] = useState(false)
  const exercise = exercises[exerciseIndex]
  const defaultWeight = units === 'lb' ? Math.round(exercise.weight * 2.20462 * 10) / 10 : exercise.weight
  const target = targets[exerciseIndex] ?? { reps: exercise.reps, weight: defaultWeight }
  const done = completed.length
  const completeSet = (set:number) => setCompleted(prev => prev.includes(set) ? prev.filter(value => value !== set) : [...prev,set])
  const editTarget = (field:'reps'|'weight', value:number) =>
    setTargets(prev => ({ ...prev, [exerciseIndex]: { ...target, [field]: value } }))
  return (
    <motion.div className="modal-backdrop" initial={{opacity:0}} animate={{opacity:1}} exit={{opacity:0}}>
      <motion.div className="session-modal" initial={{scale:.96,y:14}} animate={{scale:1,y:0}}>
        <div className="session-header"><div><span>WORKOUT SIMULATION · DEMO ONLY</span><h2>Upper Body A</h2></div><button className="icon-button" onClick={()=>setConfirmExit(true)} aria-label="Exit workout"><X size={18}/></button></div>
        {confirmExit ? <div className="exit-confirm"><h3>Exit this session?</h3><p>Your demo set progress will be lost.</p><div><button className="ghost-button" onClick={()=>setConfirmExit(false)}>Keep training</button><button className="lime-button" onClick={onClose}>Exit session</button></div></div> : <>
        <div className="session-progress"><i style={{width:`${((exerciseIndex+(done/4))/exercises.length)*100}%`}}/></div>
        <div className="session-body"><span className="panel-kicker">EXERCISE {exerciseIndex+1} OF {exercises.length}</span><h3>{exercise.name}</h3><p>{exercise.sets} sets · demo targets can be edited before marking sets complete.</p><div className="session-target-edit"><label>Reps<input type="number" min="1" max="100" value={target.reps} onChange={event=>editTarget('reps',Math.max(1,Number(event.target.value)||1))}/></label><label>Weight ({units})<input type="number" min="0" step="0.5" value={target.weight} onChange={event=>editTarget('weight',Math.max(0,Number(event.target.value)||0))}/></label></div><div className="set-list">{Array.from({length:exercise.sets}).map((_,i)=>{const set=i+1;return <button key={set} className={completed.includes(set)?'done':''} onClick={()=>completeSet(set)}><span>Set {set}</span><b>{target.reps} reps</b><b>{target.weight} {units}</b><CheckCircle2 size={18}/></button>})}</div></div>
        <div className="session-actions"><button className="ghost-button" disabled={exerciseIndex===0} onClick={()=>{setExerciseIndex(exerciseIndex-1);setCompleted([])}}><ChevronLeft size={16}/> Previous</button>{exerciseIndex===exercises.length-1?<button className="lime-button" onClick={()=>{onToast('Demo workout completed; no training log was changed');onClose()}}><Check size={16}/> Complete workout</button>:<button className="lime-button" onClick={()=>{setExerciseIndex(exerciseIndex+1);setCompleted([])}}>Next exercise <ChevronRight size={16}/></button>}</div>
        </>}
      </motion.div>
    </motion.div>
  )
}

export default App
