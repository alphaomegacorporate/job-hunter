const state={jobs:[],reports:[],sources:[],applications:{},prospects:[],prospectStats:{},prospectCountries:{},view:"overview",status:{},profile:{},usingLegacy:false};

const $=s=>document.querySelector(s);

const escapeHtml=value=>String(value??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));

const safeHref=value=>{try{const u=new URL(value,location.origin);
return ["http:","https:"].includes(u.protocol)?u.href:"#"}catch{return "#"}};

const priority={Luxembourg:0,France:1,Belgique:1,Suisse:1,Portugal:1,Espagne:1,Italie:1,Europe:2,Canada:3,Remote:4,Worldwide:5};
let activeFollowupJob=null;

function sortedJobs(){return [...state.jobs].sort((a,b)=>(priority[a.lieu_principal]??6)-(priority[b.lieu_principal]??6)||(a.type==="FREELANCE"?-1:1)-(b.type==="FREELANCE"?-1:1)||Number(b.score||0)-Number(a.score||0))}
function showNotice(message,error=false){const el=$("#notice");
el.textContent=message;
el.classList.toggle("error",error);
el.hidden=false;
window.clearTimeout(showNotice.timer);
showNotice.timer=window.setTimeout(()=>el.hidden=true,7000)}
function setView(view){state.view=view;
document.querySelectorAll(".nav-link").forEach(b=>b.classList.toggle("active",b.dataset.view===view));
document.querySelectorAll(".view").forEach(s=>s.classList.toggle("active-view",s.id===`${view}-view`));
const config={overview:["TABLEAU DE BORD","Vos prochaines opportunités"],opportunities:["VOTRE SÉLECTION","Opportunités"],prospects:["DÉVELOPPEMENT COMMERCIAL","Prospects web"],conferences:["VEILLE ÉVÉNEMENTIELLE","Conférences"],applications:["VOTRE PARCOURS","Suivi des candidatures"],reports:["VOS EXPORTS","Rapports"],sources:["COUVERTURE","Sources de veille"]}[view];
$("#page-eyebrow").textContent=config[0];
$("#page-title").textContent=config[1];
if(view==="opportunities")renderJobs();
if(view==="prospects")renderProspects();
if(view==="conferences")loadConferences().catch(error=>conferenceMessage(error.message));
if(view==="applications")renderApplications();
if(view==="reports")renderReports();
if(view==="sources")renderSources();
window.scrollTo({top:0,behavior:"smooth"})}
function prospectMarkup(row){const name=escapeHtml(row.name||"Entreprise"),sector=escapeHtml(String(row.category||"entreprise").replaceAll(":"," · ")),place=escapeHtml([row.city,row.country].filter(Boolean).join(", ")),siteLabels={non_renseigne:"Aucun site référencé · à vérifier",inaccessible:"Site inaccessible au contrôle",site_actif:"Site actif",à_vérifier:"Site à vérifier"},site=siteLabels[row.website_status]||"Site à vérifier",score=Number(row.potential_score||0),reasons=(row.score_reasons||[]).slice(0,3).map(escapeHtml).join(" · "),facts=Object.entries(row.business_details||{}).map(([label,value])=>`<span><strong>${escapeHtml(label)} :</strong> ${escapeHtml(value)}</span>`).join(" · "),draft=escapeHtml(row.outreach_draft||""),source=safeHref(row.source_url),search=safeHref(row.search_url),website=row.website?safeHref(row.website):"#";
return `<article class="prospect-card" data-prospect-id="${escapeHtml(row.id)}"><div class="prospect-card-main"><div class="prospect-card-title"><div><p class="eyebrow">${sector}</p><h3>${name}</h3><p class="prospect-location">${place||"Localisation non renseignée"}</p></div><div class="prospect-score"><strong>${score}</strong><span>/100</span><small>potentiel commercial</small></div></div><div class="prospect-tags"><span class="prospect-site ${row.website_status==="site_actif"?"site-active":""}">${escapeHtml(site)}</span><span class="prospect-status">${escapeHtml(row.status||"new")}</span></div><p class="prospect-offer"><strong>Piste de service :</strong> ${escapeHtml(row.recommended_offer||"Site vitrine professionnel")}</p>${facts?`<p class="prospect-reasons"><strong>Informations publiques :</strong> ${facts}</p>`:""}<p class="prospect-reasons">${reasons}</p><div class="prospect-links"><a href="${source}" target="_blank" rel="noopener noreferrer">Fiche OpenStreetMap</a><a href="${search}" target="_blank" rel="noopener noreferrer">Vérifier le site</a>${row.website?`<a href="${website}" target="_blank" rel="noopener noreferrer">Ouvrir le site</a>`:""}</div><details class="prospect-draft"><summary>Voir le brouillon d’approche</summary><textarea aria-label="Brouillon de message pour ${name}" readonly rows="5">${draft}</textarea></details><div class="prospect-actions"><button class="secondary-button prospect-copy" type="button">Copier le brouillon</button><button class="secondary-button prospect-mark" data-status="qualified" type="button">Garder pour suivi</button><button class="text-button prospect-mark" data-status="not_relevant" type="button">Écarter</button></div></div></article>`}
function renderProspects(){const query=(document.querySelector("#prospect-search")?.value||"").trim().toLowerCase(),country=document.querySelector("#prospect-country-filter")?.value||"",site=document.querySelector("#prospect-site-filter")?.value||"";
const countries=Object.entries(state.prospectCountries||{}),select=document.querySelector("#prospect-country-filter"),current=select?.value||"";
if(select&&select.options.length<=1){countries.forEach(([code,label])=>{const option=document.createElement("option");option.value=code;option.textContent=label;select.append(option)});select.value=current}
const rows=state.prospects.filter(row=>(!country||row.country_code===country)&&(!site||row.website_status===site)&&(!query||`${row.name} ${row.category} ${row.city} ${row.country}`.toLowerCase().includes(query))).sort((a,b)=>Number(b.potential_score||0)-Number(a.potential_score||0));
const stats=state.prospectStats||{};document.querySelector("#prospect-nav-count").textContent=String(stats.eligible_for_digest||0);
document.querySelector("#prospect-metrics").innerHTML=`<div><strong>${stats.total||0}</strong><span>entreprises recensées</span></div><div><strong>${stats.website_not_listed||0}</strong><span>sans site référencé</span></div><div><strong>${stats.eligible_for_digest||0}</strong><span>éligibles au prochain digest</span></div><div><strong>${stats.sent_today||0}/5</strong><span>envoyées aujourd’hui sur Telegram</span></div>${stats.last_scan_error?`<p class="prospect-scan-error" role="status">Dernier scan (${escapeHtml(stats.last_scan_country||"")}) en échec : ${escapeHtml(stats.last_scan_error)}</p>`:""}`;
document.querySelector("#prospect-list").innerHTML=rows.length?rows.map(prospectMarkup).join(""):`<div class="empty-state">${state.prospects.length?"Aucun prospect ne correspond à ces filtres.":"Aucun prospect enregistré. Lance un scan pour démarrer, puis vérifie les entreprises avant de les contacter."}</div>`;
document.querySelectorAll(".prospect-copy").forEach(button=>button.addEventListener("click",async()=>{const text=button.closest(".prospect-card").querySelector(".prospect-draft textarea").value;try{await navigator.clipboard.writeText(text);showNotice("Brouillon copié; personnalise-le avant tout contact.")}catch{showNotice("Le presse-papiers n’est pas disponible dans ce contexte.",true)}}));
document.querySelectorAll(".prospect-mark").forEach(button=>button.addEventListener("click",async()=>{const card=button.closest(".prospect-card"),row=state.prospects.find(item=>item.id===card.dataset.prospectId);try{const response=await fetch("/api/prospects/action",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({prospect_id:row.id,status:button.dataset.status})});if(!response.ok)throw Error();row.status=button.dataset.status;renderProspects();showNotice(button.dataset.status==="qualified"?"Prospect ajouté à ton suivi.":"Prospect écarté.")}catch{showNotice("Impossible d’enregistrer le statut du prospect.",true)}}))}
function jobMarkup(job,index){const title=escapeHtml(job.title||"Offre sans titre"),source=escapeHtml(job.source||"Source inconnue"),link=safeHref(job.link||"#"),location=escapeHtml(job.lieu_principal||(job.archived?"Lieu non renseigné":"International / Non précisé")),zones=escapeHtml(job.zones_detectees||""),kind=job.archived?"Type non renseigné":job.type==="FREELANCE"?"FREELANCE":"EMPLOI / CDI",score=job.archived?"—":String(job.score||0),adem=job.adem_label?`<span class="adem-badge">${escapeHtml(job.adem_label)}</span>`:"",fit=Number(job.cv_match_percent||0),fitBadge=job.archived?"":`<span class="cv-fit" title="${escapeHtml(job.cv_match_reasons||"Correspondance calculée sur le CV")}">CV ${fit}%</span>`,category=job.source_category||"Employeur direct",sourceBadge=category.includes("Agence")||category.includes("Cabinet")||category==="LinkedIn"?`<span class="source-category">${escapeHtml(category)}</span>`:"",application=state.applications[job.id]?.status||"À examiner",updated=state.applications[job.id]?.updated_at,statusDate=updated?`<small class="application-updated">Suivi modifié ${escapeHtml(new Date(updated).toLocaleDateString("fr-FR"))}</small>`:"",statuses=["À examiner","Favori","Candidature préparée","Candidature envoyée","Entretien","Refus"];
return `<article class="job-row"><div class="job-main"><a class="job-title" href="${link}" target="_blank" rel="noopener noreferrer">${title}</a><span class="job-source">${source}</span>${fitBadge}${job.fast_track_label?`<span class="fast-track-badge">⚡ FAST-TRACK (&lt; 24 h)</span>`:""}${job.freshness_tag?`<span class="freshness-badge">${escapeHtml(job.freshness_tag)}</span>`:""}${sourceBadge}${adem}${statusDate}</div><div class="job-location">${location}<span class="job-zones">${zones}</span></div><span class="job-kind ${kind==="FREELANCE"?"freelance":""}">${kind}</span><span class="score" aria-label="Score de priorité ${escapeHtml(score)}">${escapeHtml(score)}</span><div class="row-actions"><select class="application-status" data-job-id="${escapeHtml(job.id)}" aria-label="Statut de candidature pour ${title}">${statuses.map(s=>`<option${s===application?" selected":""}>${s}</option>`).join("")}</select><button class="pack-action" data-job-id="${escapeHtml(job.id)}" type="button" title="Préparer le dossier complet">Pack</button><button class="icon-action draft-action" data-index="${index}" aria-label="Préparer un message pour ${title}" title="Préparer un message"><svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="5" width="18" height="14" rx="2"/><path d="m4 7 8 6 8-6"/></svg></button><a class="icon-action" href="${link}" target="_blank" rel="noopener noreferrer" aria-label="Ouvrir l'offre ${title}" title="Ouvrir l'offre"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M14 4h6v6M20 4l-9 9"/><path d="M18 13v6a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h6"/></svg></a></div></article>`}
function bindJobActions(container,jobs){container.querySelectorAll(".draft-action").forEach(button=>button.addEventListener("click",()=>openDraft(jobs[Number(button.dataset.index)])));container.querySelectorAll(".application-status").forEach(select=>select.addEventListener("change",async()=>{try{const response=await fetch("/api/applications",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({job_id:select.dataset.jobId,status:select.value})});if(!response.ok)throw Error();state.applications=(await response.json()).applications;showNotice("Statut de candidature enregistré.");renderApplications();if(state.view==="overview")renderOverview();if(state.view==="opportunities")renderJobs()}catch{showNotice("Impossible d’enregistrer le statut. Vérifiez les permissions du dossier.",true)}}))}
function filteredJobs(){const q=$("#search-input").value.trim().toLocaleLowerCase("fr"),loc=$("#location-filter").value,type=$("#type-filter").value,category=$("#category-filter").value,score=Number($("#score-filter").value||0),match=Number($("#match-filter").value||70);
return sortedJobs().filter(j=>{const hay=[j.title,j.company,j.source,j.source_category,j.lieu_principal,j.zones_detectees,j.score_details].join(" ").toLocaleLowerCase("fr");
return (!q||hay.includes(q))&&(!loc||j.zones_detectees.split(", ").includes(loc)||j.lieu_principal===loc)&&(!type||j.type===type)&&(!category||j.source_category===category)&&Number(j.score||0)>=score&&Number(j.cv_match_percent||0)>=match})}
function renderJobs(){const jobs=filteredJobs();
$("#result-count").textContent=`${jobs.length} résultat${jobs.length===1?"":"s"} sur ${state.jobs.length}`;
const node=$("#opportunity-list");
node.innerHTML=jobs.length?jobs.map(jobMarkup).join(""):state.jobs.length?`<div class="empty-state">Aucune offre ne correspond à ces filtres. Modifiez la recherche ou les filtres ci-dessus.</div>`:`<div class="empty-state">Aucune annonce n’a atteint le seuil CV de ${state.status.min_profile_match||70}%. Lancez la veille puis consultez « Sources » pour vérifier la collecte; le seuil se règle avec MIN_PROFILE_MATCH dans .env.</div>`;
bindJobActions(node,jobs)}
function renderOverview(){const jobs=sortedJobs(),freelance=jobs.filter(j=>j.type==="FREELANCE").length,cdi=jobs.length-freelance,lux=jobs.filter(j=>(j.zones_detectees||"").includes("Luxembourg")).length;
$("#metric-total").textContent=jobs.length;
const historical=jobs.filter(j=>j.is_historical).length;
$("#metric-total-label").textContent=historical?historical+" historique"+(historical===1?"":"s"):"opportunités suivies";
$("#metric-freelance").textContent=freelance;
$("#metric-cdi").textContent=cdi;
$("#metric-lux").textContent=lux;
$("#overview-list").innerHTML=jobs.length?jobs.slice(0,8).map(jobMarkup).join(""):`<div class="empty-state">Aucune offre n’atteint le seuil de correspondance CV. Après une collecte, consultez l’onglet Sources pour distinguer un filtre strict d’un site inaccessible.</div>`;
bindJobActions($("#overview-list"),jobs.slice(0,8));
const locations=[...new Set(jobs.flatMap(j=>(j.zones_detectees||"").split(", ")).filter(Boolean))].sort((a,b)=>(priority[a]??6)-(priority[b]??6)||a.localeCompare(b,"fr"));
const select=$("#location-filter"),current=select.value;
select.innerHTML='<option value="">Tous les lieux</option>'+locations.map(l=>`<option value="${escapeHtml(l)}">${escapeHtml(l)}</option>`).join("");
select.value=locations.includes(current)?current:"";
renderJobs()}
function localDateIso(date){return date.getFullYear()+"-"+String(date.getMonth()+1).padStart(2,"0")+"-"+String(date.getDate()).padStart(2,"0")}
function followupDate(record){if(record.next_followup_date)return record.next_followup_date;const value=String(record.updated_at||"").slice(0,10);if(!value)return "";const date=new Date(value+"T12:00:00");let days=0;while(days<5){date.setDate(date.getDate()+1);if(date.getDay()!==0&&date.getDay()!==6)days++}return localDateIso(date)}
function isFollowupDue(record){if(!["Candidature préparée","Candidature envoyée"].includes(record.status))return false;const due=followupDate(record);return Boolean(due&&due<=localDateIso(new Date()))}
function trackedJob(id) {
  const job = state.jobs.find(item => item.id === id);
  const record = state.applications[id];
  return job || (record && {id, archived: true, title: record.title || "Candidature importée",
    link: record.link, source: record.source || "Suivi local"});
}
function renderApplications(){
const stages=["Favori","Candidature préparée","Candidature envoyée","Entretien","Refus"];
const available = new Set(state.jobs.map(job => job.id));
const allTracked = [...sortedJobs(), ...Object.keys(state.applications).filter(id => !available.has(id)).map(trackedJob)]
  .filter(job => stages.includes(state.applications[job.id]?.status));
const filter=$("#application-filter").value;
const due=allTracked.filter(job=>isFollowupDue(state.applications[job.id]));
const tracked=allTracked.filter(job=>{const record=state.applications[job.id];if(filter==="due")return isFollowupDue(record);if(filter==="freelance")return job.type==="FREELANCE";if(filter==="lux")return (job.zones_detectees||"").includes("Luxembourg")||Boolean(job.adem_label);if(filter==="agency")return /agence|cabinet|esn/i.test(job.source_category||"");return true});
const counts=Object.fromEntries(stages.map(s=>[s,allTracked.filter(j=>state.applications[j.id].status===s).length]));
$("#application-nav-count").textContent=allTracked.length;
$("#application-metrics").innerHTML=stages.slice(0,4).map(s=>`<div class="application-metric"><strong>${counts[s]}</strong><span>${escapeHtml(s)}</span></div>`).join("")+`<div class="application-metric ${due.length?"followup-metric-due":""}"><strong>${due.length}</strong><span>À relancer</span></div>`;
$("#application-list").innerHTML=tracked.length?stages.map(stage=>{const group=tracked.filter(j=>state.applications[j.id].status===stage);return `<section class="application-group"><header><h3>${escapeHtml(stage)}</h3><span>${group.length}</span></header><div class="opportunity-list">${group.length?group.map(jobMarkup).join(""):`<p class="application-empty">Aucune offre dans cette étape.</p>`}</div></section>`}).join(""):`<div class="empty-state">${filter==="due"?"Aucune relance arrivée à échéance.":"Aucune candidature dans ce filtre."}<br><button class="text-button pipeline-go" type="button">Voir les opportunités →</button></div>`;
$("#application-list .pipeline-go")?.addEventListener("click",()=>setView("opportunities"));
for(const stage of stages){const group=tracked.filter(j=>state.applications[j.id].status===stage),container=$("#application-list .application-group:nth-child("+(stages.indexOf(stage)+1)+")");if(!container)continue;bindJobActions(container,group);
container?.querySelectorAll(".job-row").forEach((row,index)=>{const job=group[index],record=state.applications[job.id];if(!["Candidature préparée","Candidature envoyée"].includes(record.status))return;const button=document.createElement("button");button.type="button";button.className="followup-action"+(isFollowupDue(record)?" due":"");button.dataset.jobId=job.id;button.textContent=isFollowupDue(record)?"À relancer":"Préparer relance";button.title="Générer un brouillon de relance";row.querySelector(".row-actions")?.prepend(button)})}}
function renderReports(){const list=$("#report-list");
list.innerHTML=state.reports.length?state.reports.map(r=>`<div class="report-row"><span class="file-mark" aria-hidden="true">${escapeHtml(r.kind)}</span><div class="report-name">${escapeHtml(r.name)}</div><span class="report-meta">${escapeHtml(r.modified)} · ${escapeHtml(r.size)}</span><a class="download-link" href="/reports/${encodeURIComponent(r.name)}">Télécharger</a></div>`).join(""):`<div class="empty-state">Aucun rapport disponible pour le moment.</div>`}
function renderSources(){
const list=$("#source-list");
const results=new Map([...String(state.status.last_output||"").matchAll(/SOURCE_RESULT\|([^|]+)\|(OK|ERROR)\|(\d+)/g)].map(m=>[m[1],{ok:m[2]==="OK",count:Number(m[3])}]));
list.innerHTML=state.sources.map(s=>{
const history=s.history;
const result=history?{ok:history.status==="OK",count:history.count}:results.get(s.name),note=String(s.note||"");
const closed=!s.active&&/officiellement fermé/i.test(note);
const sourceLink=s.url?"<a class='source-link' href='"+escapeHtml(safeHref(s.url))+"' target='_blank' rel='noopener noreferrer'>"+escapeHtml(s.name)+"</a>":escapeHtml(s.name);
const label=result?(result.ok?"Réponse · "+result.count+" annonces brutes":"Dernier essai en échec"):(s.active?"Configuré · pas encore testé":closed?"Portail fermé":/EURES/.test(s.name)?"Alerte à créer sur le portail":/ADEM JobBoard/.test(s.name)?"Connexion candidat requise":"Accès restreint");
const stateClass="source-state "+(result&&result.ok?"active " :"")+(result&&!result.ok||closed?"error":"");
const formatAttempt = stamp => new Date(stamp).toLocaleString("fr-FR", {dateStyle:"short",timeStyle:"short"});
const attempts = [history?.success_at && "Dernière réponse le "+formatAttempt(history.success_at),
  history?.failure_at && "Dernier échec le "+formatAttempt(history.failure_at)+" · "+(history.failure_reason||"Source indisponible")].filter(Boolean);
const detail = [note,...attempts].map(text=>"<small class='source-note-inline'>"+escapeHtml(text)+"</small>").join("");
return "<div class='source-row'><span class='source-name'>"+sourceLink+detail+"</span><span class='source-zone'>"+escapeHtml(s.zone)+"</span><span class='"+stateClass+"'>"+escapeHtml(label)+"</span>"+(s.active&&!state.status.demo?"<button class='source-scan' data-source='"+escapeHtml(s.name)+"' type='button'>Tester</button>":"")+"</div>";
}).join("");
list.querySelectorAll(".source-scan").forEach(button=>button.addEventListener("click",()=>startRun(button.dataset.source)));
const active=state.sources.filter(s=>s.active).length;
$("#source-summary").innerHTML="<div><strong>"+state.sources.length+"</strong><span>portails référencés</span></div><div><strong>"+active+"</strong><span>connecteurs configurés</span></div><div><strong>"+(state.status.rss||0)+"</strong><span>flux RSS</span></div><div><strong>"+(state.status.apis||0)+"</strong><span>APIs agrégateurs</span></div><div><strong>"+(state.status.ats||0)+"</strong><span>boards ATS au prochain scan</span></div><div><strong>"+(state.status.luxembourg_ats||0)+"</strong><span>boards ATS priorisés Luxembourg</span></div><div><strong>"+(state.status.html||0)+"</strong><span>cibles HTML configurées</span></div>";
fetch("/api/linkedin-searches").then(response=>response.json()).then(data=>{$("#linkedin-search-list").innerHTML=(data.searches||[]).slice(0,28).map(item=>`<a href="${escapeHtml(safeHref(item.url))}" target="_blank" rel="noopener noreferrer">${escapeHtml(item.term)} · ${escapeHtml(item.location)}</a>`).join("")}).catch(()=>{})}
function openDraft(job){if(!job)return;activeFollowupJob=null;$("#save-followup").hidden=true;$("#mark-followup-sent").hidden=true;
$("#followup-date-field").hidden=true;$("#save-followup-date").hidden=true;
const subject=job.email_subject||`Candidature — ${job.title}`;
const profile=state.profile;
const signature=[profile.name,profile.phone,profile.email,profile.linkedin,profile.github,profile.website].filter(Boolean).join("\n");
const matchedSkills=(job.cv_match_skills||"").split(",").map(s=>s.trim()).filter(Boolean).slice(0,6).join(", ")||"développement full-stack et mobile, APIs REST et sécurité applicative";
const personalizedFallback=`Bonjour,\n\nJe vous contacte au sujet de l'offre « ${job.title} » publiée par ${job.source}. Les éléments les plus proches de votre besoin dans mon parcours sont : ${matchedSkills}. J'ai notamment développé des applications web et mobiles et des APIs REST sécurisées, et mis en place des pipelines CI/CD. Je serais heureux d'échanger sur la manière dont cette expérience peut contribuer à votre équipe.\n\nOffre : ${job.link}\n\nCordialement,\n${signature||"[Votre nom]"}${profile.cv_available?"\n\nMon CV est joint à ce message.":""}`;
const body=job.email_draft&&!job.email_draft.includes("[Votre nom]")?job.email_draft:personalizedFallback;
$("#draft-to").value=(job.contact_emails||"").split(",")[0].trim();
$("#draft-subject").value=subject;
$("#draft-body").value=body;
$("#cv-download").hidden=!profile.cv_available;
const update=()=>{$("#mailto-link").href=`mailto:${encodeURIComponent($("#draft-to").value.trim())}?subject=${encodeURIComponent($("#draft-subject").value)}&body=${encodeURIComponent($("#draft-body").value)}`};
["#draft-to","#draft-subject","#draft-body"].forEach(sel=>$(sel).oninput=update);
update();
$("#draft-dialog").showModal()}
function openFollowup(job){if(!job)return;activeFollowupJob=job;const record=state.applications[job.id]||{},contact=record.recruiter_contact||{},skills=(job.cv_match_skills||"").split(",").map(x=>x.trim()).filter(Boolean).slice(0,3).join(", ")||"développement web et APIs",adem=job.adem_label&&String(job.zones_detectees||"").includes("Luxembourg")?" La procédure accélérée ADEM peut être une piste à vérifier avec l’employeur pour un poste luxembourgeois en métier en pénurie.":"";
const company=job.company||(!job.archived&&job.source)||"";
const body=record.followup_draft||("Bonjour"+(contact.name?" "+contact.name:"")+",\n\nJe me permets de revenir vers vous au sujet du poste « "+job.title+" »"+(company?" chez "+company:"")+". Je reste intéressé par cette opportunité; mon expérience en "+skills+" pourrait contribuer aux besoins de l’équipe. Je serais disponible pour échanger et répondre à vos questions."+adem+"\n\nMerci pour votre temps.\n\nCordialement,\n"+(state.profile.name||"[Votre nom]"));
$("#draft-to").value=contact.email||"";$("#draft-subject").value="Suivi de candidature — "+job.title;$("#draft-body").value=body;$("#cv-download").hidden=true;$("#save-followup").hidden=false;$("#mark-followup-sent").hidden=false;
$("#followup-date").value=followupDate(record);
$("#followup-date-field").hidden=false;$("#save-followup-date").hidden=false;
const update=()=>{$("#mailto-link").href="mailto:"+encodeURIComponent($("#draft-to").value.trim())+"?subject="+encodeURIComponent($("#draft-subject").value)+"&body="+encodeURIComponent($("#draft-body").value)};["#draft-to","#draft-subject","#draft-body"].forEach(sel=>$(sel).oninput=update);update();$("#draft-dialog").showModal()}
let activePackJob=null;
async function openPack(job){if(!job)return;
try{const response=await fetch("/api/packs",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({job_id:job.id})});const data=await response.json();if(!response.ok)throw Error(data.message||"Le dossier n’a pas pu être créé.");
activePackJob=job;state.applications=data.applications||state.applications;
const appRecord=state.applications[job.id]||{},contact=appRecord.recruiter_contact||{};
$("#recruiter-name").value=contact.name||"";$("#recruiter-role").value=contact.role||"";$("#recruiter-email").value=contact.email||"";$("#recruiter-channel").value=contact.channel||"";$("#recruiter-last-contact").value=contact.last_contact||"";$("#application-notes").value=appRecord.notes||"";
const names={"pitch_et_lettre.md":"Lettre / proposition","resume_cv_highlights.md":"Points CV à remonter","fiche_entretien.md":"Préparation entretien"};
const box=$("#pack-documents");box.replaceChildren();
Object.entries(data.files||{}).forEach(([name,content])=>{const section=document.createElement("section");section.className="pack-document";const header=document.createElement("header"),title=document.createElement("strong"),download=document.createElement("a"),area=document.createElement("textarea"),copy=document.createElement("button");
title.textContent=names[name]||name;download.textContent="Télécharger";download.href=data.downloads[name]||"#";download.download=name;area.value=content;area.dataset.packFile=name;area.setAttribute("aria-label",names[name]||name);copy.type="button";copy.className="secondary-button";copy.textContent="Copier";copy.addEventListener("click",async()=>{await navigator.clipboard.writeText(area.value);showNotice("Document copié.")});header.append(title,download);section.append(header,area,copy);box.append(section)});
const links=[];if(data.career_site)links.push(["Offre / site employeur",data.career_site]);if(data.linkedin_recruiter_search)links.push(["Rechercher un recruteur sur LinkedIn",data.linkedin_recruiter_search]);const prospect=$("#pack-prospect-links");prospect.replaceChildren();links.forEach(([label,url],index)=>{if(index)prospect.append(document.createTextNode(" · "));const a=document.createElement("a");a.textContent=label;a.href=safeHref(url);a.target="_blank";a.rel="noopener noreferrer";prospect.append(a)});
$("#pack-dialog").showModal();showNotice("Pack généré. L’offre est passée à « Candidature préparée ».");}catch(error){showNotice(error.message||"Impossible de générer le pack.",true)}}

async function loadData(){try{const [jobs,reports,sources,status,profile,applications,prospects]=await Promise.all([fetch("/api/jobs").then(r=>r.json()),fetch("/api/reports").then(r=>r.json()),fetch("/api/sources").then(r=>r.json()),fetch("/api/status").then(r=>r.json()),fetch("/api/profile").then(r=>r.json()),fetch("/api/applications").then(r=>r.json()),fetch("/api/prospects").then(r=>r.json())]);
state.jobs=jobs.jobs||[];
state.usingLegacy=Boolean(jobs.using_legacy);
state.reports=reports.reports||[];
state.sources=sources.sources||[];
state.status=status;
state.profile=profile;
state.applications=applications.applications||{};
state.prospects=prospects.prospects||[];
state.prospectStats=prospects.stats||{};
state.prospectCountries=prospects.countries||{};
renderOverview();
renderReports();
renderSources();
renderApplications();
renderProspects();
const dateLabel=new Intl.DateTimeFormat("fr-FR",{weekday:"long",day:"numeric",month:"long",year:"numeric"}).format(new Date());
const historyCount=state.jobs.filter(j=>j.is_historical).length;
$("#today-label").textContent=dateLabel+" · "+state.jobs.length+" offres avec au moins "+(status.min_profile_match||70)+"% de correspondance CV"+(historyCount?" · "+historyCount+" historiques":"");
const banner=$("#provenance-banner");
banner.hidden=!historyCount;
banner.textContent=historyCount===state.jobs.length?historyCount+" offre(s) affichée(s) proviennent de l’ancien fichier opportunites_berlin.csv. Ce sont des résultats historiques, pas de nouvelles annonces récupérées lors de la dernière collecte. Lancez la veille et consultez l’onglet Sources pour voir quels sites répondent.":historyCount+" offre(s) historiques de l’ancien fichier sont conservées parmi les résultats.";
if(state.usingLegacy)$("#last-run").textContent="Ancien CSV · résultats historiques";
updateRunState()}catch(error){showNotice("Impossible de charger les données locales. Vérifiez que le serveur Job Hunter tourne.",true)}}
function updateRunState(){const running=Boolean(state.status.running);
$("#demo-banner").hidden=!state.status.demo;
$("#run-button").hidden=Boolean(state.status.demo);
$("#prospect-scan-button").hidden=Boolean(state.status.demo);
$("#run-button").disabled=running;
$("#run-button").querySelector("span").textContent=running?"Collecte en cours…":"Lancer la veille";
$("#sidebar-status").textContent=running?"Collecte en cours":"En veille";
if(state.status.last_finished)$("#last-run").textContent=`Dernière collecte · ${new Date(state.status.last_finished).toLocaleString("fr-FR",{dateStyle:"short",timeStyle:"short"})}`}
async function startRun(source=""){const button=$("#run-button");
button.disabled=true;
const query=typeof source==="string"&&source?"?source="+encodeURIComponent(source):"";
try{const response=await fetch("/api/run"+query,{method:"POST"}),data=await response.json();
if(!response.ok)throw new Error(data.message||"La collecte n’a pas pu démarrer.");
showNotice("La collecte a démarré. Les résultats s’actualiseront à la fin.");
const poll=async()=>{const status=await fetch("/api/status").then(r=>r.json());
state.status=status;
updateRunState();
if(status.running){setTimeout(poll,2500)}else{await loadData();
const output=status.last_output||"";
const telegramFailed=/Échec Telegram|Telegram a refusé|Telegram non configuré/i.test(output);
const sourceErrors=[...output.matchAll(/SOURCE_RESULT\|[^|]+\|ERROR\|/g)].length;
const sourceSuccesses=[...output.matchAll(/SOURCE_RESULT\|[^|]+\|OK\|/g)].length;
if(/NETWORK_BLOCKED\|/.test(output))showNotice("Cette exécution est privée d’accès réseau. La collecte doit tourner dans un environnement où les sockets réseau sont autorisées; aucun site n’a été interrogé.",true);
else if(sourceErrors&&!sourceSuccesses)showNotice(`Aucune source n’a répondu. Vérifiez l’accès DNS/réseau.${telegramFailed?" Telegram n’a pas non plus accepté le rapport.":" Aucun message Telegram n’a été envoyé."}`,true);
else if(sourceErrors)showNotice(`Collecte partielle : ${sourceErrors} source(s) inaccessible(s). Consultez l’onglet Sources.${telegramFailed?" Telegram n’a pas non plus accepté le rapport.":""}`,true);
else if(telegramFailed)showNotice("Collecte terminée, mais Telegram n’a pas accepté le récapitulatif. Vérifiez le jeton, le chat ID et l’accès réseau.",true);
else if(/Aucune nouvelle opportunité/i.test(output))showNotice("Aucune nouvelle offre : aucun message Telegram n’a été envoyé.");
else showNotice(status.last_status==="Terminé"?"Collecte terminée. Vos offres et rapports sont à jour.":`Collecte terminée : ${status.last_status}.`,status.last_status!=="Terminé")}};
setTimeout(poll,1800)}catch(error){button.disabled=false;
showNotice(error.message,true)}}
async function startProspectScan(){const button=$("#prospect-scan-button"),country=$("#prospect-country-filter").value||"LU";button.disabled=true;button.querySelector("span").textContent="Scan en cours…";
try{const response=await fetch("/api/prospects/scan",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({country_code:country})}),data=await response.json();if(!response.ok)throw Error(data.message||"Le scan n’a pas pu démarrer.");showNotice(data.message||"Scan prospects démarré.");
const poll=async()=>{const status=await fetch("/api/status").then(r=>r.json());if(status.running){setTimeout(poll,2500)}else{button.disabled=false;button.querySelector("span").textContent="Scanner les entreprises";await loadData();if(status.last_status!=="Terminé")showNotice(status.last_output||"Le scan prospects a échoué.",true);else showNotice("Scan terminé. Vérifie les entreprises marquées sans site référencé.")}};setTimeout(poll,1800)
}catch(error){button.disabled=false;button.querySelector("span").textContent="Scanner les entreprises";showNotice(error.message,true)}}
document.addEventListener("click",event=>{const button=event.target.closest(".pack-action");if(button){openPack(trackedJob(button.dataset.jobId));return}const followup=event.target.closest(".followup-action");if(followup)openFollowup(trackedJob(followup.dataset.jobId))});
$("#save-pack").addEventListener("click",async()=>{if(!activePackJob)return;const files={};$("#pack-documents").querySelectorAll("textarea[data-pack-file]").forEach(area=>files[area.dataset.packFile]=area.value);const recruiter_contact={name:$("#recruiter-name").value,role:$("#recruiter-role").value,email:$("#recruiter-email").value,channel:$("#recruiter-channel").value,last_contact:$("#recruiter-last-contact").value},notes=$("#application-notes").value;try{const response=await fetch("/api/packs/save",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({job_id:activePackJob.id,files,recruiter_contact,notes})});if(!response.ok)throw Error();state.applications=(await response.json()).applications;showNotice("Modifications et contact enregistrés dans le suivi.");}catch{showNotice("Impossible d’enregistrer les modifications du pack.",true)}});
$("#save-followup").addEventListener("click",async()=>{if(!activeFollowupJob)return;try{const response=await fetch("/api/applications",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({action:"save_followup_draft",job_id:activeFollowupJob.id,followup_draft:$("#draft-body").value})});if(!response.ok)throw Error();state.applications=(await response.json()).applications;showNotice("Brouillon de relance enregistré.");}catch{showNotice("Impossible d’enregistrer le brouillon.",true)}});
$("#mark-followup-sent").addEventListener("click",async()=>{if(!activeFollowupJob)return;try{const response=await fetch("/api/applications",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({action:"mark_followup_sent",job_id:activeFollowupJob.id})});if(!response.ok)throw Error();state.applications=(await response.json()).applications;$("#draft-dialog").close();renderApplications();showNotice("Relance enregistrée; prochaine vérification dans cinq jours ouvrés.");}catch{showNotice("Impossible d’enregistrer la relance.",true)}});
document.querySelectorAll(".nav-link").forEach(b=>b.addEventListener("click",()=>setView(b.dataset.view)));
document.querySelectorAll("[data-go]").forEach(b=>b.addEventListener("click",()=>setView(b.dataset.go)));
[
"#search-input","#location-filter","#type-filter","#category-filter","#match-filter","#score-filter"
].forEach(s=>$(s).addEventListener("input",renderJobs));
$("#application-filter").addEventListener("input",renderApplications);
$("#save-followup-date").addEventListener("click", async () => {
  const date = $("#followup-date").value;
  if (!activeFollowupJob || !date) {
    showNotice("Choisissez une date de relance.", true);
    return;
  }
  try {
    const response = await fetch("/api/applications", {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({action: "set_followup_date", job_id: activeFollowupJob.id, next_followup_date: date})
    });
    if (!response.ok) throw Error();
    state.applications = (await response.json()).applications;
    $("#draft-dialog").close();
    renderApplications();
    showNotice("Nouvelle date de relance enregistrée.");
  } catch {
    showNotice("Impossible d’enregistrer la date de relance.", true);
  }
});

const backupDialog = $("#backup-dialog");
const backupInputs = [$("#backup-password"), $("#backup-file")];
const backupButtons = [$("#backup-export"), $("#backup-preview"), $("#backup-restore")];
const backupStatus = $("#backup-status");
function resetBackupPreview() {
  $("#backup-restore").hidden = true;
  backupStatus.textContent = "";
}
$("#open-backup").addEventListener("click", () => backupDialog.showModal());
backupDialog.addEventListener("close", () => {
  backupInputs.forEach(input => input.value = "");
  resetBackupPreview();
});
backupInputs.forEach(input => input.addEventListener("input", resetBackupPreview));

function readBackupArchive(file) {
  if (!file || file.size > 16 * 1024 * 1024) {
    return Promise.reject(Error("Sélectionnez une sauvegarde de 16 Mio au maximum."));
  }
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result.split(",", 2)[1]);
    reader.onerror = () => reject(Error("Lecture du fichier impossible."));
    reader.readAsDataURL(file);
  });
}
async function backupAction(action) {
  const [password, file] = backupInputs;
  if (!password.reportValidity()) return;
  resetBackupPreview();
  backupStatus.textContent = "Traitement en cours…";
  [...backupInputs, ...backupButtons].forEach(control => control.disabled = true);
  try {
    const payload = {password: password.value};
    if (action !== "export") payload.archive = await readBackupArchive(file.files[0]);
    const response = await fetch("/api/backup/" + action, {
      method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(payload)
    });
    if (!response.ok) throw Error((await response.json()).message);
    if (action === "export") {
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement("a");
      link.href = url;
      link.download = "job-hunter.jhbackup";
      backupDialog.append(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      backupStatus.textContent = "Sauvegarde chiffrée téléchargée.";
    } else {
      const result = await response.json();
      const verb = action === "preview" ? "à ajouter" : "ajoutée(s)";
      backupStatus.textContent = `${result.new} candidature(s) ${verb}. ${result.kept} déjà présente(s) et conservée(s).`;
      $("#backup-restore").hidden = action !== "preview" || result.new === 0;
      if (action === "restore") await loadData();
    }
  } catch (error) {
    backupStatus.textContent = error.message || "Opération impossible.";
  } finally {
    [...backupInputs, ...backupButtons].forEach(control => control.disabled = false);
    if (!backupDialog.open) resetBackupPreview();
  }
}
for (const [index, action] of ["export", "preview", "restore"].entries()) {
  backupButtons[index].addEventListener("click", () => backupAction(action));
}
$("#clear-filters").addEventListener("click",()=>{$("#filter-form").reset();
renderJobs()});
$("#run-button").addEventListener("click",startRun);
$("#prospect-scan-button").addEventListener("click",startProspectScan);
$("#prospect-search").addEventListener("input",renderProspects);
$("#prospect-country-filter").addEventListener("change",()=>{renderProspects();const country=$("#prospect-country-filter").value;fetch("/api/prospects?country="+encodeURIComponent(country)).then(r=>r.json()).then(data=>{state.prospects=data.prospects||[];state.prospectStats=data.stats||state.prospectStats;renderProspects()}).catch(()=>{})});
$("#prospect-site-filter").addEventListener("change",renderProspects);
$("#copy-draft").addEventListener("click",async()=>{await navigator.clipboard.writeText(`À: ${$("#draft-to").value}\nObjet: ${$("#draft-subject").value}\n\n${$("#draft-body").value}`);
showNotice("Brouillon copié dans le presse-papiers.")});
document.addEventListener("keydown",event=>{if(event.key==="Escape"&&$("#draft-dialog").open)$("#draft-dialog").close()});
loadData();

let conferenceData = {conferences: [], today: "", year: null, demo: false};
const conferenceForm = $("#conference-form");
const conferenceList = $("#conference-list");
const conferenceScan = $("#conference-scan");
const conferenceMessage = message => { $("#conference-status").textContent = message; };
const conferenceLabels = {new: "À examiner", saved: "À préparer", submitted: "Envoyée", dismissed: "Écarté"};
const conferenceDate = value => new Intl.DateTimeFormat("fr-FR", {dateStyle: "medium", timeZone: "UTC"}).format(new Date(value));
const conferenceSearchText = value => value.toLowerCase().normalize("NFD").replace(/\p{Diacritic}/gu, "");
const conferenceFields = ["title", "kind", "url", "deadline", "event_date", "location", "region", "attendance", "languages"];
const conferenceFormat = {onsite: "Présentiel", remote: "À distance", hybrid: "Hybride"};
const conferenceLanguages = new Intl.DisplayNames(["fr"], {type: "language"});

async function conferenceRequest(path = "", payload) {
  const response = await fetch("/api/conferences" + path, payload === undefined ? {} : {
    method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(payload),
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.message || "La veille conférences est indisponible.");
  return data;
}

function renderConferences() {
  const kind = $("#conference-kind").value;
  const filter = $("#conference-filter").value;
  const access = $("#conference-access").value;
  const language = $("#conference-language").value;
  const query = conferenceSearchText($("#conference-search").value.trim());
  const rows = conferenceData.conferences.filter(row => {
    if (kind && row.kind !== kind) return false;
    if (access === "remote" && !["remote", "hybrid"].includes(row.attendance)) return false;
    if (access === "cameroon" && row.region !== "cameroon") return false;
    if (access === "africa" && !["cameroon", "africa"].includes(row.region)) return false;
    if (language && !row.languages.split(",").includes(language)) return false;
    if (filter === "current" && (!["new", "saved"].includes(row.status) ||
        ((row.deadline || row.event_date) && (row.deadline || row.event_date) < conferenceData.today))) return false;
    if (["saved", "submitted"].includes(filter) && row.status !== filter) return false;
    return conferenceSearchText([row.title, row.location, row.topic].join(" ")).includes(query);
  });

  conferenceList.replaceChildren();
  if (!rows.length) {
    const empty = document.createElement("p");
    empty.className = "empty-state";
    empty.textContent = conferenceData.conferences.length
      ? "Aucun appel ne correspond à ces filtres. Essaie une autre zone ou toutes les langues."
      : "Aucun appel enregistré. Actualise la veille ou ajoute un lien d’organisateur.";
    conferenceList.append(empty);
    return;
  }

  rows.forEach(row => {
    const card = document.createElement("article");
    card.className = "prospect-card";
    const deadline = row.deadline
      ? (row.deadline < conferenceData.today ? "Échéance passée · " : "Date limite · ") + conferenceDate(row.deadline)
      : "Date limite à vérifier";
    const context = [row.location, row.event_date && conferenceDate(row.event_date), row.topic].filter(Boolean).join(" · ");
    const languages = row.languages.split(",").filter(Boolean).map(code => conferenceLanguages.of(code)).join(", ");
    const details = [conferenceFormat[row.attendance] || "Format à vérifier", languages || "Langue à vérifier"];
    const kindLabel = row.kind === "pitch" ? "Pitch startup" : "Speaker / CFP";
    card.innerHTML = `<div class="prospect-card-main">
      <div class="prospect-card-title"><div><p class="eyebrow">${kindLabel} · ${escapeHtml(row.source)}</p>
      <h3>${escapeHtml(row.title)}</h3>${context ? `<p class="prospect-location">${escapeHtml(context)}</p>` : ""}</div></div>
      <div class="prospect-tags">${details.map(detail => `<span class="prospect-status">${escapeHtml(detail)}</span>`).join("")}</div>
      <p><strong>${escapeHtml(deadline)}</strong></p>
      ${row.note ? `<p class="prospect-reasons">${escapeHtml(row.note)}</p>` : ""}
      <div class="prospect-actions"><a class="secondary-button" target="_blank" rel="noopener noreferrer" href="${escapeHtml(safeHref(row.url))}">Ouvrir l’appel</a>
      <button class="text-button" type="button">Modifier les informations</button>
      <label class="conference-field">Suivi <select>${Object.entries(conferenceLabels).map(([key, label]) =>
        `<option value="${key}">${label}</option>`).join("")}</select></label></div></div>`;
    const status = card.querySelector("select");
    status.value = row.status;
    status.setAttribute("aria-label", "Suivi de " + row.title);
    status.addEventListener("change", async () => {
      status.disabled = true;
      try {
        await conferenceRequest("/action", {kind: row.kind, url: row.url, status: status.value});
        await loadConferences("Suivi enregistré.");
      } catch (error) {
        status.value = row.status;
        conferenceMessage(error.message);
      } finally {
        status.disabled = false;
      }
    });
    card.querySelector("button").addEventListener("click", () => {
      for (const key of conferenceFields) {
        conferenceForm.elements.namedItem(key).value = row[key] || "";
      }
      conferenceForm.elements.namedItem("kind").disabled = true;
      conferenceForm.elements.namedItem("url").readOnly = true;
      $("#conference-add").open = true;
      conferenceForm.elements.namedItem("deadline").focus();
    });
    conferenceList.append(card);
  });
}

async function loadConferences(message = "") {
  conferenceData = await conferenceRequest();
  conferenceScan.hidden = conferenceData.demo;
  conferenceMessage(message || `Veille ${conferenceData.year} · ${conferenceData.conferences.length} appel(s) enregistré(s).`);
  renderConferences();
}

async function scanConferences() {
  conferenceScan.disabled = true;
  conferenceMessage("Collecte des appels en cours…");
  try {
    await conferenceRequest("/scan", {});
    for (;;) {
      await new Promise(resolve => setTimeout(resolve, 1200));
      const response = await fetch("/api/status");
      if (!response.ok) throw new Error("Impossible de vérifier l’état de la collecte.");
      const status = await response.json();
      if (!status.running) {
        await loadConferences(status.last_output.trim() || status.last_status);
        return;
      }
    }
  } catch (error) {
    conferenceMessage(error.message);
  } finally {
    conferenceScan.disabled = false;
  }
}

conferenceScan.addEventListener("click", scanConferences);
$("#conference-search").addEventListener("input", renderConferences);
$("#conference-kind").addEventListener("change", renderConferences);
$("#conference-filter").addEventListener("change", renderConferences);
$("#conference-access").addEventListener("change", renderConferences);
$("#conference-language").addEventListener("change", renderConferences);
function closeConferenceForm() {
  conferenceForm.reset();
  conferenceForm.elements.namedItem("kind").disabled = false;
  conferenceForm.elements.namedItem("url").readOnly = false;
  $("#conference-add").open = false;
}
$("#conference-cancel").addEventListener("click", () => {
  closeConferenceForm();
  $("#conference-add summary").focus();
});
conferenceForm.addEventListener("submit", async event => {
  event.preventDefault();
  const submit = conferenceForm.querySelector('button[type="submit"]');
  submit.disabled = true;
  try {
    const fields = Object.fromEntries(new FormData(conferenceForm));
    fields.kind = conferenceForm.elements.namedItem("kind").value;
    await conferenceRequest("/add", fields);
    closeConferenceForm();
    $("#conference-add summary").focus();
    await loadConferences("Appel enregistré.");
  } catch (error) {
    conferenceMessage(error.message);
  } finally {
    submit.disabled = false;
  }
});

if (location.hash === "#conferences") setView("conferences");
