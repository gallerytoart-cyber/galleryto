"use strict";
(async()=>{
 await G.init();const $=G.$.bind(G);
 $("admin-photo").onchange=()=>{$("admin-filename").textContent=$("admin-photo").files[0]?.name||"";};
 $("admin-login").onsubmit=async e=>{e.preventDefault();try{await G.post("/api/login",{password:$("login-password").value});location.reload();}catch(err){G.error(err);}};
 if(!G.info.admin)return;
 $("admin-login").hidden=true;$("admin-content").hidden=false;
 const data=await G.request("/api/admin/settings"),s=data.settings;
 for(const [id,key] of [["base-url","base_url"],["model","model"],["quality","quality"],["access-mode","access_mode"],["daily-cap","daily_cap"],["retention","retention_days"],["default-language","language"]])$(id).value=s[key];
 $("key-label").hidden=data.environment_key;$("forget-key").disabled=data.environment_key;$("key-status").textContent=data.environment_key?G.t("key_environment"):data.masked_key||"";
 function warn(){try{const host=new URL($("base-url").value).hostname,changed=$("base-url").value.replace(/\/$/,"")!=="https://api.openai.com/v1";$("host-warning").textContent=changed?G.t("provider_warning",{host}):"";$("host-ack-label").hidden=!changed;}catch{}}
 $("base-url").oninput=()=>{$("host-ack").checked=false;warn();};warn();
 async function save(){const body={base_url:$("base-url").value,ack_host:$("host-ack").checked?new URL($("base-url").value).hostname:"",api_key:$("api-key").value,model:$("model").value,quality:$("quality").value,access_mode:$("access-mode").value,daily_cap:Number($("daily-cap").value),retention_days:Number($("retention").value),language:$("default-language").value};const result=await G.post("/api/admin/settings",body);$("api-key").value="";$("key-status").textContent=result.masked_key||"";}
 $("settings").onsubmit=async e=>{e.preventDefault();try{await save();G.error(new Error(G.t("saved")));}catch(err){G.error(err);}};
 $("test-provider").onclick=async()=>{try{await save();const result=await G.post("/api/admin/test",{});$("models").replaceChildren(...result.models.map(id=>{const o=document.createElement("option");o.value=id;return o;}));G.error(new Error(G.t("saved")));}catch(e){G.error(e);}};
 $("forget-key").onclick=async()=>{try{await G.request("/api/admin/key",{method:"DELETE"});$("key-status").textContent="";}catch(e){G.error(e);}};
 async function invites(){const result=await G.request("/api/admin/invites");$("invites").replaceChildren();for(const i of result.invites){const p=document.createElement("p");const a=document.createElement("a");a.href="/#invite="+i.id;a.textContent=location.origin+a.getAttribute("href");const b=document.createElement("button");b.textContent=G.t("revoke");b.disabled=!i.active;b.onclick=async()=>{try{await G.request("/api/admin/invites/"+i.id,{method:"DELETE"});invites();}catch(e){G.error(e);}};p.append(a," ",b);$("invites").append(p);}}
 $("new-invite").onclick=async()=>{try{await G.post("/api/admin/invites",{daily_cap:Number($("invite-cap").value)});await invites();}catch(e){G.error(e);}};
 if(location.hash.startsWith("#order="))$("source-order").value=location.hash.slice(7);
 $("add-explore").onsubmit=async e=>{e.preventDefault();try{await G.request("/api/admin/explore",{method:"POST",body:new FormData(e.target)});e.target.reset();$("admin-filename").textContent="";await manage();}catch(err){G.error(err);}};
 async function manage(){const {items}=await G.request("/api/explore");$("manage-explore").replaceChildren();for(const item of items){const form=document.createElement("form");form.className="panel";
  const image=document.createElement("img");image.src=item.url;image.width=120;image.alt="";
  const recipe=document.createElement("textarea");recipe.value=item.recipe;recipe.setAttribute("aria-label",G.t("recipe"));
  const kind=document.createElement("select");for(const k of ["photo","3d"]){const o=document.createElement("option");o.value=k;o.textContent=G.t(k);kind.append(o);}kind.value=item.recipe_kind;kind.setAttribute("aria-label",G.t("recipe_kind"));
  const tags=document.createElement("input");tags.value=item.tags;tags.setAttribute("aria-label",G.t("tags"));
  const label=document.createElement("label"),visible=document.createElement("input");visible.type="checkbox";visible.checked=!!item.visible;label.append(visible,G.t("visible"));
  const b=document.createElement("button");b.textContent=G.t("save");form.append(image,recipe,kind,tags,label,b);form.onsubmit=async e=>{e.preventDefault();try{await G.post("/api/admin/explore/"+item.id,{recipe:recipe.value,recipe_kind:kind.value,tags:tags.value,visible:visible.checked});G.error(new Error(G.t("saved")));}catch(err){G.error(err);}};$("manage-explore").append(form);
 }}
 $("logout").onclick=async()=>{await G.post("/api/logout",{});location.reload();};document.addEventListener("languagechange",()=>{warn();invites().catch(G.error.bind(G));manage().catch(G.error.bind(G));});await invites();await manage();
})().catch(e=>G.error(e));
