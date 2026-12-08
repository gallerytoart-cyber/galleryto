"use strict";
(async()=>{
 await G.init();const $=G.$.bind(G);let step=1;
 // Move token out of the URL before any subsequent navigation.
 const token=new URLSearchParams(location.search).get("token")||"";history.replaceState(null,"",location.pathname);
 const request=(path,body)=>G.request("/setup/"+path,{method:body?"POST":"GET",headers:{"Content-Type":"application/json","X-Setup-Token":token},...(body?{body:JSON.stringify(body)}:{})});
 const status=await request("status");$("setup-language").value=status.language;
 $("key-label").hidden=status.environment_key;$("key-status").textContent=status.environment_key?G.t("key_environment"):status.masked_key||"";
 function warn(){try{const u=new URL($("base-url").value);const changed=$("base-url").value.replace(/\/$/,"")!=="https://api.openai.com/v1";$("host-warning").textContent=changed?G.t("provider_warning",{host:u.hostname}):"";$("host-ack-label").hidden=!changed;}catch{}}
 $("base-url").oninput=()=>{$("host-ack").checked=false;warn();};
 function provider(){const host=new URL($("base-url").value).hostname;return {base_url:$("base-url").value,api_key:$("api-key").value,ack_host:$("host-ack").checked?host:"",model:$("model").value,quality:$("quality").value};}
 function paint(){document.querySelectorAll("[data-wizard]").forEach(e=>e.hidden=Number(e.dataset.wizard)!==step);document.querySelectorAll(".stepper li").forEach((e,i)=>e.classList.toggle("active",i+1===step));$("wizard-back").hidden=step===1;$("wizard-next").textContent=G.t(step===4?"complete_setup":"next");warn();}
 $("test-provider").onclick=async()=>{const b=$("test-provider");b.disabled=true;try{await request("provider",provider());$("api-key").value="";const data=await request("test",{});$("models").replaceChildren(...data.models.map(id=>{const o=document.createElement("option");o.value=id;return o;}));if(data.models.length)$("model").value=data.models[0];$("key-status").textContent=G.t("saved");}catch(e){G.error(e);}finally{b.disabled=false;}};
 $("wizard-back").onclick=()=>{step--;paint();};
 $("setup-form").onsubmit=async e=>{e.preventDefault();const b=$("wizard-next");b.disabled=true;G.clear();try{
  if(step===1){await G.setLanguage($("setup-language").value);await request("language",{language:G.lang});}
  if(step===2){await request("provider",provider());$("api-key").value="";}
  if(step===3){if($("password").value.length<10)throw new Error(G.t("password_length"));if($("password").value!==$("confirm").value)throw new Error(G.t("password_confirm"));}
  if(step===4){await request("complete",{password:$("password").value,confirm:$("confirm").value,access_mode:$("access-mode").value,daily_cap:Number($("daily-cap").value)});$("password").value=$("confirm").value="";$("setup-form").hidden=true;$("setup-done").hidden=false;return;}
  step++;paint();
 }catch(err){G.error(err);}finally{b.disabled=false;}};
 document.addEventListener("languagechange",()=>{$("setup-language").value=G.lang;paint();});paint();
})().catch(e=>G.error(e));
