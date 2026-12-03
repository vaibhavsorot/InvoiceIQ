import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type { CSSProperties, ReactNode } from 'react'
import {
  Activity, ArrowDown, ArrowDownToLine, ArrowLeft, ArrowRight, ArrowUpRight, BadgeCheck, BarChart3,
  Bell, Check, ChevronLeft, ChevronRight, CircleAlert, Clock3, FileCheck2, FileText,
  Filter, Home, Inbox, Layers3, LoaderCircle, Menu, Search, ShieldCheck, Sparkles, Circle, Square, Download,
  Upload, Users, X,
} from 'lucide-react'
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import StatusBadge from './components/StatusBadge'
import { API, Dashboard, InvoiceDetail, InvoiceSummary, StageEvent, money, request, shortDate } from './lib/api'

type Page = 'overview' | 'invoices' | 'review' | 'upload'
const stageOrder = [
  ['upload','PDF received'], ['document_extraction','Document extraction'], ['normalization','Data normalization'],
  ['vendor_verification','Vendor verification'], ['po_matching','Purchase order match'],
  ['duplicate_detection','Duplicate detection'], ['financial_validation','Financial validation'], ['decision','Decision'],
]

export default function App() {
  const [page,setPage]=useState<Page>('overview')
  const [dashboard,setDashboard]=useState<Dashboard|null>(null)
  const [selected,setSelected]=useState<number|null>(null)
  const [detail,setDetail]=useState<InvoiceDetail|null>(null)
  const [processingId,setProcessingId]=useState<string|null>(null)
  const [processingInvoice,setProcessingInvoice]=useState<number|null>(null)
  const [stageEvents,setStageEvents]=useState<StageEvent[]>([])
  const [streamStatus,setStreamStatus]=useState('')
  const [refreshKey,setRefreshKey]=useState(0)
  const [mobileMenu,setMobileMenu]=useState(false)

  const refreshDashboard=useCallback(()=>{
    request<Dashboard>('/dashboard').then(setDashboard).catch(()=>setDashboard(null))
  },[])
  useEffect(()=>{refreshDashboard()},[refreshDashboard,refreshKey])
  useEffect(()=>{
    if(!selected){setDetail(null);return}
    request<InvoiceDetail>(`/invoices/${selected}`).then(setDetail).catch(()=>setDetail(null))
  },[selected,refreshKey])

  const startProcessing=useCallback((id:string,invoiceId:number)=>{
    setProcessingId(id);setProcessingInvoice(invoiceId);setStageEvents([]);setStreamStatus('running');setPage('upload')
  },[])
  useEffect(()=>{
    if(!processingId)return
    const source=new EventSource(`${API}/processing/${processingId}/events`)
    source.onmessage=(message)=>{
      try { const event=JSON.parse(message.data) as StageEvent; setStageEvents(old=>[...old.filter(e=>e.id!==event.id),event]) }
      catch { /* ignore malformed event; persisted status remains available through the API */ }
    }
    source.addEventListener('complete',(message)=>{
      const event=message as MessageEvent
      setStreamStatus(JSON.parse(event.data).status)
      source.close();setRefreshKey(key=>key+1)
    })
    source.onerror=()=>{
      // EventSource retries while the run is active. Status endpoint distinguishes a closed run from a transient drop.
      request<{status:string;stages:StageEvent[]}>(`/processing/${processingId}`).then(result=>{
        setStageEvents(old=>result.stages.length?result.stages:old)
        if(result.status==='completed'||result.status==='failed'){setStreamStatus(result.status);source.close();setRefreshKey(key=>key+1)}
      }).catch(()=>{})
    }
    return ()=>source.close()
  },[processingId])

  const showDetail=(id:number)=>setSelected(id)
  const nav=(next:Page)=>{setPage(next);setMobileMenu(false)}
  const titles:Record<Page,{title:string;subtitle:string}>={
    overview:{title:'Overview',subtitle:'Your accounts payable operation at a glance.'},
    invoices:{title:'Invoice history',subtitle:'Track every invoice from intake to decision.'},
    review:{title:'Review queue',subtitle:'Resolve exceptions that need a person in the loop.'},
    upload:{title:'Invoice intake',subtitle:'Submit a PDF and follow each processing step.'},
  }

  return <div className="app-shell">
    <aside className={`sidebar ${mobileMenu?'sidebar-open':''}`}>
      <div className="brand"><div className="brand-icon"><Layers3 size={19}/></div><span>invoice<span className="brand-light">iq</span></span><span className="brand-tag">AP</span></div>
      <div className="workspace-switch"><div className="workspace-avatar">N</div><div className="workspace-copy"><b>Northstar Labs</b><span>Finance workspace</span></div></div>
      <div className="nav-label">WORKSPACE</div>
      <nav className="main-nav">
        <NavItem icon={<Home size={17}/>} label="Overview" active={page==='overview'} onClick={()=>nav('overview')}/>
        <NavItem icon={<FileText size={17}/>} label="Invoices" active={page==='invoices'} count={dashboard?.total_processed} onClick={()=>nav('invoices')}/>
        <NavItem icon={<Inbox size={17}/>} label="Review queue" active={page==='review'} count={dashboard?.needs_review} onClick={()=>nav('review')}/>
      </nav>
      <div className="nav-label nav-label-spaced">WORKFLOW</div>
      <nav className="main-nav">
        <NavItem icon={<Upload size={17}/>} label="Upload invoice" active={page==='upload'} onClick={()=>nav('upload')}/>
      </nav>
      <div className="sidebar-bottom">
        <div className="ai-card"><div className="ai-card-icon"><Sparkles size={15}/></div><div><b>AI extraction</b><p>{dashboard?.extraction_modes.local_fallback || 0} local · {dashboard?.extraction_modes.openai || 0} OpenAI runs</p></div><span className="ai-dot"/></div>
        <div className="profile"><div className="profile-avatar">AR</div><div className="profile-copy"><b>Alex Rivera</b><span>AP administrator</span></div></div>
      </div>
    </aside>
    {mobileMenu&&<div className="mobile-scrim" onClick={()=>setMobileMenu(false)}/>}
    <main className="main-area">
      <header className="topbar"><button className="mobile-menu" onClick={()=>setMobileMenu(!mobileMenu)}><Menu size={20}/></button><div className="breadcrumb"><span>Northstar Labs</span><ChevronRight size={14}/><b>{titles[page].title}</b></div><div className="top-actions"><ScreenRecorder/><span className="environment-pill"><i/> DEMO ENVIRONMENT</span><button className="icon-button" title="Open review queue" aria-label="Open review queue" onClick={()=>nav('review')}><Bell size={17}/>{(dashboard?.needs_review??0)>0&&<i className="notification-dot"/>}</button><div className="top-avatar">AR</div></div></header>
      <div className="content-area">
        <div className="page-heading"><div><div className="eyebrow">FINANCE OPERATIONS <span>/</span> {titles[page].title.toUpperCase()}</div><h1>{titles[page].title}</h1><p>{titles[page].subtitle}</p></div>{page!=='upload'&&<button className="button button-primary" onClick={()=>nav('upload')}><Upload size={16}/>Upload invoice</button>}</div>
        {page==='overview'&&<Overview data={dashboard} onOpen={showDetail} onGo={nav}/>}
        {page==='invoices'&&<InvoiceHistory key={refreshKey} onOpen={showDetail}/>}
        {page==='review'&&<ReviewQueue key={refreshKey} onOpen={showDetail}/>}
        {page==='upload'&&<UploadWorkspace onStarted={startProcessing} processingId={processingId} invoiceId={processingInvoice} events={stageEvents} status={streamStatus} onOpen={showDetail} onNew={()=>{setProcessingId(null);setProcessingInvoice(null);setStageEvents([]);setStreamStatus('')}}/>}
      </div>
      <footer className="page-footer"><span><i className="footer-status"/> All systems operational</span><span>InvoiceIQ <b>v1.0</b><span className="footer-sep">·</span> Decision support for finance teams</span></footer>
    </main>
    {selected!==null&&<InvoiceModal invoice={detail} loading={!detail} onClose={()=>setSelected(null)} onChanged={()=>{setRefreshKey(key=>key+1);setSelected(selected)}}/>}
  </div>
}

function ScreenRecorder(){
 const recorder=useRef<MediaRecorder|null>(null)
 const streams=useRef<MediaStream[]>([])
 const chunks=useRef<Blob[]>([])
 const [recording,setRecording]=useState(false)
 const [downloadUrl,setDownloadUrl]=useState('')
 const [error,setError]=useState('')

 useEffect(()=>()=>{
  streams.current.forEach(stream=>stream.getTracks().forEach(track=>track.stop()))
  if(downloadUrl)URL.revokeObjectURL(downloadUrl)
 },[downloadUrl])

 const stop=()=>{if(recorder.current&&recorder.current.state!=='inactive')recorder.current.stop()}
 const start=async()=>{
  setError('');setDownloadUrl(current=>{if(current)URL.revokeObjectURL(current);return ''})
  if(!navigator.mediaDevices?.getDisplayMedia||!navigator.mediaDevices?.getUserMedia||!window.MediaRecorder){
   setError('Screen recording is not supported by this browser. Try a recent version of Chrome or Edge.')
   return
  }
  let screen:MediaStream|undefined
  let microphone:MediaStream|undefined
  try{
   screen=await navigator.mediaDevices.getDisplayMedia({
    video:{width:{ideal:1280},height:{ideal:720},frameRate:{ideal:24}},
    audio:false,
   })
   microphone=await navigator.mediaDevices.getUserMedia({audio:true,video:false})
   streams.current=[screen,microphone]
   const combined=new MediaStream([...screen.getVideoTracks(),...microphone.getAudioTracks()])
   const mimeType=['video/webm;codecs=vp9,opus','video/webm;codecs=vp8,opus','video/mp4'].find(type=>MediaRecorder.isTypeSupported(type))
   const instance=new MediaRecorder(combined,{
    ...(mimeType?{mimeType}:{}),
    videoBitsPerSecond:2_500_000,
    audioBitsPerSecond:128_000,
   })
   chunks.current=[]
   instance.ondataavailable=event=>{if(event.data.size)chunks.current.push(event.data)}
   instance.onstop=()=>{
    const type=instance.mimeType||'video/webm'
    const file=new Blob(chunks.current,{type})
    setDownloadUrl(URL.createObjectURL(file))
    streams.current.forEach(stream=>stream.getTracks().forEach(track=>track.stop()))
    streams.current=[];setRecording(false)
   }
   screen.getVideoTracks()[0]?.addEventListener('ended',stop,{once:true})
   recorder.current=instance
   instance.start(2000);setRecording(true)
  }catch(caught){
   screen?.getTracks().forEach(track=>track.stop())
   microphone?.getTracks().forEach(track=>track.stop())
   streams.current=[]
   setError(caught instanceof Error&&caught.name==='NotAllowedError'?'Screen or microphone permission was cancelled. Allow both permissions and try again.':'Could not start recording. Check screen and microphone permissions, then try again.')
  }
 }
 const ext=recorder.current?.mimeType.includes('mp4')?'mp4':'webm'
 return <div className="screen-recorder" aria-live="polite">
  {recording?<button className="record-button recording" onClick={stop}><Square size={13} fill="currentColor"/>Stop recording</button>:<button className="record-button" onClick={start}><Circle size={13} fill="currentColor"/>Record demo</button>}
  {downloadUrl&&<a className="record-download" href={downloadUrl} download={`invoiceiq-demo-${new Date().toISOString().slice(0,10)}.${ext}`}><Download size={14}/>Download video</a>}
  {error&&<span className="record-error" role="alert">{error}</span>}
 </div>
}

function NavItem({icon,label,active,count,onClick}:{icon:ReactNode;label:string;active:boolean;count?:number;onClick:()=>void}){
 return <button className={`nav-item ${active?'active':''}`} onClick={onClick}>{icon}<span>{label}</span>{count!==undefined&&count>0&&<b className="nav-count">{count}</b>}</button>
}

function Overview({data,onOpen,onGo}:{data:Dashboard|null;onOpen:(id:number)=>void;onGo:(page:Page)=>void}){
 const metrics=[
  {label:'Invoices processed',value:data?.total_processed??'—',icon:<FileCheck2 size={17}/>,tone:'violet',foot:'Across all processing runs'},
  {label:'Approved invoices',value:data?.approved??'—',icon:<BadgeCheck size={17}/>,tone:'green',foot:`${data?.approval_rate??0}% approval rate`},
  {label:'Needs review',value:data?.needs_review??'—',icon:<Clock3 size={17}/>,tone:'amber',foot:'Waiting for AP decision'},
  {label:'Approved value',value:data?money(data.total_approved_value):'—',icon:<BarChart3 size={17}/>,tone:'blue',foot:'Value cleared by rule engine'},
 ]
 return <>
  <div className="metric-grid">{metrics.map((m,i)=><div className="metric-card" key={m.label}><div className="metric-top"><span>{m.label}</span><span className={`metric-icon ${m.tone}`}>{m.icon}</span></div><div className="metric-value">{m.value}</div><div className="metric-foot"><i className={`metric-mark ${i===2?'amber-mark':''}`}/>{m.foot}</div></div>)}</div>
  <div className="overview-grid">
    <section className="panel chart-panel"><div className="panel-head"><div><h2>Processing activity</h2><p>Invoices processed by date</p></div><span className="period-pill">Recent activity</span></div>
      <div className="chart-wrap">{data?.processing_trend.length?<ResponsiveContainer width="100%" height="100%"><AreaChart data={data.processing_trend} margin={{top:8,right:8,bottom:0,left:-18}}><defs><linearGradient id="chartFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#668b71" stopOpacity={0.2}/><stop offset="95%" stopColor="#668b71" stopOpacity={0}/></linearGradient></defs><CartesianGrid stroke="#edf0eb" vertical={false}/><XAxis dataKey="date" axisLine={false} tickLine={false} tick={{fill:'#969f96',fontSize:11}} tickFormatter={(v)=>new Date(v+'T00:00:00').toLocaleDateString('en-US',{month:'short',day:'numeric'})}/><YAxis allowDecimals={false} axisLine={false} tickLine={false} tick={{fill:'#969f96',fontSize:11}}/><Tooltip contentStyle={{border:'1px solid #e9ece7',borderRadius:10,boxShadow:'0 8px 24px #1d302011'}} labelFormatter={(v)=>shortDate(String(v))}/><Area type="monotone" dataKey="processed" stroke="#5d8067" strokeWidth={2.4} fill="url(#chartFill)"/></AreaChart></ResponsiveContainer>:<EmptyChart/>}</div>
      <div className="chart-legend"><span><i/>Invoices processed</span><span>Live database activity</span></div>
    </section>
    <section className="panel decision-panel"><div className="panel-head"><div><h2>Decision breakdown</h2><p>Current processing outcomes</p></div><Activity size={17} className="muted-icon"/></div><div className="decision-content">
      <div className="donut" style={{'--approved':`${data?.total_processed?data.approved/data.total_processed*100:0}%`} as CSSProperties}><div><strong>{data?.total_processed??0}</strong><span>processed</span></div></div>
      <div className="decision-legend"><LegendRow color="green" label="Approved" value={data?.approved??0}/><LegendRow color="amber" label="Needs review" value={data?.needs_review??0}/><LegendRow color="red" label="Rejected" value={data?.rejected??0}/></div>
    </div><div className="decision-note"><ShieldCheck size={15}/><span>Rules make financial decisions. People resolve exceptions.</span></div></section>
  </div>
  <section className="panel activity-panel"><div className="panel-head"><div><h2>Recent invoices</h2><p>Latest decisions from your workspace</p></div><button className="text-button" onClick={()=>onGo('invoices')}>View all invoices <ArrowRight size={15}/></button></div><InvoiceTable items={data?.recent_activity??[]} onOpen={onOpen} compact/></section>
  <div className="overview-foot"><span><Sparkles size={14}/> Extraction stays transparent: local parser vs. OpenAI is recorded per invoice.</span><button onClick={()=>onGo('upload')}>Process a PDF <ArrowUpRight size={14}/></button></div>
 </>
}
function EmptyChart(){return <div className="empty-chart"><div className="empty-chart-icon"><BarChart3 size={20}/></div><b>Activity appears here</b><span>Process an invoice to see daily volume.</span></div>}
function LegendRow({color,label,value}:{color:string;label:string;value:number}){return <div className="legend-row"><i className={`legend-dot ${color}`}/><span>{label}</span><b>{value}</b></div>}

function InvoiceHistory({onOpen}:{onOpen:(id:number)=>void}){
 const [data,setData]=useState<{items:InvoiceSummary[];total:number;pages:number}>({items:[],total:0,pages:0})
 const [search,setSearch]=useState('');const [term,setTerm]=useState('');const [status,setStatus]=useState('');const [page,setPage]=useState(1);const [sort,setSort]=useState('created_at');const [sortAsc,setSortAsc]=useState(false);const [error,setError]=useState('')
 useEffect(()=>{request<typeof data>(`/invoices?search=${encodeURIComponent(term)}&status=${encodeURIComponent(status)}&page=${page}&page_size=10`).then(setData).catch(e=>setError(e.message))},[term,status,page])
 const items=useMemo(()=>[...data.items].sort((a,b)=>{const av=(a as any)[sort]??'';const bv=(b as any)[sort]??'';const result=typeof av==='number'&&typeof bv==='number'?av-bv:String(av).localeCompare(String(bv));return sortAsc?result:-result}),[data.items,sort,sortAsc])
 const toggleSort=(key:string)=>{if(sort===key)setSortAsc(!sortAsc);else{setSort(key);setSortAsc(true)}}
 return <section className="panel table-panel"><div className="table-toolbar"><div><h2>All invoices <span className="count-pill">{data.total}</span></h2><p>Search and filter processing records</p></div><div className="table-tools"><div className="search-box"><Search size={15}/><input value={search} onChange={e=>setSearch(e.target.value)} onKeyDown={e=>e.key==='Enter'&&(setTerm(search),setPage(1))} placeholder="Search invoices..."/><button aria-label="Search" onClick={()=>{setTerm(search);setPage(1)}}><ArrowRight size={14}/></button></div><label className="filter-select"><Filter size={14}/><select value={status} onChange={e=>{setStatus(e.target.value);setPage(1)}}><option value="">All statuses</option><option value="approved">Approved</option><option value="needs_review">Needs review</option><option value="rejected">Rejected</option><option value="processing">Processing</option></select></label></div></div>
 {error?<ErrorBox message={error}/>:<InvoiceTable items={items} onOpen={onOpen} sortBy={toggleSort}/>}<div className="pagination"><span>Showing {data.total?((page-1)*10+1):0}–{Math.min(page*10,data.total)} of {data.total} invoices</span><div><button disabled={page<=1} onClick={()=>setPage(page-1)}><ChevronLeft size={15}/></button><span className="page-current">{page}</span><button disabled={page>=data.pages} onClick={()=>setPage(page+1)}><ChevronRight size={15}/></button></div></div>
 </section>
}

function InvoiceTable({items,onOpen,compact=false,sortBy}:{items:InvoiceSummary[];onOpen:(id:number)=>void;compact?:boolean;sortBy?:(key:string)=>void}){
 if(!items.length)return <div className="table-empty"><div className="empty-chart-icon"><FileText size={18}/></div><b>No invoices yet</b><span>Uploaded documents and their real decisions will appear here.</span></div>
 return <div className="table-scroll"><table><thead><tr><th><button onClick={()=>sortBy?.('invoice_number')}>INVOICE <ArrowDown size={12}/></button></th><th><button onClick={()=>sortBy?.('vendor_name')}>VENDOR</button></th><th><button onClick={()=>sortBy?.('invoice_date')}>INVOICE DATE</button></th><th><button onClick={()=>sortBy?.('total')}>AMOUNT</button></th>{!compact&&<th>PURCHASE ORDER</th>}<th><button onClick={()=>sortBy?.('status')}>STATUS</button></th><th><button onClick={()=>sortBy?.('created_at')}>PROCESSED</button></th><th></th></tr></thead><tbody>{items.map(item=><tr key={item.id} className="table-row" onClick={()=>onOpen(item.id)}><td><b className="invoice-number">{item.invoice_number||'Missing number'}</b><span className="cell-sub">IQ-{String(item.id).padStart(5,'0')}</span></td><td><span className="vendor-cell"><span className="vendor-mini">{(item.vendor_name||'?').slice(0,1).toUpperCase()}</span>{item.vendor_name||'Unknown vendor'}</span></td><td>{shortDate(item.invoice_date)}</td><td className="amount-cell">{money(item.total,item.currency||'USD')}</td>{!compact&&<td>{item.po_number||<span className="missing-value">Not matched</span>}</td>}<td><StatusBadge status={item.status}/></td><td>{shortDate(item.created_at)}</td><td><button className="row-open" aria-label="Open invoice"><ArrowUpRight size={15}/></button></td></tr>)}</tbody></table></div>
}

function ReviewQueue({onOpen}:{onOpen:(id:number)=>void}){
 const [data,setData]=useState<{items:(InvoiceSummary&{decision_reason:string})[];total:number}>({items:[],total:0});const [error,setError]=useState('')
 useEffect(()=>{request<typeof data>('/review-queue').then(setData).catch(e=>setError(e.message))},[])
 return <><div className="queue-summary"><div className="queue-icon"><CircleAlert size={19}/></div><div><b>{data.total} invoices need attention</b><span>Review the decision evidence before recording an override.</span></div><span className="queue-sla">AP ACTION REQUIRED</span></div><section className="panel table-panel"><div className="table-toolbar"><div><h2>Pending review <span className="count-pill amber-count">{data.total}</span></h2><p>Oldest items are shown first</p></div><div className="queue-key"><i/> Human decision pending</div></div>{error?<ErrorBox message={error}/>:<InvoiceTable items={data.items} onOpen={onOpen}/>}</section></>
}

function UploadWorkspace({onStarted,processingId,invoiceId,events,status,onOpen,onNew}:{onStarted:(id:string,invoiceId:number)=>void;processingId:string|null;invoiceId:number|null;events:StageEvent[];status:string;onOpen:(id:number)=>void;onNew:()=>void}){
 const [dragging,setDragging]=useState(false);const [uploadProgress,setUploadProgress]=useState<number|null>(null);const [error,setError]=useState('');const [filename,setFilename]=useState('');const [samples,setSamples]=useState<{scenario:string;filename:string}[]>([]);const [activeSample,setActiveSample]=useState('')
 const input=useRef<HTMLInputElement>(null)
 useEffect(()=>{request<{items:{scenario:string;filename:string}[]}>('/samples').then(result=>setSamples(result.items)).catch(()=>{})},[])
 const upload=async(file:File)=>{
   setError('');setFilename(file.name);setUploadProgress(0);setActiveSample('')
   if(!file.name.toLowerCase().endsWith('.pdf')){setError('Choose a PDF document.');setUploadProgress(null);return}
   const form=new FormData();form.append('file',file)
   const xhr=new XMLHttpRequest();xhr.open('POST',`${API}/invoices`)
   xhr.upload.onprogress=(event)=>{if(event.lengthComputable)setUploadProgress(Math.round(event.loaded/event.total*100))}
   xhr.onerror=()=>{setError('The API could not be reached. Start the backend and try again.');setUploadProgress(null)}
   xhr.onload=()=>{setUploadProgress(null);if(xhr.status<200||xhr.status>=300){try{setError(JSON.parse(xhr.responseText).detail||'Upload failed.')}catch{setError('Upload failed.')}return}const result=JSON.parse(xhr.responseText);onStarted(result.processing_id,result.invoice_id)}
   xhr.send(form)
 }
 const loadSample=async(scenario:string)=>{
   try{setActiveSample(scenario);const response=await fetch(`${API}/samples/${scenario}`);if(!response.ok)throw new Error('Could not fetch sample PDF');const blob=await response.blob();const sample=samples.find(item=>item.scenario===scenario);const file=new File([blob],sample?.filename||`${scenario}.pdf`,{type:'application/pdf'});await upload(file);setActiveSample(scenario)}catch(e){setError(e instanceof Error?e.message:'Sample download failed')}
 }
 const stageMap=new Map<string,StageEvent>();events.forEach(event=>stageMap.set(event.stage,event))
 return <div className="upload-layout">
  <div className="upload-main-column">
   {!processingId?<>
    <section className={`dropzone ${dragging?'dragging':''}`} onDragOver={e=>{e.preventDefault();setDragging(true)}} onDragLeave={()=>setDragging(false)} onDrop={e=>{e.preventDefault();setDragging(false);if(e.dataTransfer.files[0])upload(e.dataTransfer.files[0])}} onClick={()=>input.current?.click()}>
      <div className="upload-symbol"><Upload size={22}/></div><h2>Drop your invoice PDF here</h2><p>or <button onClick={e=>{e.stopPropagation();input.current?.click()}}>browse files</button> from your computer</p><span className="file-limit">PDF only <i/> Up to 15 MB</span><input ref={input} type="file" accept="application/pdf,.pdf" hidden onChange={e=>e.target.files?.[0]&&upload(e.target.files[0])}/>
    </section>
    {uploadProgress!==null&&<div className="upload-progress"><div><span>{filename}</span><b>{uploadProgress}%</b></div><div className="progress-track"><i style={{width:`${uploadProgress}%`}}/></div><small>Uploading securely to this workspace</small></div>}
    {error&&<ErrorBox message={error}/>}
    <section className="panel sample-panel"><div className="panel-head"><div><h2>Try a sample invoice</h2><p>Each scenario is a generated PDF processed by the live pipeline.</p></div><span className="sample-count">5 SCENARIOS</span></div><div className="sample-grid">{samples.map(sample=><button className={`sample-card ${activeSample===sample.scenario?'sample-selected':''}`} key={sample.scenario} onClick={()=>loadSample(sample.scenario)} disabled={uploadProgress!==null}><span className={`sample-type ${sample.scenario}`}><FileText size={17}/></span><span><b>{sample.filename.replace(/^\d+-/, '').replace('.pdf','').replaceAll('-',' ')}</b><small>{sampleTitle(sample.scenario)}</small></span><ArrowUpRight size={15}/></button>)}</div></section>
    <div className="upload-privacy"><ShieldCheck size={16}/><span><b>Documents stay in your workspace.</b> Files are stored locally under the configured storage directory and the original is preserved for audit.</span></div>
   </>:<>
    <div className="processing-head"><div><span className={`processing-status ${status==='completed'?'done':status==='failed'?'failed':''}`}><i/>{status==='completed'?'PROCESSING COMPLETE':status==='failed'?'PROCESSING FAILED':'LIVE PROCESSING'}</span><h2>{status==='completed'?'Your invoice has a decision':status==='failed'?'Processing could not complete':'Processing invoice'}</h2><p>{filename||`Processing run ${processingId?.slice(0,8)}`}</p></div><button className="button button-quiet" onClick={onNew}><X size={15}/>New upload</button></div>
    <section className="panel pipeline-panel"><div className="pipeline-header"><div><h3>Processing pipeline</h3><p>Live events from the InvoiceIQ API</p></div><span className="run-id">RUN · {processingId?.slice(0,8).toUpperCase()}</span></div><div className="pipeline-list">{stageOrder.map(([key,label],index)=>{const event=stageMap.get(key);const current=event?.status||'pending';const isRunning=current==='running';return <div className={`pipeline-row ${current==='completed'?'pipeline-complete':''} ${current==='failed'?'pipeline-failed':''}`} key={key}><div className="pipeline-rail"><div className={`pipeline-dot ${current}`}>{current==='completed'?<Check size={13}/>:isRunning?<LoaderCircle size={13} className="spin"/>:<span>{String(index+1).padStart(2,'0')}</span>}</div>{index<stageOrder.length-1&&<i/>}</div><div className="pipeline-copy"><div><b>{label}</b><span className={`pipeline-state ${current}`}>{current==='pending'?'Pending':current==='running'?'Running':current==='completed'?'Completed':current==='failed'?'Failed':''}</span></div>{event&&<p>{event.message}</p>}{event?.details?.fields_found&&<div className="stage-tags">{event.details.fields_found.map((field:string)=><span key={field}>{field.replaceAll('_',' ')}</span>)}</div>}{event?.details?.checks&&<p className="event-detail">{event.details.checks.map((check:any)=>check.message).join(' · ')}</p>}{event?.details?.reasons&&<p className="event-detail">{event.details.reasons.join(' ')}</p>}</div></div>})}</div></section>
    {status==='completed'&&<div className="processing-finish"><div><span>Invoice #{invoiceId}</span><p>Every stage and rule result is saved to the audit history.</p></div><button className="button button-primary" onClick={()=>invoiceId&&onOpen(invoiceId)}>View decision <ArrowRight size={15}/></button></div>}
    {status==='failed'&&<ErrorBox message="The processing run ended with an error. Open invoice history for the recorded failure details."/>}
   </>}
  </div>
  <aside className="upload-side"><section className="panel how-panel"><div className="panel-head"><h2>What happens next</h2><span className="secure-icon"><ShieldCheck size={15}/></span></div><div className="how-steps"><HowStep n="01" title="Extract" text="Read PDF text and capture fields. OCR is used when Tesseract is available."/><HowStep n="02" title="Match" text="Check your vendor master and find the associated purchase order."/><HowStep n="03" title="Validate" text="Run duplicate, PO balance, currency, and arithmetic rules."/><HowStep n="04" title="Decide" text="Approve clean invoices; route exceptions to a person."/></div></section><section className="panel extraction-note"><div className="note-icon"><Sparkles size={16}/></div><div><b>AI with a safety net</b><p>OpenAI extraction is enabled only when <code>OPENAI_API_KEY</code> is configured. Otherwise, InvoiceIQ uses its clearly labeled local parser.</p><span>Financial calculations always run in Python.</span></div></section></aside>
 </div>
}
function sampleTitle(s:string){return ({clean:'Ready for approval',duplicate:'Same supplier invoice ID',mismatch:'PO balance exception',missing:'Incomplete invoice data',unapproved:'Blocked vendor'} as Record<string,string>)[s]||'PDF test scenario'}
function HowStep({n,title,text}:{n:string;title:string;text:string}){return <div className="how-step"><span>{n}</span><div><b>{title}</b><p>{text}</p></div></div>}

function InvoiceModal({invoice,loading,onClose,onChanged}:{invoice:InvoiceDetail|null;loading:boolean;onClose:()=>void;onChanged:()=>void}){
 const [comment,setComment]=useState('');const [working,setWorking]=useState(false);const [error,setError]=useState('')
 useEffect(()=>{setComment('');setError('')},[invoice?.id])
 const decide=async(decision:'approved'|'rejected')=>{
   if(!invoice)return
   setWorking(true);setError('')
   try{await request(`/invoices/${invoice.id}/review?reviewer=${encodeURIComponent('Alex Rivera')}`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({decision,comment})});onChanged()}
   catch(e){setError(e instanceof Error?e.message:'Could not save decision')}
   finally{setWorking(false)}
 }
 return <div className="modal-backdrop" onMouseDown={e=>e.target===e.currentTarget&&onClose()}><div className="detail-modal"><div className="modal-top"><button className="back-link" onClick={onClose}><ArrowLeft size={15}/>Back to invoices</button><button className="icon-button" onClick={onClose}><X size={18}/></button></div>{loading?<div className="modal-loading"><LoaderCircle className="spin"/>Loading invoice evidence…</div>:invoice&&<>
  <div className="detail-heading"><div><div className="detail-kicker">INVOICE IQ-{String(invoice.id).padStart(5,'0')}</div><h2>{invoice.vendor_name||'Unknown vendor'}</h2><p>{invoice.invoice_number||'Invoice number missing'} <span>·</span> Processed {shortDate(invoice.created_at)}</p></div><StatusBadge status={invoice.status}/></div>
  <div className="detail-content"><div className="detail-main">
   <section className="detail-section"><div className="detail-section-head"><div><h3>Invoice document</h3><p>{invoice.original_filename}</p></div><a className="button button-quiet button-small" href={invoice.file_url} target="_blank" rel="noreferrer"><ArrowDownToLine size={14}/>Open PDF</a></div><iframe className="pdf-frame" src={`${invoice.file_url}#toolbar=0&view=FitH`} title="Original invoice PDF"/></section>
   <section className="detail-section"><div className="detail-section-head"><div><h3>Extracted information</h3><p>Method and confidence recorded for audit</p></div><span className="method-chip"><Sparkles size={13}/>{invoice.extraction_method==='openai_structured'?'OpenAI extraction':'Local extraction'}</span></div><div className="extracted-grid"><DetailField label="Vendor" value={invoice.vendor_name}/><DetailField label="Vendor tax ID" value={invoice.vendor_tax_id}/><DetailField label="Invoice number" value={invoice.invoice_number}/><DetailField label="Invoice date" value={shortDate(invoice.invoice_date)}/><DetailField label="Due date" value={shortDate(invoice.due_date)}/><DetailField label="Purchase order" value={invoice.po_number}/><DetailField label="Currency" value={invoice.currency}/><DetailField label="Extraction confidence" value={invoice.extraction_confidence==null?'—':`${Math.round(invoice.extraction_confidence*100)}%`}/></div><SourceEvidence data={invoice.extracted_data}/>{invoice.line_items.length>0&&<div className="detail-lines"><div className="line-head"><span>DESCRIPTION</span><span>QTY</span><span>UNIT</span><span>AMOUNT</span></div>{invoice.line_items.map((line,index)=><div className="line-row" key={index}><span>{line.description}</span><span>{line.quantity??'—'}</span><span>{money(line.unit_price,invoice.currency||'USD')}</span><b>{money(line.amount,invoice.currency||'USD')}</b></div>)}</div>}<div className="totals-block"><span>Subtotal <b>{money(invoice.subtotal,invoice.currency||'USD')}</b></span><span>Tax {invoice.tax_rate!=null&&`(${invoice.tax_rate}%)`} <b>{money(invoice.tax_amount,invoice.currency||'USD')}</b></span><span className="grand-total">Invoice total <b>{money(invoice.total,invoice.currency||'USD')}</b></span></div></section>
   <section className="detail-section"><div className="detail-section-head"><div><h3>Financial validation</h3><p>Calculated deterministically by the backend</p></div><ShieldCheck size={16} className="muted-icon"/></div>{invoice.financial_checks.length?<div className="financial-list">{invoice.financial_checks.map((check:any,index:number)=><div className={`financial-row ${check.passed===false?'financial-fail':check.passed===null?'financial-unknown':''}`} key={index}><span className="financial-mark">{check.passed===false?'!':check.passed===null?'–':'✓'}</span><div><b>{check.rule.replaceAll('_',' ')}</b><p>{check.message}</p>{financialEvidence(check,invoice.currency||'USD')&&<small>{financialEvidence(check,invoice.currency||'USD')}</small>}</div></div>)}</div>:<p className="subtle-copy">Validation results are not available yet.</p>}</section>
   <section className="detail-section"><div className="detail-section-head"><div><h3>Processing timeline</h3><p>Persisted events from this run</p></div><span className="run-chip">{invoice.processing_id.slice(0,8).toUpperCase()}</span></div><div className="timeline">{invoice.processing_events.map(event=><div className="timeline-item" key={event.id}><i className={event.status}/><div><b>{event.stage.replaceAll('_',' ')}</b><p>{event.message}</p><time>{event.created_at?new Date(event.created_at).toLocaleTimeString([], {hour:'2-digit',minute:'2-digit'}):''}</time></div></div>)}</div></section>
  </div><aside className="detail-aside">
   <section className="decision-card"><div className="decision-card-top"><span>DECISION</span><StatusBadge status={invoice.status}/></div><p className="decision-reason">{invoice.decision_reason||'Decision has not been recorded yet.'}</p><div className="rules-list">{invoice.decision?.rules_triggered?.map((rule:string)=><span key={rule}>{rule.replaceAll('_',' ')}</span>)}</div><div className="next-action"><b>Recommended next action</b><p>{invoice.recommended_action||'Review the captured fields and validation checks.'}</p></div></section>
   {invoice.purchase_order&&<section className="aside-card"><div className="aside-card-title"><h3>Matched purchase order</h3><span>{invoice.purchase_order.number}</span></div><div className="po-total"><small>PO TOTAL</small><b>{money(invoice.purchase_order.total_amount,invoice.purchase_order.currency)}</b></div><div className="po-vendor"><Users size={14}/>{invoice.purchase_order.vendor_name}</div><div className="po-lines">{invoice.purchase_order.lines.map((line:any,index:number)=><div key={index}><span>{line.description}</span><b>{money(line.amount,invoice.purchase_order.currency)}</b></div>)}</div></section>}
   <section className="aside-card audit-card"><div className="aside-card-title"><h3>Audit history</h3><span>{invoice.audit_logs.length} entries</span></div>{invoice.audit_logs.map((log:any,index:number)=><div className="audit-entry" key={index}><i/><div><b>{log.action.replaceAll('_',' ')}</b><span>{log.actor} · {log.created_at?shortDate(log.created_at):''}</span><p>{log.reason}</p></div></div>)}</section>
   {invoice.status==='needs_review'&&<section className="review-action-card"><div className="review-action-title"><CircleAlert size={16}/><b>Record reviewer decision</b></div><label>Reason / comment</label><textarea value={comment} onChange={e=>setComment(e.target.value)} placeholder="Explain the evidence or override reason…"/><div className="review-buttons"><button disabled={working||comment.trim().length<3} onClick={()=>decide('rejected')} className="button button-reject">Reject</button><button disabled={working||comment.trim().length<3} onClick={()=>decide('approved')} className="button button-approve">{working?<LoaderCircle className="spin" size={14}/>:<Check size={14}/>}Approve</button></div>{error&&<p className="inline-error">{error}</p>}</section>}
  </aside></div>
  </>}</div></div>
}
function DetailField({label,value}:{label:string;value:string|null|undefined}){return <div><span>{label}</span><b>{value||'—'}</b></div>}
function SourceEvidence({data}:{data:Record<string,any>}){
 const snippets=Object.entries(data.source_snippets||{}).filter(([,value])=>typeof value==='string'&&value)
 if(!snippets.length)return null
 return <details className="source-evidence"><summary>Source text and field confidence</summary><div>{snippets.map(([field,snippet])=><section key={field}><b>{field.replaceAll('_',' ')}</b><span>{String(snippet)}</span><small>{Math.round(((data.field_confidence||{})[field]||0)*100)}% confidence</small></section>)}</div></details>
}
function financialEvidence(check:any,currency:string):string|null{
 if(check.rule==='po_remaining_balance')return `Invoice ${money(check.invoice_total,currency)} · remaining before invoice ${money(check.remaining_before_invoice,currency)} · prior approved ${money(check.previously_approved,currency)}`
 if(check.rule==='subtotal_tax_total'){if(check.passed===null)return 'Calculation unavailable because one or more amount fields were missing.';return `Subtotal ${money(check.subtotal,currency)} + tax ${money(check.tax_amount,currency)} = ${money((check.subtotal??0)+(check.tax_amount??0),currency)} · invoice total ${money(check.invoice_total,currency)}`}
 if(check.rule==='line_item_calculation')return `${check.quantity} × ${money(check.unit_price,currency)} = ${money(check.calculated_amount,currency)} · stated ${money(check.line_amount,currency)}`
 if(check.rule==='currency_match')return `Invoice currency ${check.invoice_currency||'—'} · PO currency ${check.po_currency||'—'}`
 return null
}
function ErrorBox({message}:{message:string}){return <div className="error-box"><CircleAlert size={16}/><span>{message}</span></div>}
