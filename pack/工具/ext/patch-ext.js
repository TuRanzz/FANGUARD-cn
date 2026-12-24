/* FANGUARD 汉化版 · 云端扩展脚本（p37-remote 起）
   ------------------------------------------------------------
   这个文件由补丁器在打补丁时注入页面，作为 <script id="fgext-js"> 执行。
   手机：APK 启动时从 `cn/patch-ext.js` 拉最新版，缓存到 files/ext/patch-ext.js。
   电脑：启动器 tools/updater/update.py 更新时同步这一份。
   以后新增界面类功能改这里即可，不用重打 APK、不用升 PATCH_VER。

   约定：
   1. 自包含 IIFE，不依赖外部变量，取不到就安静退出；
   2. 全文不要出现 </script> 字面量（用 '<\/script' 或字符串拼接）；
   3. 失败只 console.warn，绝不 throw，避免影响页面主逻辑。
   ------------------------------------------------------------ */
(function () {
  try {
    var VER = 'p45-ext5';
    window.__FGEXT_VER = 'p45-ext5';
    window.__FGEXT_AT = new Date().toISOString();
    window.__FGEXT_API = {
      ver: function () { return VER; },
      /* 往「汉化版工具」面板底下挂一行小字，证明扩展确实在跑 */
      badge: function (txt) {
        try {
          var fold = document.getElementById('fgTrigBox');
          if (!fold || !fold.parentNode) return false;
          var el = document.getElementById('fgextBadge');
          if (!el) {
            el = document.createElement('div');
            el.id = 'fgextBadge';
            el.style.cssText = 'opacity:.55;font-size:11px;margin:6px 0 0 4px;user-select:none';
            fold.parentNode.insertBefore(el, fold.nextSibling);
          }
          el.textContent = txt;
          return true;
        } catch (e) { return false; }
      }
    };
    console.log('[FGEXT] ' + VER + ' loaded');

    /* ---- 计卡器接管（p44 起：口径为「除卡组与手牌外的全部明面区域」，由云端脚本替换内置旧版） ---- */
    (function () {
      var DONE = false;
      var CSS = "#fgct2{position:fixed;right:14px;bottom:96px;z-index:2147483000;font:12px/1.35 'Segoe UI',system-ui,'Microsoft YaHei',sans-serif;color:#e8eef7;background:rgba(10,14,20,.94);border:1px solid #2c3849;border-radius:8px;box-shadow:0 10px 28px rgba(0,0,0,.55);user-select:none;-webkit-user-select:none;overflow:hidden}#fgct2 .bar{display:flex;align-items:center;gap:6px;padding:4px 6px;cursor:move;background:linear-gradient(#1b2433,#141b26);border-bottom:1px solid #2c3849;font-size:11px;color:#9aabc3}#fgct2 .bar .grip{color:#5f738f;letter-spacing:1px}#fgct2 .bar .t{color:#cfe3ff;font-weight:600}#fgct2 .bar .who{color:#7f93ad;font-size:10px}#fgct2 .bar button{margin-left:auto;appearance:none;border:1px solid #35455c;background:#1d2735;color:#b9cbe2;border-radius:4px;font:11px/16px inherit;padding:0 5px;cursor:pointer;height:18px}#fgct2 .bar button+button{margin-left:2px}#fgct2 .bar button:hover{background:#26364a;color:#e6f2ff}#fgct2 table{border-collapse:collapse;margin:0}#fgct2 td,#fgct2 th{border:1px solid #2c3849;padding:3px 9px;text-align:center;min-width:38px;font-weight:400;white-space:nowrap}#fgct2 th.rowh{text-align:right;color:#9aabc3;background:#151d28;padding-right:10px;min-width:96px;font-size:11px}#fgct2 tr.head th{background:#1a2431;color:#86c6ff;font-size:11px;font-weight:600}#fgct2 td.v{font-variant-numeric:tabular-nums;font-weight:700;color:#ffd479;font-size:13px}#fgct2 td.v.up{color:#7dffa8}#fgct2 td.v.zero{color:#5d6f86;font-weight:400}#fgct2 .foot{display:flex;flex-wrap:wrap;gap:4px 10px;padding:3px 8px;font-size:10px;color:#6b7f99;border-top:1px solid #232e3d;background:#0d131b}#fgct2 .foot b{color:#9fb6d1;font-weight:600}#fgct2.min table,#fgct2.min .foot{display:none}";
      var HTML = "<div id=\"fgct2\"><div class=\"bar\"><span class=\"grip\">&#10303;&#10303;</span><span class=\"t\">&#24050;&#30693;&#35302;&#21457;&#35745;&#25968;&#22120;</span><span class=\"who\" id=\"fgct2-who\"></span><button data-act=\"swap\" title=\"&#20132;&#25442;&#33258;&#24049;&#47;&#23545;&#25163;\">&#8645;</button><button data-act=\"reset\" title=\"&#35774;&#24403;&#21069;&#20026;&#36215;&#28857;&#65292;&#20877;&#28857;&#19968;&#27425;&#21462;&#28040;\">&#8635;</button><button data-act=\"rebind\" title=\"重新获取对局：清掉基线、重新绑定当前这一局\">重取</button><button data-act=\"min\" title=\"&#25910;&#36215;/&#23637;&#24320;\">&#8211;</button></div><table><tr><th class=\"rowh\">&#23545;&#25163;</th><td class=\"v zero\" data-p=\"1\" data-t=\"1\">0</td><td class=\"v zero\" data-p=\"1\" data-t=\"4\">0</td><td class=\"v zero\" data-p=\"1\" data-t=\"6\">0</td><td class=\"v zero\" data-p=\"1\" data-t=\"2\">0</td><td class=\"v zero\" data-p=\"1\" data-t=\"5\">0</td></tr><tr class=\"head\"><th class=\"rowh\">&#24050;&#30693;&#35302;&#21457;&#35745;&#25968;&#22120;</th><th>&#36229;&#38480;&#35302;&#21457;</th><th>&#21069;</th><th>&#27835;</th><th>&#24341;</th><th>&#29190;</th></tr><tr><th class=\"rowh\">&#33258;&#24049;</th><td class=\"v zero\" data-p=\"0\" data-t=\"1\">0</td><td class=\"v zero\" data-p=\"0\" data-t=\"4\">0</td><td class=\"v zero\" data-p=\"0\" data-t=\"6\">0</td><td class=\"v zero\" data-p=\"0\" data-t=\"2\">0</td><td class=\"v zero\" data-p=\"0\" data-t=\"5\">0</td></tr></table><div class=\"foot\"><span>对手明面<b id=\"fgct2-t1\">0</b>触发<b id=\"fgct2-s1\">0</b></span><span>自己明面<b id=\"fgct2-t0\">0</b>触发<b id=\"fgct2-s0\">0</b></span></div></div>";
      function install() {
        if (DONE) return true;
        if (!window.__FGCT_TRIG) return false;
        var old = document.getElementById('fgct');
        if (!old || !old.parentNode) return false;
        if (!document.getElementById('fgct2-style')) {
          var st = document.createElement('style');
          st.id = 'fgct2-style';
          st.textContent = CSS;
          (document.head || document.documentElement).appendChild(st);
        }
        try { old.parentNode.removeChild(old); } catch (e0) {}
        document.body.insertAdjacentHTML('beforeend', HTML);
        DONE = true;
        try {
(function(){if(window.__FGCT2_READY)return;window.__FGCT2_READY=true;var TRIG=window['__FGCT'+'_TRIG']||{};var COLS=[1,4,6,2,5];/* 列语义取自 cardMetadata.trigger 文本: 1=over 超限 4=front 前 6=heal 治 2=draw 引 5=critical 爆 */var root=document.getElementById("fgct2");if(!root)return;var bar=root.querySelector(".bar"),who=document.getElementById("fgct2-who");var me=parseInt(localStorage.getItem("fgct.me")||"0",10);if(me!==0&&me!==1)me=0;var base=null,lastDrops=[0,0],lastLog=-1,lastPhase=null;function live(){var s=window.__FGC_S;try{var sv=window.__vgBrowser&&window.__vgBrowser.service;if(sv&&sv.rooms&&sv.rooms.forEach){var best=null,bt=-1;sv.rooms.forEach(function(r){var st=r&&(r.state||r.initial);if(!st||!st.players||st.players.length!==2)return;var t=(r.updated||0)*1000+(st.logTotal||0);if(t>bt){bt=t;best=st;}});if(best){window.__FGC_S=best;s=best;}}}catch(e){}if(s&&s.players&&s.players.length===2)checkRound(s);return s}function checkRound(s){var d=[0,0];for(var i=0;i<2;i++)d[i]=((s.players[i]||{}).drop||[]).length;var nr=false;if(base){if(d[0]<lastDrops[0]||d[1]<lastDrops[1])nr=true;if((s.logTotal||0)<lastLog)nr=true;if(s.phase==="mulligan"&&lastPhase&&lastPhase!=="mulligan")nr=true;}lastDrops=d;lastLog=s.logTotal||0;lastPhase=s.phase;if(nr)base=null;return nr}var ZN={soul:"\u9b42",drop:"\u5f03\u724c",damage:"\u4f24\u5bb3",guardian:"\u5b88\u62a4",checkZone:"\u5224\u5b9a",orderZone:"\u6307\u4ee4",arms:"\u88c5\u5907",attached:"\u7740\u88c5",effectZone:"\u516c\u5f00",removed:"\u5c01\u5b58",exiled:"\u9664\u5916",prison:"\u5c01\u9501",gZone:"G\u533a",monsterBox:"\u602a\u517d",gauge:"\u8ba1\u91cf",buddySoul:"\u4f19\u4f34\u9b42",callCostZone:"\u652f\u4ed8",field:"\u5355\u4f4d",weaponDeck:"\u6b66\u5668",specialMoveZone:"\u7279\u6b8a"};function zoneText(zn){var a=[];for(var k in zn){if(!zn[k])continue;a.push((ZN[k]||k)+zn[k]);}return a.join("  ");}function counts(p){var m={};for(var i=0;i<COLS.length;i++)m[COLS[i]]=0;var tot=0,trg=0,zn={},seen={};if(!p)return{m:m,tot:tot,trg:trg,zn:zn};/* 除卡组与手牌之外的明面区域全部计入（魂、伤害、弃牌、指令、装备、除外、封锁、G区、计量…） */var SKIP={deck:1,hand:1,ride:1,rideDeck:1,deckContents:1,weaponDeck:1,specialMoveZone:1,hearts:1,crests:1};function add(c,z){if(!c||c.hidden||!c.id)return;if(z==="removed"&&c.down===true)return;var u=String(c.uid||c.id+"#"+z);if(seen[u])return;seen[u]=1;tot++;zn[z]=(zn[z]||0)+1;var t=TRIG[c.id];if(t&&m[t]!==undefined){m[t]++;trg++;}}for(var k in p){if(SKIP[k])continue;var v=p[k];if(!v||Object.prototype.toString.call(v)!=="[object Array]")continue;for(var j=0;j<v.length;j++)add(v[j],k);}var f=p.field||[];for(var q=0;q<f.length;q++){var u2=f[q];if(!u2)continue;var us=u2.soul;if(us&&us.length)for(var w=0;w<us.length;w++)add(us[w],"soul");}return{m:m,tot:tot,trg:trg,zn:zn};}/* 开关读的是设置里「实验功能 → 已知触发计数器」，两个钩都要打开才显示面板 */function on(){try{var s=JSON.parse(localStorage.getItem("fanguard-net-v1")||"{}");return !!(s&&s.exp&&s.trig)}catch(e){return false}}function paint(){var s=live();var page=(document.body&&document.body.dataset)?document.body.dataset.page:"";if(!s||!s.players||page!=="battle"||!on()){if(on()&&page==="battle"&&!window.__FGCT_WHY){window.__FGCT_WHY=1;try{console.warn("[FGEXT] panel off: switch on, page battle, but state missing")}catch(_e){}}root.style.display="none";return;}root.style.display="";try{var _r=root.getBoundingClientRect();if(_r.width&&(_r.left>window.innerWidth-40||_r.top>window.innerHeight-30||_r.right<40||_r.bottom<40)){localStorage.removeItem("fgct.pos");root.style.left="";root.style.top="";root.style.right="";root.style.bottom="";}}catch(_e){}who.textContent=(me===0?"我=P1":"我=P2");for(var pi=0;pi<2;pi++){var c=counts(s.players[pi]);for(var ci=0;ci<COLS.length;ci++){var t=COLS[ci],v=c.m[t];if(base){var b=(base[pi]&&base[pi][t])||0;v=Math.max(0,v-b);}var els=root.querySelectorAll("[data-p=\'"+pi+"\'][data-t=\'"+t+"\']");for(var k=0;k<els.length;k++){var el=els[k];el.textContent=v;el.className="v"+(v===0?" zero":(base?" up":""));}}var td=document.getElementById("fgct2-t"+pi),sd=document.getElementById("fgct2-s"+pi);if(td){td.textContent=c.tot;td.title=zoneText(c.zn);}if(sd)sd.textContent=c.trg;}}bar.addEventListener("click",function(e){var b=e.target.closest?e.target.closest("button"):null;if(!b)return;var act=b.getAttribute("data-act");if(act==="swap"){me=1-me;localStorage.setItem("fgct.me",String(me));base=null;paint();}else if(act==="reset"){if(base){base=null;}else{var s=window.__FGC_S;base={0:{},1:{}};if(s&&s.players){for(var pi=0;pi<2;pi++){base[pi]=counts(s.players[pi]).m;}}}paint();}else if(act==="rebind"){base=null;lastDrops=[0,0];lastLog=-1;lastPhase=null;var s2=live();if(s2&&s2.players){who.textContent="已重取";setTimeout(paint,1200);}paint();}else if(act==="min"){root.classList.toggle("min");}});var drag=null;bar.addEventListener("pointerdown",function(e){if(e.target.closest&&e.target.closest("button"))return;var r=root.getBoundingClientRect();drag={dx:e.clientX-r.left,dy:e.clientY-r.top,w:r.width};root.style.right="auto";root.style.bottom="auto";root.style.left=r.left+"px";root.style.top=r.top+"px";try{bar.setPointerCapture(e.pointerId);}catch(_){}});bar.addEventListener("pointermove",function(e){if(!drag)return;var x=Math.max(0,Math.min(window.innerWidth-drag.w,e.clientX-drag.dx));var y=Math.max(0,Math.min(window.innerHeight-30,e.clientY-drag.dy));root.style.left=x+"px";root.style.top=y+"px";localStorage.setItem("fgct.pos",Math.round(x)+","+Math.round(y));});bar.addEventListener("pointerup",function(e){drag=null;try{bar.releasePointerCapture(e.pointerId);}catch(_){}});try{var p=(localStorage.getItem("fgct.pos")||"").split(",");if(p.length===2&&p[0]!==""&&!isNaN(+p[0])){var px=+p[0],py=+p[1],mx=Math.max(0,window.innerWidth-90),my=Math.max(0,window.innerHeight-40);if(px<0||py<0||px>mx||py>my){localStorage.removeItem("fgct.pos");}else{root.style.right="auto";root.style.bottom="auto";root.style.left=px+"px";root.style.top=py+"px";}}}catch(_){}window.__FGCT2={v:2,rebind:function(){base=null;lastDrops=[0,0];lastLog=-1;lastPhase=null;live();paint();},getBase:function(){return base},clearBase:function(){base=null;paint();},state:function(){return live();}};setInterval(paint,400);paint();})();
        } catch (e1) { try { console.warn('[FGEXT] tracker', e1); } catch (e2) {} }
        console.log('[FGEXT] tracker p45 mounted');
        return true;
      }
      if (!install()) {
        var n = 0;
        var timer = setInterval(function () {
          if (install() || ++n > 80) clearInterval(timer);
        }, 200);
      }
    })();
  } catch (e) {
    try { console.warn('[FGEXT] init failed', e); } catch (e2) {}
  }
})();
