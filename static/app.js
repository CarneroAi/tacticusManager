var $ = function(s){return document.querySelector(s)};
var state = {}, page = "war", recordFilter = "all", lastUnread = 0;
var titles = {
  war:["ВОЙНА","Атаки в войне","ТЕКУЩАЯ ВОЙНА"], raids:["РЕЙДЫ","Атаки в рейдах","СЕЗОН РЕЙДОВ"],
  activity:["ПРИСУТСТВИЕ","Присутствие в игре","СОСТАВ ГИЛЬДИИ"], guild:["СОСТАВ","Guild Management","СОСТАВ ГИЛЬДИИ"],
  records:["ЖУРНАЛ","Нарушения и достижения","ЖУРНАЛ ГИЛЬДИИ"], alerts:["ОПОВЕЩЕНИЯ","Оповещения","МОНИТОРИНГ"],
  admin:["УПРАВЛЕНИЕ","Админка","НАСТРОЙКИ"]
};
function call(url,data){
  return fetch(url,{method:data?"POST":"GET",headers:data?{"Content-Type":"application/json"}:{},body:data?JSON.stringify(data):undefined})
    .then(function(r){return r.json().then(function(x){if(!r.ok||x.error)throw Error(x.error||"Ошибка запроса");return x})});
}
function toast(s){var t=$("#toast");t.textContent=s;t.classList.add("show");setTimeout(function(){t.classList.remove("show")},3000)}
function esc(s){return String(s==null?"":s).replace(/[&<>"']/g,function(c){return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]})}
function playerLabel(p){return p.nickname||("Участник "+String(p.userId||"").slice(-5))}
function settings(){return state.settings||{warNorm:5,raidNorm:7,raidBossNorm:3,warPhase:"preparation"}}
function shortDate(s){
  if(!s)return "Нет данных";var n=Number(s);
  if(Number.isFinite(n)&&n>1000000000)return new Date(n*1000).toLocaleString("ru-RU",{day:"2-digit",month:"2-digit",year:"numeric",hour:"2-digit",minute:"2-digit"});
  var d=new Date(s);return isNaN(d)?"Нет данных":d.toLocaleString("ru-RU",{day:"2-digit",month:"2-digit",year:"numeric",hour:"2-digit",minute:"2-digit"})
}
function localInput(s){
  if(!s)return "";var d=new Date(s);if(isNaN(d))return "";
  return new Date(d.getTime()-d.getTimezoneOffset()*60000).toISOString().slice(0,16)
}
function titlebar(){
  var t=titles[page];$("#crumb").textContent="ГИЛЬДИЯ / "+t[0];$("#title").textContent=t[1];
  $("#season-pill").textContent=page==="raids"?"СЕЗОН "+(state.season==null?"—":state.season):t[2]
}
function updateChrome(){
  var members=state.guild&&state.guild.members||[],s=settings();
  $("#guild-name").textContent=state.guild&&state.guild.name||"Гильдия не подключена";
  $("#guild-meta").textContent=(state.guild&&state.guild.tag?"["+state.guild.tag+"] · ":"")+(members.length?members.length+" участников":"Добавьте API-ключ");
  $("#sync-status").textContent=state.syncError?"Ошибка API":(state.syncedAt?"Обновлено "+new Date(state.syncedAt).toLocaleTimeString("ru-RU",{hour:"2-digit",minute:"2-digit"}):"Ожидание синхронизации");
  $("#war-badge").textContent=members.filter(function(p){return p.war<s.warNorm}).length||"";
  $("#raid-badge").textContent=members.filter(function(p){return p.raids<s.raidNorm}).length||"";
  var alertBadge=$("#alerts-badge");if(alertBadge)alertBadge.textContent=state.notificationUnread||"";
  var bell=$("#notification-count");if(bell){bell.textContent=state.notificationUnread||"";bell.classList.toggle("empty-count",!state.notificationUnread)}
}
async function refresh(silent,forceRender){
  try{
    var oldSync=state.syncedAt||"",oldUnread=Number(state.notificationUnread||0);
    var x=await call("/api/state");state=x;updateChrome();
    if(forceRender||!oldSync||oldSync!==(state.syncedAt||""))draw();
    if(Number(state.notificationUnread||0)>oldUnread){
      var newest=(state.notifications||[]).find(function(n){return !n.read});
      if(newest)toast("Новое оповещение: "+newest.title);
    }
    var pop=$("#notification-popover");if(pop)renderPopover(pop);if($("#notification-list"))updateNotificationList();
  }catch(e){if(!silent)toast(e.message)}
}
function metrics(rows){
  var low=rows.filter(function(x){return x.low}).length,total=rows.reduce(function(a,x){return a+x.count},0);
  return '<div class="metrics"><div class="metric"><small>Участников в списке</small><b>'+rows.length+'</b></div><div class="metric"><small>Всего атак</small><b>'+total+'</b></div><div class="metric"><small>Ниже порога</small><b style="color:'+(low?"var(--red)":"var(--green)")+'">'+low+'</b></div></div>'
}
function rankClass(rank){return rank===1?"rank-gold":rank===2?"rank-silver":rank===3?"rank-bronze":""}
function topRankMap(rows,value){
  var sorted=rows.slice().filter(function(p){return Number(p[value]||0)>0}).sort(function(a,b){return Number(b[value]||0)-Number(a[value]||0)});
  var out={},prior=null,rank=0;sorted.forEach(function(p,i){var v=Number(p[value]||0);if(v!==prior){rank=i+1;prior=v}if(rank<=3)out[p.userId]=rank});return out
}
function playerTable(ps,isWar){
  var s=settings(),attackTop=topRankMap(ps,"raids"),damageTop=topRankMap(ps,"raidDamage"),maxPoints=Math.max(0,...ps.map(function(p){return Number(p.warPoints||0)}));
  var html='<div class="table-wrap"><table><thead><tr><th>Участник</th><th>'+(isWar?"Атаки войны":"Атаки сезона")+'</th>'+(isWar?'<th>Очки войны</th>':'<th>Урон</th><th>Атаки по боссам</th>')+'<th>Порог</th><th>Статус</th><th></th></tr></thead><tbody>';
  html+=ps.map(function(p){
    var count=isWar?p.war:p.raids,limit=isWar?s.warNorm:s.raidNorm,low=count<limit;
    var rank=isWar?(Number(p.warPoints||0)===maxPoints&&maxPoints>0?1:0):attackTop[p.userId];
    var extra=isWar?'<td><span class="count '+(Number(p.warPoints||0)===maxPoints&&maxPoints>0?"rank-gold":"")+'">'+Number(p.warPoints||0).toLocaleString("ru-RU")+'</span></td>':
      '<td><span class="count '+(rankClass(damageTop[p.userId])||"")+'">'+Number(p.raidDamage||0).toLocaleString("ru-RU")+'</span></td><td>'+Number(p.raidBossAttacks||0)+'</td>';
    var status=low?'<span class="status bad">НИЖЕ НОРМЫ</span>':'<span class="status good">В НОРМЕ</span>';
    return '<tr><td><div class="player"><div class="player-mark">'+esc(playerLabel(p).slice(0,1).toUpperCase())+'</div><div><b>'+esc(playerLabel(p))+'</b><span class="sub">Ур. '+esc(p.level)+' · '+esc(p.role||"Участник")+'</span></div></div></td><td><div class="count-cell"><span class="count '+(low?"bad":(isWar?"good":rankClass(attackTop[p.userId])))+'">'+count+'</span><div class="bar"><i class="'+(low?"bad":"")+'" style="width:'+Math.min(100,limit?count/limit*100:100)+'%"></i></div></div></td>'+extra+'<td><span class="sub">минимум '+limit+'</span></td><td>'+status+'</td><td><div class="row-actions">'+(isWar?'<button class="icon-btn" data-war="'+esc(p.userId)+'">Атаки / очки</button>':'')+'<button class="icon-btn" data-name="'+esc(p.userId)+'">Ник</button></div></td></tr>'
  }).join("")||'<tr><td colspan="7" class="empty">Участники появятся после подключения API-ключа.</td></tr>';
  return html+"</tbody></table></div>"
}
function players(){
  var s=settings();return (state.guild&&state.guild.members||[]).slice().sort(function(a,b){
    return (page==="raids"?a.raids-b.raids:a.war-b.war)||playerLabel(a).localeCompare(playerLabel(b),"ru")
  })
}
function drawList(){
  var isWar=page==="war",ps=players(),s=settings(),rows=ps.map(function(p){return {count:isWar?p.war:p.raids,low:isWar?p.war<s.warNorm:p.raids<s.raidNorm}});
  var note=isWar?'<div class="banner"><strong>Подсчёт войны.</strong> Guild API не предоставляет атаки войны и очки. Вводите их вручную. Норма сейчас: '+s.warNorm+'.</div>':'<div class="banner"><strong>Рейды.</strong> Счётчики и урон загружаются из Guild Raid API. Лучшие результаты отмечены цветом.</div>';
  $("#content").innerHTML='<div class="intro"><div><h2>'+(isWar?"Боевой состав":"Результаты сезона "+(state.season==null?"":" "+state.season))+'</h2><p>'+(isWar?"Атаки и очки участников в текущей войне.":"Атаки и суммарный урон участников в текущем сезоне рейдов.")+'</p></div><div><button class="button" id="reset-war">Завершить войну</button> <button class="button gold" id="sync">⟳ Синхронизировать</button></div></div>'+note+metrics(rows)+playerTable(ps,isWar);
  $("#sync").onclick=doSync;
  $("#reset-war").onclick=finishWar;
  document.querySelectorAll("[data-war]").forEach(function(b){b.onclick=function(){setWar(b.dataset.war)}});
  document.querySelectorAll("[data-name]").forEach(function(b){b.onclick=function(){setName(b.dataset.name)}});
}
function drawActivity(){
  var ms=state.guild&&state.guild.members||[],s=settings();
  var html='<div class="intro"><div><h2>Присутствие участников</h2><p>Последний вход, уровень и текущие показатели по данным гильдии.</p></div><button class="button gold" id="sync">⟳ Синхронизировать</button></div><div class="table-wrap"><table><thead><tr><th>Участник</th><th>ID</th><th>Уровень</th><th>Роль</th><th>Последняя активность API</th><th>Война</th><th>Рейды</th></tr></thead><tbody>';
  html+=ms.map(function(p){return '<tr><td><b>'+esc(playerLabel(p))+'</b></td><td>'+esc(p.userId)+'</td><td>'+esc(p.level)+'</td><td>'+esc(p.role||"Участник")+'</td><td>'+shortDate(p.lastActivityOn)+'</td><td><span class="count '+(p.war<s.warNorm?"bad":"good")+'">'+p.war+'</span></td><td><span class="count '+(p.raids<s.raidNorm?"bad":"good")+'">'+p.raids+'</span></td></tr>'}).join("")||'<tr><td colspan="7" class="empty">Участники появятся после подключения API-ключа.</td></tr>';
  $("#content").innerHTML=html+"</tbody></table></div>";$("#sync").onclick=doSync
}
function drawGuild(){
  var ms=state.guild&&state.guild.members||[],s=settings(),html='<div class="intro"><div><h2>Список участников гильдии</h2><p>Порядок ID сохранён как его возвращает Guild API.</p></div><button class="button gold" id="sync">⟳ Синхронизировать</button></div><div class="banner">Guild API предоставляет ID, уровень, роль и последнюю активность. Ники редактируются локально.</div><div class="table-wrap"><table><thead><tr><th>ID игрока</th><th>Игровой ник</th><th>Уровень</th><th>Роль</th><th>Последний вход</th><th>Война</th><th>Рейды</th><th></th></tr></thead><tbody>';
  html+=ms.map(function(p){return '<tr><td>'+esc(p.userId)+'</td><td><b>'+esc(p.nickname||"—")+'</b></td><td>'+esc(p.level)+'</td><td>'+esc(p.role||"Участник")+'</td><td>'+shortDate(p.lastActivityOn)+'</td><td><span class="count '+(p.war<s.warNorm?"bad":"good")+'">'+p.war+'</span></td><td><span class="count '+(p.raids<s.raidNorm?"bad":"good")+'">'+p.raids+'</span></td><td><button class="icon-btn" data-name="'+esc(p.userId)+'">Изменить ник</button></td></tr>'}).join("")||'<tr><td colspan="8" class="empty">Подключите API-ключ гильдии.</td></tr>';
  $("#content").innerHTML=html+"</tbody></table></div>";$("#sync").onclick=doSync;
  document.querySelectorAll("[data-name]").forEach(function(b){b.onclick=function(){setName(b.dataset.name)}})
}
function recordKindLabel(kind){return kind==="warning"?"Предупреждение":kind==="achievement"?"Достижение":"Нарушение"}
function drawRecords(){
  var ms=state.guild&&state.guild.members||[],rs=(state.records||[]).filter(function(r){return recordFilter==="all"||r.kind===recordFilter});
  var html='<div class="intro"><div><h2>Нарушения и достижения</h2><p>Автоматические итоги войн и сезонов, выдающиеся результаты и ручные записи.</p></div><button class="button gold" id="add-record">＋ Добавить запись</button></div><div class="filters"><button data-filter="all" class="'+(recordFilter==="all"?"active":"")+'">Все</button><button data-filter="violation" class="'+(recordFilter==="violation"?"active":"")+'">Нарушения</button><button data-filter="warning" class="'+(recordFilter==="warning"?"active":"")+'">Предупреждения</button><button data-filter="achievement" class="'+(recordFilter==="achievement"?"active":"")+'">Достижения</button></div><div class="form-card">';
  html+=rs.map(function(r){
    var p=ms.find(function(x){return x.userId===r.userId}),metric=r.value!=null?'<span class="record-value '+rankClass(Number(r.rank||0))+'">'+Number(r.value).toLocaleString("ru-RU")+(r.metric==="raid_damage"?" урона":r.metric==="war_points"?" очков":"")+'</span>':"";
    return '<div class="record"><div class="record-type '+esc(r.kind)+'">'+recordKindLabel(r.kind)+'</div><div><div class="record-title"><b>'+esc(p?playerLabel(p):(r.playerName||"ID "+r.userId))+'</b> · '+esc(r.description)+' '+metric+(r.action?'<div class="record-action">Рекомендация: '+esc(r.action)+'</div>':"")+'</div><small>'+shortDate(r.created)+'</small></div><button class="icon-btn" data-del="'+esc(r.id)+'">Удалить</button></div>'
  }).join("")||'<div class="empty">Записей пока нет.</div>';
  $("#content").innerHTML=html+"</div>";
  document.querySelectorAll("[data-filter]").forEach(function(b){b.onclick=function(){recordFilter=b.dataset.filter;drawRecords()}});
  $("#add-record").onclick=function(){formRecord(ms)};
  document.querySelectorAll("[data-del]").forEach(function(b){b.onclick=async function(){try{await call("/api/record/delete",{id:b.dataset.del});await refresh(true,true);toast("Запись удалена")}catch(e){toast(e.message)}}})
}
function formRecord(ms){
  if(!ms.length)return toast("Сначала подключите API-ключ гильдии.");
  var modal=document.createElement("div");modal.className="overlay";
  modal.innerHTML='<form class="dialog"><button type="button" class="close">×</button><h2>Новая запись</h2><div class="field"><label>Участник</label><select name="userId">'+ms.map(function(p){return '<option value="'+esc(p.userId)+'">'+esc(playerLabel(p))+'</option>'}).join("")+'</select></div><div class="field"><label>Тип</label><select name="kind"><option value="violation">Нарушение</option><option value="warning">Предупреждение</option><option value="achievement">Достижение</option></select></div><div class="field"><label>Описание</label><textarea required name="description" rows="3" maxlength="300"></textarea></div><button class="button gold">Сохранить запись</button></form>';
  document.body.append(modal);modal.querySelector(".close").onclick=function(){modal.remove()};modal.onclick=function(e){if(e.target===modal)modal.remove()};
  modal.querySelector("form").onsubmit=async function(e){e.preventDefault();var d=Object.fromEntries(new FormData(e.target));try{await call("/api/record",d);modal.remove();await refresh(true,true);toast("Запись добавлена")}catch(x){toast(x.message)}}
}
function timeLeft(value){
  if(!value)return "Не задано";var d=new Date(value);if(isNaN(d))return "Не задано";
  var ms=d-Date.now();if(ms<=0)return "Срок прошёл";
  var days=Math.floor(ms/86400000),hours=Math.floor(ms%86400000/3600000),mins=Math.floor(ms%3600000/60000);
  return (days?days+" д ":"")+hours+" ч "+mins+" мин"
}
function notificationHTML(n,compact){
  var name=(n.read?"Прочитано":"Новое оповещение"),date=shortDate(n.created);
  return '<article class="notification-item '+(n.read?"read":"unread")+'"><div class="notification-item-head"><b>'+esc(n.title)+'</b><time>'+date+'</time></div><p>'+esc(n.body)+'</p>'+(n.read?'<span class="notification-read-label">'+name+'</span>':'<button class="icon-btn" data-notif-read="'+esc(n.id)+'">Прочитано</button>')+'</article>'
}
function renderPopover(pop){
  var unread=(state.notifications||[]).filter(function(n){return !n.read}).slice(0,8);
  pop.innerHTML='<h3>Оповещения <span>'+Number(state.notificationUnread||0)+' новых</span></h3><div class="notification-list">'+(unread.map(function(n){return notificationHTML(n,true)}).join("")||'<div class="empty">Новых оповещений нет.</div>')+'</div><div class="notification-footer"><button class="notification-show-all" data-notif-all>Все оповещения</button><button class="notification-show-all" data-notif-read-all>Прочитать все</button></div>';
  pop.querySelectorAll("[data-notif-read]").forEach(function(b){b.onclick=function(){markNotificationRead(b.dataset.notifRead)}});
  pop.querySelector("[data-notif-all]").onclick=function(){page="alerts";setNav();pop.remove();draw()};
  pop.querySelector("[data-notif-read-all]").onclick=markAllNotificationsRead
}
function togglePopover(){
  var anchor=$("#notification-anchor");if(!anchor)return;var old=$("#notification-popover");if(old){old.remove();return}
  var pop=document.createElement("div");pop.id="notification-popover";pop.className="notification-popover";anchor.append(pop);renderPopover(pop)
}
async function markNotificationRead(id){
  try{var r=await call("/api/notifications/read",{id:id});state=r.state;updateChrome();if($("#notification-popover"))renderPopover($("#notification-popover"));if(page==="alerts")updateNotificationList()}catch(e){toast(e.message)}
}
async function markAllNotificationsRead(){
  try{var r=await call("/api/notifications/read-all",{});state=r.state;updateChrome();if($("#notification-popover"))renderPopover($("#notification-popover"));if(page==="alerts")updateNotificationList()}catch(e){toast(e.message)}
}
function updateNotificationList(){
  var list=$("#notification-list");if(!list)return;
  list.innerHTML=(state.notifications||[]).map(function(n){return notificationHTML(n,false)}).join("")||'<div class="empty">Оповещений пока нет.</div>';
  list.querySelectorAll("[data-notif-read]").forEach(function(b){b.onclick=function(){markNotificationRead(b.dataset.notifRead)}})
}
function drawAlerts(){
  var s=settings(),warStart=s.warBattleStartsAt||"",warEnd=s.warBattleEndAt||"",raidEnd=s.raidSeasonEndAt||"";
  var phase=s.warPhase==="battle"?"Боевые действия":"Подготовка";
  $("#content").innerHTML='<div class="intro"><div><h2>Оповещения и расписание</h2><p>Проверка условий ежеминутно; запрос данных API автоматически раз в час.</p></div><button class="button gold" id="sync">⟳ Синхронизировать сейчас</button></div><div class="metrics"><div class="metric"><small>Фаза войны</small><b>'+phase+'</b></div><div class="metric"><small>До конца боевых действий</small><b>'+timeLeft(warEnd)+'</b></div><div class="metric"><small>До конца сезона рейдов</small><b>'+timeLeft(raidEnd)+'</b></div></div><div class="banner"><strong>Расписание игры.</strong> Сезон войны 29: первая битва назначена на 28.11 в 09:30 UTC после 72 часов подготовки. Для обычных фаз справочник указывает 24 часа подготовки и 36 часов боя; поэтому конец этой боевой фазы предварительно рассчитан на 29.11 21:30 UTC. Сверьте его с игровым таймером. Guild API не сообщает таймеры войны и точный час окончания рейдового сезона 114 (в расписании указано 18–30 ноября). Уточните срок рейда по игровому таймеру; расписание можно изменить ниже.</div><form id="schedule-form" class="form-card"><h3>Текущие сроки</h3><div class="form-grid"><div class="field"><label>Текущий этап войны</label><select name="warPhase"><option value="preparation" '+(s.warPhase!=="battle"?"selected":"")+'>Подготовка</option><option value="battle" '+(s.warPhase==="battle"?"selected":"")+'>Боевые действия</option></select></div><div class="field"><label>Начало боевых действий</label><input type="datetime-local" name="warBattleStartsAt" value="'+localInput(warStart)+'"></div><div class="field"><label>Конец боевых действий</label><input type="datetime-local" name="warBattleEndAt" value="'+localInput(warEnd)+'"></div><div class="field"><label>Окончание сезона рейдов</label><input type="datetime-local" name="raidSeasonEndAt" value="'+localInput(raidEnd)+'"></div><div class="field"><label>Мониторинг API</label><input value="Автоматически раз в час · последнее обновление '+(state.syncedAt?shortDate(state.syncedAt):"ещё не выполнялось")+'" disabled></div></div><button class="button gold">Сохранить расписание</button></form><div class="form-card"><div class="notification-heading"><div><h3>Журнал оповещений</h3><p class="hint">Условия и уведомления сохраняются локально.</p></div><button class="icon-btn" id="read-all">Прочитать все</button></div><div id="notification-list" class="notification-history"></div></div>';
  $("#sync").onclick=doSync;$("#read-all").onclick=markAllNotificationsRead;updateNotificationList();
  $("#schedule-form").onsubmit=async function(e){
    e.preventDefault();var d=Object.fromEntries(new FormData(e.target));
    try{var r=await call("/api/config",d);state=r.state;updateChrome();drawAlerts();toast("Расписание сохранено")}catch(x){toast(x.message)}
  }
}
function drawAdmin(){
  var ms=state.guild&&state.guild.members||[],s=settings();
  var html='<div class="intro"><div><h2>Настройки проекта</h2><p>Ключ, нормы и локальные соответствия ников.</p></div><button class="button" id="sync">⟳ Синхронизировать</button></div><div class="form-card"><h3>Подключение Tacticus API</h3><form id="key-form"><div class="field"><label>API-ключ гильдии</label><input name="apiKey" type="password" autocomplete="new-password" placeholder="'+(state.hasKey?"Ключ уже сохранён. Введите новый для замены.":"Вставьте ключ с разрешениями Guild и Guild Raid")+'"></div><button class="button gold">'+(state.hasKey?"Сохранить новый ключ":"Подключить ключ")+'</button></form><div class="hint">Ключ шифруется Windows DPAPI и хранится локально. Для Guild API нужны разрешения Guild и Guild Raid.</div></div><form id="norm-form" class="form-card"><h3>Нормативы участия</h3><div class="form-grid"><div class="field"><label>Минимум атак в одной войне</label><input name="warNorm" type="number" min="0" max="10" value="'+s.warNorm+'"></div><div class="field"><label>Минимум атак в сезоне рейдов</label><input name="raidNorm" type="number" min="0" max="999" value="'+s.raidNorm+'"></div><div class="field"><label>Порог раннего оповещения по боссам</label><input name="raidBossNorm" type="number" min="0" max="999" value="'+s.raidBossNorm+'"></div></div><button class="button gold">Сохранить нормативы</button><p class="hint">Значения по умолчанию: 5 атак в войне, 7 атак в рейдах и раннее напоминание при менее чем 3 атаках по боссам.</p></form><div class="form-card"><h3>Игровые ники</h3><p class="hint">API возвращает ID участников, но не игровые ники. Добавьте соответствия вручную.</p><div class="table-wrap"><table><thead><tr><th>ID участника</th><th>Уровень</th><th>Никнейм</th><th></th></tr></thead><tbody>';
  html+=ms.map(function(p){return '<tr><td>'+esc(p.userId)+'</td><td>'+esc(p.level)+'</td><td>'+esc(p.nickname||"—")+'</td><td><button class="icon-btn" data-name="'+esc(p.userId)+'">'+(p.nickname?"Изменить":"Добавить")+'</button></td></tr>'}).join("")||'<tr><td colspan="4" class="empty">Сначала подключите ключ гильдии.</td></tr>';
  $("#content").innerHTML=html+"</tbody></table></div></div>";
  $("#sync").onclick=doSync;
  $("#key-form").onsubmit=async function(e){e.preventDefault();try{var r=await call("/api/settings",{apiKey:e.target.apiKey.value});state=r.state;e.target.reset();updateChrome();drawAdmin();toast("Ключ сохранён, данные гильдии получены")}catch(x){toast(x.message)}};
  $("#norm-form").onsubmit=async function(e){e.preventDefault();var d=Object.fromEntries(new FormData(e.target));try{var r=await call("/api/config",d);state=r.state;updateChrome();drawAdmin();toast("Нормативы сохранены")}catch(x){toast(x.message)}};
  document.querySelectorAll("[data-name]").forEach(function(b){b.onclick=function(){setName(b.dataset.name)}})
}
function setNav(){
  document.querySelectorAll(".nav").forEach(function(b){b.classList.toggle("active",b.dataset.page===page)})
}
function draw(){
  titlebar();
  if(page==="war"||page==="raids")drawList();
  else if(page==="activity")drawActivity();
  else if(page==="guild")drawGuild();
  else if(page==="records")drawRecords();
  else if(page==="alerts")drawAlerts();
  else drawAdmin()
}
async function setName(uid){
  var p=(state.guild.members||[]).find(function(x){return x.userId===uid}),name=prompt("Игровой ник участника",p&&p.nickname||"");
  if(name===null)return;
  try{await call("/api/nickname",{userId:uid,nickname:name});await refresh(true,true);toast("Никнейм обновлён")}catch(e){toast(e.message)}
}
async function setWar(uid){
  var p=(state.guild.members||[]).find(function(x){return x.userId===uid});
  var count=prompt("Число атак участника в текущей войне",String(p&&p.war||0));if(count===null)return;
  if(!/^\d+$/.test(count))return toast("Введите целое число");
  var points=prompt("Очки войны (если неизвестны — оставьте прежнее значение)",String(p&&p.warPoints||0));if(points===null)return;
  if(!/^\d+$/.test(points))return toast("Введите целое число очков");
  try{await call("/api/war",{userId:uid,count:Number(count),points:Number(points)});await refresh(true,true);toast("Показатели войны обновлены")}catch(e){toast(e.message)}
}
async function finishWar(){
  if(!confirm("Завершить текущую войну? Будут добавлены нарушения и достижения, затем счётчики обнулятся для следующей войны."))return;
  try{var r=await call("/api/war/finish",{});state=r.state;updateChrome();draw();toast(r.finalized?"Итоги войны добавлены в журнал":"Эта война уже отмечена завершённой")}catch(e){toast(e.message)}
}
async function doSync(){
  try{var r=await call("/api/sync",{});state=r.state;updateChrome();draw();if(state.syncError)throw Error(state.syncError);toast("Данные гильдии обновлены")}catch(e){toast(e.message)}
}
document.querySelectorAll(".nav").forEach(function(b){b.onclick=function(){page=b.dataset.page;setNav();draw()}});
$("#refresh").onclick=doSync;
$("#notification-anchor").onclick=function(e){if(e.target.closest("[data-bell]"))togglePopover()};
document.addEventListener("click",function(e){var pop=$("#notification-popover"),anchor=$("#notification-anchor");if(pop&&anchor&&!anchor.contains(e.target))pop.remove()});
refresh(false,true);
setInterval(function(){refresh(true,false)},30000);
