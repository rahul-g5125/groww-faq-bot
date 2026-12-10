export type Lang = "en" | "hi";
export type Scheme = {id:string; label:string; aliases:string[]; plans:string[]};
export type Fields = {language:Lang; intent:string; scheme_id?:string; plan?:string; option?:string;
  channel?:string; document_type?:string; frequency?:string; reporting_period?:string; fact_topic?:string};
export type Memory = {scheme_id?:string; plan?:string; option?:string; topic?:string; fact_topic?:string; pending?:Fields};
type Result = {memory:Memory; fields?:Fields; message?:string; privacy?:boolean; choices?:string[]};
const terms: Record<string,string[]> = {
  icici_elss:["elss","tax saver","ईएलएसएस","टैक्स सेवर"],
  icici_liquid:["liquid","लिक्विड","लिक्विड फंड"],
  icici_balanced_advantage:["balanced advantage","बैलेंस्ड एडवांटेज","बैलेंस्ड एडवांटेज फंड"],
  icici_nifty_50_index:["nifty 50","nifty50","निफ्टी 50","निफ़्टी 50"]
};
const topics: [string,RegExp][] = [
  ["nav",/\bnav\b|net asset value|एनएवी/],
  ["aum",/\baum\b|fund size|assets under management|एयूएम|फ़ंड का आकार/],
  ["category",/categor(y|ies)|श्रेणी/],
  ["fund_managers",/manag(?:er|es|ed by)|प्रबंधक|मैनेजर/],
  ["launch_date",/launch|inception|लॉन्च/],
  ["minimum_lumpsum",/lump[ -]?sum|one[ -]time investment|एकमुश्त/],
  ["top_holdings",/holdings|होल्डिंग/],
  ["ter",/expense ratio|\bter\b|\bfees?\b|एक्सपेंस|खर्च अनुपात|फीस|टीईआर/],
  ["exit_load",/exit\s*(load|fee)|एग्जि[ट़]|एग्ज़िट|निकास शुल्क|एग्जिट/],
  ["minimum_sip",/\bsip\b|एसआईपी|एसआइपी|एसआईपी/],
  ["elss_lock_in",/lock[ -]?in|लॉक[ -]?इन/],
  ["scheme_riskometer",/risk|जोखिम|रिस्क/],
  ["primary_benchmark",/benchmark|बेंचमार्क/]
];
const growwTopics: [string,RegExp][] = [
  ["pe_pb_ratio",/\bpe\s*(?:and|&|\/)\s*pb\b|\bpe ratio\b|\bpb ratio\b|\bp\/e\b|\bp\/b\b|पीई|पीबी/],
  ["groww_rating",/\bgroww\s*rating\b|\brating\b|रेटिंग/],
  ["sector_allocation",/sector(?:al)?\s*(?:allocation|mix|breakdown)|सेक्टर.*(?:आवंटन|मिश्रण)|क्षेत्र.*आवंटन/],
  ["stamp_duty",/stamp\s*duty|स्टांप|स्टैंप/],
  ["portfolio_turnover",/portfolio\s*turnover|turnover\s*ratio|टर्नओवर/],
  ["base_expense_ratio",/base\s*expense|बेस.*(?:व्यय|खर्च)/],
  ["fund_house",/fund\s*house|\bamc\b|एएमसी|फंड\s*हाउस|फ़ंड\s*हाउस/],
  ["registrar",/registrar|\brta\b|रजिस्ट्रार/],
  ["investment_objective",/investment\s*objective|\bobjective\b|उद्देश्य/],
  ["minimum_additional_investment",/additional\s*(?:investment|purchase)|अतिरिक्त\s*निवेश/],
  ["minimum_withdrawal",/minimum\s*withdrawal|withdrawal\s*amount|न्यूनतम\s*निकासी|निकासी\s*राशि/],
  ["sip_and_lumpsum",/sip\s*(?:and|&)\s*lump\s*sum|both\s*sip|एसआईपी\s*और\s*एकमुश्त/],
  ["sip_allowed",/(?:is|can|क्या).*\bsip\b.*(?:allowed|possible|invest|संभव|अनुमत|निवेश)|sip\s*allowed/],
  ["lumpsum_allowed",/(?:is|can|क्या).*lump\s*sum.*(?:allowed|possible|invest|संभव|अनुमत|निवेश)|lump\s*sum\s*allowed/],
  ["stp",/\bstp\b|एसटीपी/],
  ["swp",/\bswp\b|एसडब्ल्यूपी/],
  ["nfo",/\bnfo\b|एनएफओ/],
  ["documents",/documents?|brochure|\bsid\b|दस्तावेज़|दस्तावेज/],
  ["how_to_invest",/how\s*(?:do\s*i|to|can\s*i)?\s*invest|invest(?:ing|ment)?\s*(?:process|steps)|कैसे\s*निवेश|निवेश\s*कैसे/],
  ["how_to_redeem",/how\s*(?:do\s*i|to|can\s*i)?\s*redeem|redemption\s*(?:process|steps)|कैसे\s*(?:भुना|रिडीम)|रिडीम\s*कैसे|भुनाने/]
];
const normalize = (s:string) => s.normalize("NFKC").toLowerCase()
  .replace(/[०-९]/g,d=>String(d.charCodeAt(0)-2406)).replace(/[–—‐]/g,"-").replace(/\s+/g," ").trim();
export function privateInput(s:string):boolean {
  const compact=s.replace(/[\s().\-/]/g,"");
  return /[\w.+-]+\s*@\s*[\w.-]+/i.test(s) || /(?<![a-z0-9])(?:[a-z][ .-]*){5}(?:\d[ .-]*){4}[a-z](?![a-z0-9])/i.test(s)
    || /\d{10,}/.test(compact) || /(?:otp|ओटीपी|one.time.password|folio|फोलियो|account|खाता|aadhaar|आधार|mobile|फोन|pan)\D{0,28}\d/i.test(s)
    || /\d{4,8}\s*(?:is my |मेरा )?(?:otp|ओटीपी)/i.test(s) || /^\d{4,9}$/.test(compact);
}

export function resolve(raw:string, language:Lang, schemes:Scheme[], memory:Memory={}):Result {
  const s=normalize(raw), hi=language==="hi";
  const local=(en:string,hindi:string,next=memory,choices?:string[]):Result =>
    ({message:hi?hindi:en,memory:next,choices});
  if(privateInput(s)) return {...local("Please leave out personal details.","कृपया व्यक्तिगत जानकारी हटा दें।"),privacy:true};
  const guidance = /password|passcode|\botp\b|one[ -]?time password|fraud|phishing|unauthori[sz]ed|credentials?|trading account.*(?:safe|secure)|(?:safe|secure).*trading account|पासवर्ड|ओटीपी|धोखाधड़ी|फिशिंग|फ़िशिंग|अनधिकृत|क्रेडेंशियल/.test(s)
    ? "account_safety"
    : /what (?:is|are) (?:a |an )?mutual funds?|mutual funds?.*(?:kya|meaning|means)|(?:kya|meaning|means).*mutual funds?|advantages? of (?:mutual funds?|investing)|म्यूचुअल फं[डं] (?:क्या|क्या है)|म्यूचुअल फं[डं] के (?:फायदे|फ़ायदे|लाभ)/.test(s)
      ? "mutual_fund_education" : undefined;
  const statement=/statement|स्टेटमेंट|विवरण पत्र/.test(s);
  const found=schemes.filter(sc=>[sc.label,...sc.aliases,...(terms[sc.id]??[])].some(n=>{
    const name=normalize(n);
    return new RegExp("(?<![a-z0-9])"+name.replace(/[.*+?^${}()|[\]\\]/g,"\\$&")+"(?![a-z0-9])","u").test(s);
  }));
  const advice=/should i|recommend|should.*buy|which.*(?:buy|best|better)|behtar|खरीदना चाहिए|बेहतर|सलाह|खरीदूँ|खरीदूं/.test(s);
  const perf=/\breturns?\b|performance|रिटर्न|प्रदर्शन|munafa/.test(s);
  const growwTopic=!statement && !advice && !perf
    ? growwTopics.find(([,r])=>r.test(s))?.[0] : undefined;
  if(!guidance && (/\betf\b|ईटीएफ|एचडीएफसी|\bhdfc\b|\bsbi\b|\baxis\b|nifty\s*(?:500|next|bank)|निफ्टी\s*500/.test(s)))
    return local("This fund is outside the four supported schemes.","यह फ़ंड चार समर्थित योजनाओं से बाहर है।",{});
  if(!guidance && !growwTopic && (/portfolio|पोर्टफोलियो|forecast|predict|पूर्वानुमान|upload|अपलोड|calculate.*tax|my tax|मेरा टैक्स|my account balance|buy .*units|redeem .*units|place .*order/.test(s)))
    return local("I can explain published scheme terms and public statement instructions.","मैं प्रकाशित योजना शर्तों और स्टेटमेंट प्राप्त करने की प्रक्रिया की जानकारी दे सकता हूँ।",{});
  const matched=growwTopic?[]:topics.filter(([id,r])=>r.test(s) && !(id==="ter" && /exit fee/.test(s) && !/expense ratio|\bter\b/.test(s)));
  if(found.length>1 || (statement && matched.length>0) || (!advice && !perf && !statement && matched.length>1))
    return local("Which scheme and topic should I answer first?","पहले किस योजना और विषय का जवाब दूँ?",{scheme_id:found.length===1?found[0].id:undefined});
  if(!guidance && !advice && !perf && !statement && !matched.length && !found.length &&
      /(?:which|what|list|supported|available).*(?:funds|schemes)|(?:funds|schemes).*(?:support|cover|available)|कौन.*(?:फंड|फ़ंड|योजना)/.test(s))
    return local("I cover these four ICICI Prudential schemes. Choose one to see its topics.",
      "मैं ICICI Prudential की इन चार योजनाओं की जानकारी दे सकता हूँ। विषय देखने के लिए एक योजना चुनें।",{},schemes.map(sc=>sc.label));
  const explicit=found[0];
  const prior=explicit && explicit.id!==memory.scheme_id ? {} : memory;
  const plan=/direct|डायरेक्ट/.test(s)?"Direct Plan":/regular|रेगुलर/.test(s)?"Regular Plan":undefined;
  const option=/growth|ग्रोथ/.test(s)?"Growth":/cumulative|क्यूम्युलेटिव/.test(s)?"Cumulative":/idcw|आईडीसीडब्ल्यू/.test(s)?"IDCW":undefined;
  const pending=memory.pending;
  const answerToPrompt=pending && (explicit || plan || option || /^(yes|हाँ|हां|haan)$/.test(s));
  if(explicit && !pending && !growwTopic && !matched.length && !statement && !perf && !advice && !plan && !option) {
    const choices=hi?["एग्ज़िट लोड","खर्च अनुपात","न्यूनतम एसआईपी","जोखिम स्तर","बेंचमार्क","NAV","एयूएम","होल्डिंग","फ़ंड प्रबंधक","Groww रेटिंग","सेक्टर आवंटन","स्टांप ड्यूटी","पोर्टफोलियो टर्नओवर","फ़ंड हाउस","निवेश कैसे करें","भुनाने का तरीका"]:
      ["Exit load","Expense ratio","Minimum SIP","Risk level","Benchmark","NAV","Fund size","Top holdings","Fund managers","Groww rating","Sector allocation","Stamp duty","Portfolio turnover","Fund house","How to invest","How to redeem"];
    if(explicit.id==="icici_elss") choices.unshift(hi?"लॉक-इन":"Lock-in");
    return local("What would you like to know about "+explicit.label+"?",
      explicit.label+" के बारे में आप क्या जानना चाहते हैं?",{scheme_id:explicit.id},choices);
  }
  const intent=guidance ?? (growwTopic?"groww_fact":advice?"advice":statement?"statement":perf?"performance":matched[0]?.[0] ??
    (answerToPrompt?pending.intent:undefined) ?? ((plan || option || explicit) ? prior.topic:undefined));
  if(!intent) return local("Please name a supported scheme and a fact such as exit load.","कृपया योजना और विषय बताएं, जैसे एग्ज़िट लोड।");
  const q:Fields={...(answerToPrompt && intent===pending.intent ? pending:{}),language,intent};
  q.scheme_id=explicit?.id ?? q.scheme_id ?? prior.scheme_id;
  const next:Memory={scheme_id:q.scheme_id,topic:intent,plan:plan??prior.plan,option:option??prior.option,
    fact_topic:intent==="groww_fact"?(growwTopic??prior.fact_topic):prior.fact_topic};
  if(intent==="groww_fact"){
    q.fact_topic=growwTopic??q.fact_topic??prior.fact_topic;
    if(!q.fact_topic)
      return local("Which detail should I answer: Groww rating, sector allocation, stamp duty, or another published FAQ?",
        "कौन सा विवरण बताऊँ: Groww रेटिंग, सेक्टर आवंटन, स्टांप ड्यूटी, या कोई अन्य प्रकाशित FAQ?",{...next,pending:q});
    next.fact_topic=q.fact_topic;
    q.plan=plan; q.option=option;
  }
  if(topics.some(([id])=>id===intent)){
    q.channel=/\bgroww\b|ग्रोव/.test(s)?"groww":/\bamc\b|एएमसी/.test(s)?"amc":undefined;
    q.plan=plan??q.plan??prior.plan; q.option=option??q.option??prior.option;
  }
  if(intent==="statement"){
    q.document_type=/capital|gains|गेन|पूंजीगत/.test(s)?"realised_capital_gains":/tax|elss|कर |टैक्स/.test(s)?"elss_tax":/account|खाता|अकाउंट/.test(s)?"account":undefined;
    q.channel=/groww|ग्रो/.test(s)?"groww":/consolidated|cams|समेकित/.test(s)?"consolidated":/\bamc\b|एएमसी/.test(s)?"amc":undefined;
    if(!q.document_type) return local("Which statement do you need?","कौन सा स्टेटमेंट चाहिए?",next,hi?["खाता स्टेटमेंट","कैपिटल गेन स्टेटमेंट","ईएलएसएस टैक्स स्टेटमेंट"]:["Account statement","Capital gains statement","ELSS tax statement"]);
  }
  if(intent==="minimum_sip"){
    q.frequency=/monthly|मासिक/.test(s)?"monthly":/weekly|साप्ताहिक/.test(s)?"weekly":/daily|दैनिक/.test(s)?"daily":/quarterly|तिमाही/.test(s)?"quarterly":undefined;
    q.channel=/groww|ग्रो/.test(s)?"groww":/\bamc\b|एएमसी/.test(s)?"amc":undefined;
  }
  if(topics.some(([id])=>id===intent)){
    const iso=s.match(/\b(20\d\d)-(0[1-9]|1[0-2])\b/);
    const monthNames=["jan|जनवरी","feb|फरवरी","mar|मार्च","apr|अप्रैल","may|मई","jun|जून","jul|जुलाई","aug|अगस्त","sep|सितंबर","oct|अक्टूबर","nov|नवंबर","dec|दिसंबर"];
    const month=monthNames.findIndex(n=>new RegExp(n).test(s));
    const year=s.match(/\b20\d{2}\b/);
    if(iso) q.reporting_period=iso[0];
    else if(year && month>=0) q.reporting_period=year[0]+"-"+String(month+1).padStart(2,"0");
    else if(year) return local("Please specify the reporting month and year.","कृपया महीना और वर्ष बताएं।",{...next,pending:q});
  }
  if(q.scheme_id==="icici_nifty_50_index" && explicit && !/index|इंडेक्स|सूचकांक/.test(s) && !answerToPrompt)
    return local("Do you mean the ICICI Prudential Nifty 50 Index Fund?","क्या आपका मतलब ICICI Prudential Nifty 50 Index Fund है?",{...next,pending:q},[explicit.label]);
  if(!q.scheme_id && !["statement","advice","account_safety","mutual_fund_education"].includes(intent))
    return local("Which scheme do you mean?","आप किस योजना के बारे में पूछ रहे हैं?",{...next,pending:q},schemes.map(sc=>sc.label));
  if(intent==="ter" && q.channel==="groww" && !q.plan) q.plan="Direct Plan";
  if(intent==="ter" && !q.plan && (schemes.find(sc=>sc.id===q.scheme_id)?.plans.length??0)>1)
    return local("Direct Plan or Regular Plan?","डायरेक्ट प्लान या रेगुलर प्लान?",{...next,pending:q},hi?["डायरेक्ट प्लान","रेगुलर प्लान"]:["Direct Plan","Regular Plan"]);
  return {fields:q,memory:next};
}
