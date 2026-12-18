import { useCallback, useEffect, useState, type FormEvent } from "react";
import { aiApi, type AiStatus } from "../api/ai";
import { ApiError } from "../api/client";
import { createImport, knowledgeApi, listImports, retryImport, uploadFile, waitForImport } from "../api/modules";
import { useAuth } from "../auth/AuthContext";
import { CollectionPicker } from "../components/CollectionPicker";
import { DocumentCompare } from "../components/DocumentCompare";
import { DocumentDetails } from "../components/DocumentDetails";
import { DocumentEditor } from "../components/DocumentEditor";
import { DocumentReader, type OpenSource } from "../components/DocumentReader";
import { DocumentSummaries } from "../components/DocumentSummaries";
import { Busy, Empty, FieldError, Notice, Status, readableDate } from "../components/ModuleUi";
import { documentIdFromHash, pageFromHash, quoteFor, sourceHref } from "../lib/route";
import type { DocumentCollection, ImportJob, KnowledgeDocument, KnowledgeDocumentDetail } from "../module-types";

const messageOf=(error:unknown)=>error instanceof ApiError||error instanceof Error?error.message:"The Knowledge request failed.";

/** Reads which page and quote a source link asked for. */
function openSource():OpenSource|null{const page=pageFromHash(window.location.hash),quote=quoteFor(window.location.hash);return page||quote?{page,quote}:null;}

export function KnowledgePage(){
  const {token}=useAuth();
  const [source,setSource]=useState<OpenSource|null>(openSource);
  const [collections,setCollections]=useState<DocumentCollection[]>([]),[collectionId,setCollectionId]=useState<number|null>(null),[editing,setEditing]=useState(false),[ai,setAi]=useState<AiStatus|null>(null);
  const [documents,setDocuments]=useState<KnowledgeDocument[]>([]),[selectedId,setSelectedId]=useState<number|null>(()=>documentIdFromHash(window.location.hash));
  const [detail,setDetail]=useState<KnowledgeDocumentDetail|null>(null),[failedId,setFailedId]=useState<number|null>(null),[attempt,setAttempt]=useState(0);
  const [imports,setImports]=useState<ImportJob[]>([]),[search,setSearch]=useState(""),[loading,setLoading]=useState(true),[busy,setBusy]=useState(""),[error,setError]=useState(""),[success,setSuccess]=useState("");
  const [file,setFile]=useState<File|null>(null),[title,setTitle]=useState(""),[description,setDescription]=useState(""),[tags,setTags]=useState("");

  const load=useCallback(async()=>{if(!token)return;setLoading(true);setError("");try{const [docs,jobs,groups]=await Promise.all([knowledgeApi.list(token,search,collectionId),listImports(token,"knowledge"),knowledgeApi.collections(token)]);setDocuments(docs);setCollections(groups);setImports(jobs);setSelectedId(current=>current??docs[0]?.id??null);}catch(e){setError(messageOf(e));}finally{setLoading(false);}},[token,search,collectionId]);
  useEffect(()=>{void load();},[load]);
  useEffect(()=>{if(token)aiApi.status(token).then(setAi).catch(()=>setAi(null));},[token]);
  useEffect(()=>{const follow=()=>{const id=documentIdFromHash(window.location.hash);if(id){setSelectedId(id);setSource(openSource());}};window.addEventListener("hashchange",follow);return()=>window.removeEventListener("hashchange",follow);},[]);
  useEffect(()=>{setEditing(false);setDetail(null);setFailedId(null);if(!token||!selectedId)return;setError("");let active=true;knowledgeApi.detail(token,selectedId).then(d=>{if(active)setDetail(d);}).catch(e=>{if(active){setError(messageOf(e));setFailedId(selectedId);}});return()=>{active=false};},[token,selectedId,attempt]);
  const refresh=()=>{void load();if(failedId)setAttempt(value=>value+1);};
  const select=(id:number)=>{window.location.hash=sourceHref(id,null);setSource(null);setSelectedId(id);};
  const flash=(value:string)=>{setSuccess(value);window.setTimeout(()=>setSuccess(""),3500)};

  async function importDocument(event:FormEvent){event.preventDefault();if(!token||!file)return;setBusy("Uploading and extracting your document…");setError("");try{const stored=await uploadFile(token,file);const created=await createImport(token,stored.id,"knowledge");const ready=await waitForImport(token,created.id,job=>setBusy(`Import status: ${job.status.replaceAll("_"," ")}…`));if(ready.status==="failed")throw new Error(ready.failure_reason||"Document extraction failed.");const document=await knowledgeApi.createFromImport(token,ready.id,{title:title.trim()||undefined,description:description.trim()||undefined,tags:tags.split(",").map(v=>v.trim()).filter(Boolean)});setFile(null);setTitle("");setDescription("");setTags("");await load();select(document.id);flash("Document added to Knowledge.");}catch(e){setError(messageOf(e));}finally{setBusy("");}}
  async function convertExisting(job:ImportJob){if(!token)return;setBusy("Adding completed extraction to Knowledge…");setError("");try{const document=await knowledgeApi.createFromImport(token,job.id,{tags:[]});await load();select(document.id);flash("Import added to Knowledge.");}catch(e){setError(messageOf(e));}finally{setBusy("");}}
  async function retry(job:ImportJob){if(!token)return;setBusy("Retrying extraction…");try{const restarted=await retryImport(token,job.id);await waitForImport(token,restarted.id,updated=>setBusy(`Import status: ${updated.status.replaceAll("_"," ")}…`));await load();flash("Retry finished. Review its latest status.");}catch(e){setError(messageOf(e));}finally{setBusy("");}}
  async function refreshDetail(){if(!token||!detail)return;try{setDetail(await knowledgeApi.detail(token,detail.id));await load();}catch(e){setError(messageOf(e));}}
  const aiReady=!!ai?.available&&ai.consented;
  async function removeDocument(){if(!token||!detail||!window.confirm(`Delete “${detail.title}” from Knowledge? The shared file remains available, but its summaries, details and any saved answers that quote it are deleted too.`))return;setBusy("Deleting document…");try{await knowledgeApi.remove(token,detail.id);window.location.hash="#/knowledge";setSelectedId(null);await load();flash("Knowledge document deleted.");}catch(e){setError(messageOf(e));}finally{setBusy("");}}

  return <section className="module-workspace knowledge-workspace">
    <header className="page-heading compact"><div><p className="eyebrow">NEXUS KNOWLEDGE</p><h1>Your document workspace</h1><p>Upload, review extracted text, create focused summaries and keep sources organized.</p></div><span className="status-pill"><i/> {documents.length} {documents.length===1?"document":"documents"}</span></header>
    <FieldError message={error}/>{success&&<Notice kind="success">{success}</Notice>}{busy&&<Busy label={busy}/>}
    <div className="workspace-grid">
      <aside className="panel workspace-sidebar">
        <div className="panel-heading"><h2>Library</h2><button className="icon-button" onClick={refresh} aria-label="Refresh">↻</button></div>
        {token&&<CollectionPicker token={token} collections={collections} selected={collectionId} onSelect={setCollectionId} onChanged={load}/>}
        <input aria-label="Search documents" placeholder="Search titles" value={search} onChange={e=>setSearch(e.target.value)}/>
        {loading?<Busy/>:documents.length===0?<Empty>{search||collectionId?"No documents match.":"No saved documents yet. Import one first."}</Empty>:<div className="record-list">{documents.map(doc=><button className={selectedId===doc.id?"record-row active":"record-row"} key={doc.id} onClick={()=>select(doc.id)}><strong>{doc.title}</strong><small>{doc.tags.length?doc.tags.join(" · "):doc.extraction_method}</small><span>{readableDate(doc.created_at)}</span></button>)}</div>}
      </aside>
      <div className="workspace-main">
        <form className="panel module-form" onSubmit={importDocument}><div className="panel-heading"><div><p className="eyebrow">NEW SOURCE</p><h2>Import a document</h2></div></div>
          <label><span>File</span><input type="file" required onChange={e=>setFile(e.target.files?.[0]||null)} accept=".pdf,.docx,.xlsx,.csv,.txt,.md,.png,.jpg,.jpeg"/></label>
          <div className="form-grid two"><label><span>Title (optional)</span><input value={title} maxLength={255} onChange={e=>setTitle(e.target.value)} placeholder="Uses filename when blank"/></label><label><span>Tags</span><input value={tags} onChange={e=>setTags(e.target.value)} placeholder="python, backend"/></label></div>
          <label><span>Description (optional)</span><textarea value={description} maxLength={2000} onChange={e=>setDescription(e.target.value)} rows={2}/></label>
          <button className="primary-button" disabled={!file||!!busy}>Upload and extract</button>
        </form>
        {detail?<div className="panel detail-panel"><div className="detail-title"><div><p className="eyebrow">SELECTED DOCUMENT</p><h2>{detail.title}</h2></div><div className="action-row"><button className="secondary-button" onClick={()=>setEditing(!editing)}>Edit</button><button className="danger-button" onClick={removeDocument}>Delete</button></div></div>
          <div className="meta-row"><span>{detail.page_count?`${detail.page_count} ${detail.page_count === 1 ? "page" : "pages"}`:"Page count unavailable"}</span><span>{detail.extraction_method}</span><span>{detail.extracted_text.length.toLocaleString()} characters</span>{detail.tags.map(tag=><span key={tag}>{tag}</span>)}</div>
          {detail.description&&<p>{detail.description}</p>}
          {token&&<div key={detail.id}>
            {editing&&<DocumentEditor token={token} document={detail} collections={collections} onSaved={refreshDetail} onClose={()=>setEditing(false)}/>}
            <DocumentReader token={token} documentId={detail.id} source={detail.id===selectedId?source:null}/>
            {ai&&!aiReady&&<p className="ai-hint">{ai.available?<>Local AI can write summaries with sources and find dates and amounts. <a href="#/profile">Allow it in your profile</a>.</>:`${ai.message} Basic summaries and comparison still work.`}</p>}
            <DocumentSummaries token={token} documentId={detail.id} aiReady={aiReady}/>
            <DocumentDetails token={token} documentId={detail.id} aiReady={aiReady} onTagAdded={()=>void refreshDetail()}/>
            <DocumentCompare token={token} documentId={detail.id} aiReady={aiReady}/>
          </div>}
        </div>:<div className="panel">{selectedId&&failedId!==selectedId?<Busy label="Opening the document…"/>:<Empty>{failedId?"This document could not be opened. Choose another one, or refresh the library to try again.":"Select a document to read it and create summaries."}</Empty>}</div>}
        <div className="panel"><div className="panel-heading"><div><p className="eyebrow">PROCESSING</p><h2>Recent Knowledge imports</h2></div></div>{imports.length===0?<Empty>No import jobs yet.</Empty>:<div className="compact-list">{imports.slice(0,8).map(job=><div key={job.id}><div><strong>Import from {documents.find(d=>d.import_job_id===job.id)?.title||`uploaded file`}</strong><small>{job.extraction_method||"Waiting for extraction"}</small>{job.warnings.map(w=><em key={w}>{w}</em>)}{job.failure_reason&&<em>{job.failure_reason}</em>}</div><Status value={job.status}/>{job.status==="failed"&&<button className="secondary-button" onClick={()=>void retry(job)}>Retry</button>}{job.status==="awaiting_review"&&!documents.some(d=>d.import_job_id===job.id)&&<button className="secondary-button" onClick={()=>void convertExisting(job)}>Add to Knowledge</button>}</div>)}</div>}</div>
      </div>
    </div>
  </section>;
}
