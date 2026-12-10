import { useEffect, useRef, useState, type FormEvent } from "react";
import { createRoot } from "react-dom/client";
import { resolve, type Scheme, type Memory, type Lang } from "./resolver/question";
import "./style.css";

type Row = Scheme & {reference:string; checked_on:string};
type Reply = {status?:string; sentences:string[]; source:{title:string; url:string}; source_date:{as_of?:string;last_verified_on:string}};
type Ref = {title:string; url:string; last_verified_on:string};

function displayDate(value:string){
  if (/^\d{4}$/.test(value)) return value;
  const monthOnly=value.length===7;
  return new Intl.DateTimeFormat("en-GB",{month:"short",year:"numeric",
    day:monthOnly?undefined:"2-digit",timeZone:"UTC"}).format(new Date(monthOnly?value+"-01":value));
}
const copy = {
  en: {
    welcome: "Get quick facts about ICICI Prudential Mutual Fund schemes.",
    examples: [
      "What is the lock-in for ICICI Prudential ELSS Tax Saver Fund?",
      "What is the exit load for ICICI Prudential Liquid Fund?",
      "What is the Groww rating for ICICI Prudential Balanced Advantage Fund?",
      "What is the sector allocation of ICICI Prudential Nifty 50 Index Fund?",
      "What is the stamp duty on ICICI Prudential Liquid Fund?",
      "How do I get my mutual fund capital-gains statement?"
    ],
    notice: "Facts-only. No investment advice.", label: "Your question", send: "Send",
    privacy: "Leave out personal details.", conversation: "Conversation", suggestions: "Example questions"
  },
  hi: {
    welcome: "ICICI Prudential म्यूचुअल फ़ंड योजनाओं के बारे में तथ्य जानें।",
    examples: [
      "ICICI Prudential ELSS Tax Saver Fund की लॉक-इन अवधि कितनी है?",
      "ICICI Prudential Liquid Fund का एग्ज़िट लोड कितना है?",
      "ICICI Prudential Balanced Advantage Fund की Groww रेटिंग क्या है?",
      "ICICI Prudential Nifty 50 Index Fund का सेक्टर आवंटन क्या है?",
      "ICICI Prudential Liquid Fund पर स्टांप ड्यूटी कितनी है?",
      "म्यूचुअल फ़ंड का कैपिटल गेन स्टेटमेंट कैसे डाउनलोड करूँ?"
    ],
    notice: "केवल तथ्य। निवेश की सलाह नहीं।", label: "आपका प्रश्न", send: "भेजें",
    privacy: "व्यक्तिगत जानकारी शामिल न करें।", conversation: "बातचीत", suggestions: "उदाहरण प्रश्न"
  }
};
type Turn = {question?:string; reply:Reply; language:Lang};
function Icon({name}:{name:"arrow"|"send"|"shield"|"external"|"copy"|"info"}) {
  const paths = {arrow:"M4 12h16m-6-6 6 6-6 6",send:"M12 20V4m-6 6 6-6 6 6",
    shield:"M12 3 4 6v6c0 5 8 9 8 9s8-4 8-9V6l-8-3Zm-4 9 3 3 5-6",
    external:"M14 3h7v7m0-7L10 14M10 4H4v16h16v-6",
    copy:"M9 9h11v12H9V9ZM15 5V2H3v14h3",info:"M12 11v6m0-10v1"};
  return <svg className="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{name==="info"&&<circle cx="12" cy="12" r="9"/>}<path d={paths[name]}/></svg>;
}
function GrowwLogo(){
  return <svg width="26" height="26" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="11" fill="#5367FF"/><path d="M1.8 14.5C5.2 14.5 7.4 11.2 10.6 11.2C13.6 11.2 15.2 13.8 22.8 11.8C22.2 17.9 17.6 23 12 23C6.8 23 2.5 19.3 1.8 14.5Z" fill="#04B488"/></svg>;
}
function IciciLogo(){
  return <svg width="24" height="20" viewBox="0 0 28 22" aria-hidden="true"><ellipse cx="14" cy="11" rx="13" ry="10" fill="#B02A30"/><path d="M2.5 10.5C3.2 5.2 8.2 1.2 14.2 1.2C19.8 1.2 24.4 4.6 26.2 9.2C20.5 6.8 11.2 7.2 2.5 10.5Z" fill="#F37E20"/><circle cx="14.5" cy="6.2" r="1.7" fill="white"/><path d="m12.2 9.4 3.6.2-1.4 6.6c-.3 1.2-2.2 1-2-.3l1-4.7-1.5.2Z" fill="white"/></svg>;
}
function App() {
  const [rows,setRows]=useState<Row[]>([]);
  const [safety,setSafety]=useState<Ref>();
  const [lang,setLang]=useState<Lang>("en");
  const [memory,setMemory]=useState<Memory>({});
  const [text,setText]=useState("");
  const [turns,setTurns]=useState<Turn[]>([]);
  const [choices,setChoices]=useState<string[]>([]);
  const [error,setError]=useState<"request"|"catalogue">();
  const [busy,setBusy]=useState(false);
  const [privacy,setPrivacy]=useState(false);
  const [copied,setCopied]=useState<number>();
  const [copyError,setCopyError]=useState(false);
  const [category,setCategory]=useState<string>();
  const input=useRef<HTMLInputElement>(null);
  const ui=copy[lang], hi=lang==="hi";
  useEffect(()=>{document.documentElement.lang=lang;},[lang]);
  useEffect(()=>{
    Promise.all(["/api/catalogue","/privacy-reference.json"].map(async path=>{
      const response=await fetch(path);
      if(!response.ok) throw Error();
      return response.json();
    })).then(([catalogue,reference])=>{setRows(catalogue);setSafety(reference);})
       .catch(()=>setError("catalogue"));
  },[]);
  async function ask(value:string, example=false){
    if(!safety || busy || !value.trim()) return;
    const r=resolve(value,lang,rows,example?{}:memory);
    setText(""); setError(undefined); setPrivacy(false);
    if(r.privacy){setPrivacy(true); input.current?.focus(); return;}
    function append(reply:Reply, options:string[]){
      setTurns(previous=>[...previous,{question:r.privacy?undefined:value,reply,language:lang}]);
      setMemory(r.memory);setChoices(options);
      input.current?.focus();
    }
    if(!r.fields){
      const scheme=rows.find(s=>s.id===r.memory.scheme_id);
      const ref=r.privacy?safety:scheme?{title:scheme.label,url:scheme.reference,last_verified_on:scheme.checked_on}:
        {title:"AMFI scheme catalogue",url:"https://portal.amfiindia.com/spages/NAVAll.txt",last_verified_on:rows[0].checked_on};
      append({sentences:[r.message!],source:{title:ref.title,url:ref.url},source_date:{last_verified_on:ref.last_verified_on}},r.choices??[]);
      return;
    }
    setBusy(true);
    try{
      const response=await fetch("/api/ask",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(r.fields)});
      if(!response.ok) throw Error();
      const reply=await response.json();
      append(reply,reply.choices?.map((c:Scheme)=>c.label)??[]);
    }catch{setError("request");setText(value);}
    finally{setBusy(false);}
  }
  function submit(e:FormEvent){e.preventDefault();void ask(text);}
  const categories=[["Equity","इक्विटी","icici_elss"],["Debt","डेट","icici_liquid"],["Hybrid","हाइब्रिड","icici_balanced_advantage"],["Index Funds & ETFs","इंडेक्स फ़ंड और ETF","icici_nifty_50_index"]];
  async function copyAnswer(reply:Reply,index:number){
    try {await navigator.clipboard.writeText(reply.sentences.join(" "));setCopied(index);setCopyError(false);}
    catch {setCopyError(true);}
  }
  const examples=<section className="example-section" aria-label={ui.suggestions}>
    <h2>{hi?"यह पूछकर देखें":"Try asking"}</h2>
    <div className="examples">{ui.examples.map(q=><button key={q} disabled={busy||!safety} onClick={()=>void ask(q,true)}><span>{q}</span><Icon name="arrow"/></button>)}</div>
  </section>;
  return <div className="app">
    <div className="accent" aria-hidden="true"/>
    <header className="topbar"><div className="topbar-inner">
      <div className="brand"><GrowwLogo/><strong className="desktop-brand">Groww</strong><span className="divider">|</span><span className="mobile-logo"><IciciLogo/></span><span className="desktop-title">Mutual Funds Facts Assistant</span><strong className="mobile-title">MF Facts Assistant</strong></div>
      <div className="header-actions"><span className="cobrand"><IciciLogo/>ICICI Prudential MF</span>
        <div className="language" role="group" aria-label={hi?"भाषा":"Language"}>
          {(["en","hi"] as Lang[]).map(l=><button key={l} disabled={busy} aria-pressed={lang===l} onClick={()=>setLang(l)}>{l==="en"?"English":"हिन्दी"}</button>)}
        </div>
      </div>
    </div></header>
    <main className="workspace"><div className="workspace-card">
    <div className="content">
    <div className="boundary"><span className="notice"><Icon name="shield"/>{ui.notice}</span><span className="mobile-cobrand">Groww × ICICI Prudential</span></div>
    {!turns.length && <><section className="welcome"><h1>{ui.welcome}</h1><p>{hi?"व्यय अनुपात, लॉक-इन, एग्ज़िट लोड और प्रकाशित दस्तावेज़ों के बारे में सरल भाषा में जानें। हर उत्तर के साथ स्रोत का लिंक मिलता है।":"Ask about expense ratios, lock-in periods, exit loads, or official statements. Every answer includes a link to its source."}</p></section>
    <section className="categories"><h2>{hi?"योजना की श्रेणियाँ":"Scheme categories"}</h2><div className="chips">{categories.map(([en,hindi,id])=><button key={id} disabled={busy||!safety} aria-pressed={category===id} onClick={()=>setCategory(category===id?undefined:id)}>{hi?hindi:en}</button>)}</div>
      {category&&<div className="category-result">{category==="icici_nifty_50_index"&&<p>{hi?"वर्तमान में केवल नीचे दी गई इंडेक्स योजना समर्थित है।":"Currently supporting the index scheme below."}</p>}{rows.filter(r=>r.id===category).map(r=><button key={r.id} onClick={()=>void ask(r.label,true)}>{r.label}<Icon name="arrow"/></button>)}</div>}
    </section>{examples}</>}
    <section className="conversation" role="log" aria-label={ui.conversation} aria-live="polite" aria-relevant="additions">
      {turns.map(({question,reply,language},i)=><div className="turn" lang={language} key={i}>
        {question && <p className="question">{question}</p>}
        <article className="answer">
        <div className="answer-text">{reply.status==="refusal"&&<Icon name="info"/>}<p>{reply.sentences.join(" ")}</p></div>
        <footer className="answer-footer"><div className="answer-actions">
        <a className="source" href={reply.source.url} target="_blank" rel="noopener noreferrer"><span>{language==="hi"?"स्रोत":"Source"}: {reply.source.title}</span><Icon name="external"/></a>
        <button className="copy" onClick={()=>void copyAnswer(reply,i)}><Icon name="copy"/>{copied===i?(language==="hi"?"कॉपी किया":"Copied"):(language==="hi"?"कॉपी":"Copy")}</button>
        </div><p className="date">{language==="hi"?"स्रोतों से अंतिम अपडेट: ":"Last updated from sources: "}{reply.source_date.as_of?displayDate(reply.source_date.as_of):(language==="hi"?"प्रकाशन तारीख उपलब्ध नहीं (जाँचा गया ":"publication date unavailable (checked ")+displayDate(reply.source_date.last_verified_on)+")"}</p></footer>
        </article>
      </div>)}
    </section>
    {!!choices.length&&<div className="choices chips">{choices.map(c=><button key={c} disabled={busy} onClick={()=>void ask(c)}>{c}</button>)}</div>}
    {busy&&<div className="answer loading" role="status"><p>{hi?"प्रकाशित स्रोत जाँचे जा रहे हैं…":"Checking published sources…"}</p><div className="skeleton"/><div className="skeleton short"/><div className="skeleton pill"/></div>}
    {error&&<div className="answer error" role="alert"><div className="answer-text"><Icon name="info"/><p>{error==="catalogue"?(hi?"योजना सूची उपलब्ध नहीं है। फिर से कोशिश करें।":"The catalogue is unavailable. Please try again."):(hi?"अनुरोध पूरा नहीं हो सका। कनेक्शन जाँचें और फिर कोशिश करें।":"The request could not be completed. Please check your connection and try again.")}</p></div><button className="retry" onClick={()=>error==="catalogue"?window.location.reload():void ask(text)}>{hi?"फिर कोशिश करें":"Retry"}</button></div>}
    {copyError&&<p role="status">{hi?"कॉपी नहीं हो सका। उत्तर चुनकर कॉपी करें।":"Could not copy. Select the answer text to copy it."}</p>}
    {!!turns.length&&<details className="more-examples"><summary>{ui.suggestions}</summary>{examples}</details>}
    </div>
    <form className="composer-area" onSubmit={submit}>
      {privacy&&<div className="privacy-warning" role="alert"><Icon name="info"/>{hi?"कृपया व्यक्तिगत जानकारी हटा दें। यह संदेश भेजा या सहेजा नहीं गया।":"Please remove personal information. This message was not sent or saved."}</div>}
      <label className="sr-only" htmlFor="question">{ui.label}</label>
      <div className={`composer ${privacy?"invalid":""}`}><input id="question" ref={input} readOnly={busy} aria-invalid={privacy||undefined} aria-describedby="privacy" placeholder={hi?"योजना के बारे में तथ्य पूछें":"Ask a factual question about a scheme"} autoComplete="off" spellCheck={false} maxLength={500} value={text} onChange={e=>{setText(e.target.value);setPrivacy(false);}} />
      <button aria-label={ui.send} disabled={busy||!safety||!text.trim()}><Icon name="send"/></button></div>
      <small id="privacy">{hi?"PAN, आधार, खाता संख्या, OTP, ईमेल या फ़ोन नंबर साझा न करें।":"Don't share PAN, Aadhaar, account numbers, OTPs, email or phone number."}</small>
    </form>
    </div></main>
  </div>;
}
createRoot(document.getElementById("root")!).render(<App/>);
