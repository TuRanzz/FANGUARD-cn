/* FANGUARD 简体中文 —— 运行期补丁器
 * 把 build_zh.py 的全部改动搬到浏览器里做：官方页面一更新，App 自己下载、自己打完补丁再用。
 * 对外只暴露一个函数：window.__VGPATCH(rawHtml, data) -> 打完补丁的 HTML 字符串
 *   data = { ui, extra, names, text, labels }
 */
(function () {
  'use strict';
  var ORIGIN = 'https://fanguard-d.pages.dev';
  var BS = '\\';
  var BS2 = BS + BS; // python 字符串里的 ' \\\\ ' 是两个反斜杠

  var ZH_NATIONS = "zh:{DragonEmpire:'龙族帝国',DarkStates:'暗邦',BrandtGate:'布兰特之门',"
    + "KeterSanctuary:'王冠圣域',Stoicheia:'基元',LyricalMonasterio:'圣律诗院',"
    + "CrayElemental:'无国家',PersonaSeries:'女神异闻录系列',"
    + "BangDream:'BanG Dream！',BuddyFight:'伙伴对决',CoroCoro:'科罗科罗',"
    + "InazumaEleven:'闪电十一人',Kabutack:'铁甲小宝',KingOfFighters:'拳皇',"
    + "MonsterStrike:'怪物弹珠',Ragnarok:'仙境传说',ShamanKing:'通灵王',"
    + "ToukenRanbu:'刀剑乱舞',Vspo:'VSPO！',WhenTheyCry:'鸣泣之时',DuetNightAbyss:'二重螺旋'}";
  var ZH_ORDERS = "zh:{1:'普通指令',2:'设置指令',3:'闪电指令',4:'触发指令'}";

  /* 翻译记忆化：棋盘重绘时同一批文本会被反复翻译，缓存后每次交互省几百毫秒 */
  var TRANSLATE_MEMO = ";(function(){try{var f=window.__fgTT||translateText;if(f.__fgmemo)return;"
    + "var m=new Map(),cap=12000;"
    + "var w=function(t,d){var key=(document.documentElement.lang||'')+'|#|'+(d||0)+'|#|'+t;"
    + "var v=m.get(key);if(v!==undefined)return v;v=f(t,d);if(m.size>cap)m.clear();m.set(key,v);return v;};"
    + "w.__fgmemo=true;window.__fgTT=w;translateText=w;}catch(e){}})();";

  var POPOVER_SHIM = ";";
  POPOVER_SHIM += "(function(){try{\n"
    + "  if(!window.HTMLElement||!window.HTMLElement.prototype)return;\n"
    + "  var p=window.HTMLElement.prototype;\n"
    + "  if(typeof p.showPopover==='function')return;\n"
    + "  var st=document.createElement('style');\n"
    + "  st.textContent='[popover]:not([data-pop]){display:none !important}[popover][data-pop]{display:block !important}#deckExportDialog:not([data-pop]){display:none !important}';\n"
    + "  (document.head||document.documentElement).appendChild(st);\n"
    + "  p.showPopover=function(){this.setAttribute('data-pop','');};\n"
    + "  p.hidePopover=function(){this.removeAttribute('data-pop');};\n"
    + "  p.togglePopover=function(){this.hasAttribute('data-pop')?this.removeAttribute('data-pop'):this.setAttribute('data-pop','');};\n"
    + "  var m=p.matches;\n"
    + "  p.matches=function(sel){if(sel===':popover-open')return this.hasAttribute('data-pop');return m.call(this,sel);};\n"
    + "}catch(e){}})();";

  // >>> AI_HOOK
var AI_HOOK = "try{if(localStorage.getItem('fanguard-dev')==='1'){window.__FG={get state(){return state},get actor(){return actor},act:function(a){return action(a)},choose:function(id,ids){return action({type:'choose',decisionId:id,choices:ids||[]})},card:function(id){var c=cache[id];return c?{id:c.id,grade:c.grade,cardType:c.cardType,name:c.name,power:c.power,shield:c.shield,clan:c.clan,races:c.races}:null},dbSize:function(){return Object.keys(cache||{}).length}};}}catch(e){}\n";
// <<< AI_HOOK
// >>> NET_UI
var NET_UI = ";(function(){\n  try {\n  /* 汉化版自己的功能面板：顶部栏齿轮旁边多一个同款齿轮按钮，点开是「汉化版工具」，\n     里面放 屏幕方向 + 实验功能（默认关）→ 网络线路（实验性，默认关）。\n     网络线路三档：保持原版 / 尝试国内中转·直连 / 自定义中转。不做自动测速。 */\n  var KEY = 'fanguard-net-v1';\n  /* 国内公共 STUN（真机实测可用的四台，20–50ms） */\n  var CN_STUN = ['stun:hitv.com:3478', 'stun:chat.bilibili.com:3478', 'stun:douyucdn.cn:18000', 'stun:miwifi.com:3478'];\n  var MODES = [\n    ['orig', '保持原版'],\n    ['cn', '尝试国内中转/直连'],\n    ['custom', '自定义中转']\n  ];\n\n  function load() {\n    try {\n      var v = JSON.parse(localStorage.getItem(KEY) || '{}');\n      return v && typeof v === 'object' ? v : {};\n    } catch (e) { return {}; }\n  }\n  function save(v) {\n    try { localStorage.setItem(KEY, JSON.stringify(v)); } catch (e) {}\n  }\n  function state() {\n    var s = load();\n    /* 老版本四档（auto/cn/turn/off）迁到新三档 */\n    if (s.mode === 'auto') s.mode = 'cn';\n    if (s.mode === 'turn') s.mode = 'custom';\n    if (s.mode === 'off') s.mode = 'orig';\n    if (s.mode !== 'orig' && s.mode !== 'cn' && s.mode !== 'custom') s.mode = 'orig';\n    if (!s.turn) s.turn = { urls: '', user: '', pass: '' };\n    s.exp = !!s.exp;\n    s.netOn = !!s.netOn;\n    s.replayOn = !!s.replayOn;\n    return s;\n  }\n  function active(s) { return !!(s.exp && s.netOn); }\n\n  /* ---------- 生效中的服务器列表（保持原版 = 空数组 = 完全不干预） ---------- */\n  function servers() {\n    var s = state();\n    if (!active(s)) return [];\n    if (s.mode === 'orig') return [];\n    if (s.mode === 'custom') {\n      var t = s.turn || {};\n      if (!t.urls) return [];\n      var one = { urls: t.urls };\n      if (t.user) { one.username = t.user; one.credential = t.pass || ''; }\n      return [one];\n    }\n    return CN_STUN.map(function(u) { return { urls: u }; });\n  }\n\n  function install() {\n    var Orig = window.RTCPeerConnection;\n    if (!Orig || Orig.__fgPatched) return;\n    var Patched = function(config, opts) {\n      try {\n        var extra = servers();\n        /* 显式给了空 iceServers 的是局域网模式：不要往里塞外网 STUN */\n        if (config && Array.isArray(config.iceServers) && config.iceServers.length === 0) extra = [];\n        if (extra.length) {\n          config = config ? Object.assign({}, config) : {};\n          var list = (config.iceServers || []).slice();\n          extra.forEach(function(e) {\n            var has = list.some(function(x) {\n              var a = x && x.urls, b = e.urls;\n              return String(a) === String(b) || (Array.isArray(a) && a.indexOf(b) >= 0);\n            });\n            if (!has) list.push(e);\n          });\n          config.iceServers = list;\n        }\n      } catch (e) {}\n      return new Orig(config, opts);\n    };\n    Patched.prototype = Orig.prototype;\n    Patched.__fgPatched = true;\n    window.RTCPeerConnection = Patched;\n    if (window.webkitRTCPeerConnection) window.webkitRTCPeerConnection = Patched;\n  }\n\n  /* ---------- 面板元素 ---------- */\n  var panelEl = null, bodyEl = null, hintEl = null, orientBox = null, replayCb = null, replayHint = null;\n\n  function hintText(s) {\n    if (s.mode === 'orig') return '保持官方设置：不额外加任何服务器，行为与官方一致。';\n    if (s.mode === 'custom') {\n      return s.turn && s.turn.urls\n        ? '已填中转地址：' + s.turn.urls + '。能直连就直连，连不上才走它。'\n        : '留空即可。有需要再把 turn:域名:3478 和账号密码发给你朋友填。';\n    }\n    return '会额外附带 4 台国内公共打洞服务器，能直连时延迟更低；不通就还是走官方。';\n  }\n\n  function refresh() {\n    var s = state();\n    if (hintEl) hintEl.textContent = hintText(s);\n    var turnBox = document.getElementById('netTurnBox');\n    if (turnBox) turnBox.style.display = s.mode === 'custom' ? 'flex' : 'none';\n    if (panelEl) panelEl.style.display = '';   /* 面板常驻：不勾实验功能也能看到勾选框 */\n    var fold = document.getElementById('netPanel');\n    if (fold) fold.style.display = s.exp ? 'flex' : 'none';\n    if (bodyEl) bodyEl.style.display = active(s) ? 'flex' : 'none';\n    if (replayCb) replayCb.checked = s.replayOn;\n    updateReplayHint();\n  }\n\n  function checkRow(text) {\n    var l = document.createElement('label');\n    l.style.cssText = 'display:flex;flex-direction:row;align-items:center;justify-content:flex-start;gap:8px;font-size:13px;padding:3px 0;';\n    var cb = document.createElement('input');\n    cb.type = 'checkbox';\n    cb.style.cssText = 'width:16px;height:16px;flex:0 0 auto;';\n    l.appendChild(cb);\n    l.appendChild(document.createTextNode(text));\n    return { el: l, cb: cb };\n  }\n\n  /* 屏幕方向：优先把设置菜单里注入的那一行搬过来；没有就自己建一个 */\n  function ensureOrientation() {\n    if (!orientBox) return;\n    var sel = document.getElementById('orientSelect');\n    if (sel) {\n      var lbl = sel.closest('label');\n      if (lbl && lbl.parentNode !== orientBox) orientBox.appendChild(lbl);\n      return;\n    }\n    if (orientBox.querySelector('#fgOrientSel')) return;\n    var bridge = window.FanguardOrientation;\n    if (!bridge) return; /* 电脑版不出这一行 */\n    var l = document.createElement('label');\n    l.style.cssText = 'display:flex;align-items:center;justify-content:space-between;gap:8px;font-size:13px;';\n    l.setAttribute('translate', 'no');\n    l.appendChild(document.createTextNode('屏幕方向'));\n    var s = document.createElement('select');\n    s.id = 'fgOrientSel';\n    s.setAttribute('translate', 'no');\n    [['portrait', '竖屏'], ['landscape', '横屏'], ['auto', '自动旋转（测试项）']].forEach(function(m) {\n      var o = document.createElement('option');\n      o.value = m[0]; o.textContent = m[1];\n      s.appendChild(o);\n    });\n    try { s.value = bridge.get() || 'portrait'; } catch (e) {}\n    s.addEventListener('change', function() { try { bridge.set(s.value); } catch (e) {} });\n    l.appendChild(s);\n    orientBox.appendChild(l);\n  }\n\n  /* ---------- 对局结束自动保存回放 ---------- */\n  function replayFolderInfo() {\n    try {\n      if (window.FanguardSaver && window.FanguardSaver.getReplayFolderState) {\n        var raw = window.FanguardSaver.getReplayFolderState();\n        var j = JSON.parse(raw || '{}');\n        return j && typeof j === 'object' ? j : {};\n      }\n    } catch (e) {}\n    return null;\n  }\n  function updateReplayHint() {\n    if (!replayHint) return;\n    var bridge = !!(window.FanguardSaver && window.FanguardSaver.saveReplay);\n    if (bridge) {\n      var j = replayFolderInfo();\n      replayHint.textContent = (j && j.ok)\n        ? '对局结束自动存进：' + (j.label || 'FANGUARD汉化版 缓存文件') + '\\\\回放（日志在 \\\\LOG）'\n        : '打开时选一次文件夹就行；之后每次自动存到所选位置下的「FANGUARD汉化版 缓存文件」。';\n    } else {\n      replayHint.textContent = '对局结束自动存到：工具\\\\自保存的对局回放';\n    }\n  }\n  function onReplayToggle() {\n    var st = state();\n    st.replayOn = !!(replayCb && replayCb.checked);\n    save(st);\n    if (st.replayOn && window.FanguardSaver && window.FanguardSaver.chooseReplayFolder) {\n      var j = replayFolderInfo();\n      if (!j || !j.ok) {\n        window.__fgReplayFolderResult = function(ok, msg) {\n          try {\n            var s2 = state();\n            if (!ok) s2.replayOn = false;\n            save(s2);\n            refresh();\n            if (ok && window.__fgReplayToast) {\n              window.__fgReplayToast(true, '回放将自动保存到 ' + (msg || 'FANGUARD汉化版 缓存文件') + '\\\\回放');\n            }\n          } catch (e) {}\n        };\n        try { window.FanguardSaver.chooseReplayFolder(); } catch (e) {}\n      }\n    }\n    refresh();\n  }\n\n  function mount() {\n    var host = document.querySelector('.header-tools');\n    var gear = document.querySelector('details.settings');\n    if (!host || !gear) return false;\n    if (document.getElementById('fgTools')) { ensureOrientation(); return true; }\n    var s = state();\n\n    /* 复制一个同款齿轮按钮（结构和图标跟设置一模一样） */\n    var box = document.createElement('details');\n    box.id = 'fgTools';\n    box.className = 'settings fg-tools';\n    var sum = gear.querySelector('summary');\n    box.appendChild(sum ? sum.cloneNode(true) : document.createElement('summary'));\n    box.querySelector('summary').setAttribute('title', '汉化版工具');\n\n    panelEl = document.createElement('div');\n    panelEl.className = 'settings-menu fg-panel';\n    panelEl.id = 'fgPanel';\n    /* 固定定位：绝对定位会以 32px 宽的齿轮为包含块，右对齐后左边会跑到屏幕外 */\n    panelEl.style.cssText = 'width:290px;padding:10px 12px;flex-direction:column;gap:6px;position:fixed;right:8px;top:50px;max-height:70vh;overflow-y:auto;';\n    function placePanel() {\n      try {\n        var r = box.getBoundingClientRect();\n        var top = Math.max(44, Math.round(r.bottom + 6));\n        panelEl.style.top = top + 'px';\n        panelEl.style.maxHeight = Math.max(140, innerHeight - top - 10) + 'px';\n      } catch (e) {}\n    }\n\n    var title = document.createElement('div');\n    title.style.cssText = 'font-size:12px;opacity:.6;padding-bottom:2px;';\n    title.textContent = '汉化版工具';\n    panelEl.appendChild(title);\n\n    orientBox = document.createElement('div');\n    orientBox.id = 'fgOrientBox';\n    orientBox.style.cssText = 'display:flex;flex-direction:column;gap:6px;';\n    panelEl.appendChild(orientBox);\n\n    var rep = checkRow('对局结束自动保存回放');\n    rep.el.id = 'fgReplayBox';\n    rep.cb.id = 'fgReplayOn';\n    rep.cb.checked = s.replayOn;\n    panelEl.appendChild(rep.el);\n\n    replayHint = document.createElement('div');\n    replayHint.id = 'fgReplayHint';\n    replayHint.style.cssText = 'font-size:12px;opacity:.75;line-height:1.5;text-align:left;padding:0 0 4px 0;word-break:break-all;';\n    panelEl.appendChild(replayHint);\n\n    rep.cb.addEventListener('change', onReplayToggle);\n    replayCb = rep.cb;\n\n    var exp = checkRow('实验功能（测试项）');\n    exp.el.id = 'netExpBox';\n    exp.cb.checked = s.exp;\n    panelEl.appendChild(exp.el);\n\n    var fold = document.createElement('div');\n    fold.id = 'netPanel';\n    fold.style.cssText = 'display:' + (s.exp ? '' : 'none') + ';flex-direction:column;gap:6px;padding-left:10px;border-left:1px solid rgba(255,255,255,.12);margin-left:2px;';\n\n    var en = checkRow('网络线路（实验性）');\n    en.el.id = 'netEnableBox';\n    en.cb.id = 'netEnable';\n    en.cb.checked = s.netOn;\n    fold.appendChild(en.el);\n\n    bodyEl = document.createElement('div');\n    bodyEl.id = 'netBody';\n    bodyEl.style.cssText = 'display:' + (active(s) ? '' : 'none') + ';flex-direction:column;gap:6px;padding-left:10px;';\n\n    var head = document.createElement('label');\n    head.style.cssText = 'display:flex;flex-direction:row;align-items:center;justify-content:space-between;gap:8px;font-size:13px;width:100%;';\n    head.appendChild(document.createTextNode('线路'));\n    var sel = document.createElement('select');\n    sel.id = 'netSelect';\n    sel.setAttribute('translate', 'no');\n    MODES.forEach(function(m) {\n      var o = document.createElement('option');\n      o.value = m[0]; o.textContent = m[1];\n      sel.appendChild(o);\n    });\n    sel.value = s.mode;\n    head.appendChild(sel);\n    bodyEl.appendChild(head);\n\n    var turnBox = document.createElement('div');\n    turnBox.id = 'netTurnBox';\n    turnBox.style.cssText = 'display:none;flex-direction:column;gap:4px;';\n    ['urls', 'user', 'pass'].forEach(function(k) {\n      var inp = document.createElement('input');\n      inp.id = 'netTurn_' + k;\n      inp.type = k === 'pass' ? 'password' : 'text';\n      inp.placeholder = k === 'urls' ? 'turn:你的域名:3478' : (k === 'user' ? '用户名' : '密码');\n      inp.setAttribute('translate', 'no');\n      inp.style.cssText = 'width:100%;box-sizing:border-box;padding:6px 8px;border-radius:6px;border:1px solid rgba(255,255,255,.18);background:rgba(0,0,0,.35);color:inherit;font-size:12px;';\n      inp.value = (s.turn && s.turn[k]) || '';\n      inp.addEventListener('change', function() {\n        var st = state();\n        st.turn[k] = inp.value.trim();\n        save(st);\n        refresh();\n      });\n      turnBox.appendChild(inp);\n    });\n    bodyEl.appendChild(turnBox);\n\n    hintEl = document.createElement('div');\n    hintEl.id = 'netHint';\n    hintEl.style.cssText = 'font-size:12px;opacity:.75;line-height:1.5;text-align:left;';\n    bodyEl.appendChild(hintEl);\n\n    fold.appendChild(bodyEl);\n    panelEl.appendChild(fold);\n    box.appendChild(panelEl);\n\n    exp.cb.addEventListener('change', function() {\n      var st = state();\n      st.exp = exp.cb.checked;\n      save(st);\n      refresh();\n    });\n    en.cb.addEventListener('change', function() {\n      var st = state();\n      st.netOn = en.cb.checked;\n      save(st);\n      refresh();\n    });\n    sel.addEventListener('change', function() {\n      var st = state();\n      st.mode = sel.value;\n      save(st);\n      refresh();\n    });\n\n    /* 放到齿轮容器旁边（横向并排），而不是塞进 .settings-wrap 里（那是个竖排容器） */\n    var wrap = gear.parentNode;\n    if (wrap && wrap.parentNode === host) host.insertBefore(box, wrap);\n    else if (wrap) wrap.insertBefore(box, gear);\n    else host.appendChild(box);\n\n    ensureOrientation();\n    refresh();\n    try {\n      box.addEventListener('toggle', function () { if (box.open) placePanel(); });\n      window.addEventListener('resize', placePanel);\n      window.addEventListener('orientationchange', placePanel);\n    } catch (e) {}\n    return true;\n  }\n\n  /* 放到当前脚本跑完之后再动手：绝不打断页面自己的初始化 */\n  function boot() {\n    try {\n      state();\n      install();\n      if (!mount()) {\n        document.addEventListener('DOMContentLoaded', mount, { once: true });\n        setTimeout(mount, 300); setTimeout(mount, 1200); setTimeout(mount, 2500);\n      }\n      setTimeout(ensureOrientation, 1500);\n      setTimeout(ensureOrientation, 3000);\n    } catch (e) { try { console.warn('[fg-tools]', e); } catch (_) {} }\n  }\n  setTimeout(boot, 0);\n  } catch (e) { try { console.warn('[fg-tools]', e); } catch (_) {} }\n})();\n\n;(function(){\n  try {\n  /* 对局结束自动保存回放：开关在「汉化版工具」里；不改游戏逻辑，只在结束时替你点一次「导出回放」，\n     截住它生成的 blob 再交给电脑版本地服务 / 手机版 FanguardSaver 落盘。 */\n  var KEY = 'fanguard-net-v1';\n  var origCreate = URL.createObjectURL;\n  var origRevoke = URL.revokeObjectURL;\n  var origClick = HTMLAnchorElement.prototype.click;\n  var blobByUrl = {};\n  var cap = { pending: false, started: 0, waitTimer: 0 };\n  var lastKey = '';\n  var toastEl = null;\n\n  function pageLog(line) {\n    try {\n      if (window.FanguardSaver && window.FanguardSaver.appendLog) {\n        window.FanguardSaver.appendLog(String(line).slice(0, 2000));\n      }\n    } catch (e) {}\n  }\n  function enabled() {\n    try {\n      var s = JSON.parse(localStorage.getItem(KEY) || '{}');\n      return !!(s && s.replayOn);\n    } catch (e) { return false; }\n  }\n  function fgNote(ok, msg) {\n    try { console.log('[fg-replay] ' + (ok ? 'OK' : 'FAIL') + ' ' + msg); } catch (e) {}\n    try { pageLog('[replay] ' + (ok ? 'OK' : 'FAIL') + ' ' + msg); } catch (e) {}\n    try {\n      if (!toastEl) {\n        toastEl = document.createElement('div');\n        toastEl.id = 'fgReplayToast';\n        toastEl.style.cssText = 'position:fixed;left:50%;bottom:22px;transform:translateX(-50%);z-index:99999;background:rgba(20,26,38,.92);color:#e8eef7;font-size:13px;padding:8px 14px;border-radius:8px;border:1px solid rgba(255,255,255,.16);pointer-events:none;transition:opacity .4s;max-width:80vw;text-align:center;';\n        (document.body || document.documentElement).appendChild(toastEl);\n      }\n      toastEl.textContent = msg;\n      toastEl.style.opacity = '1';\n      if (toastEl.__t) clearTimeout(toastEl.__t);\n      toastEl.__t = setTimeout(function() { toastEl.style.opacity = '0'; }, 2600);\n    } catch (e) {}\n  }\n  window.__fgReplayToast = fgNote;\n\n  /* 控制台警告/错误也写进手机端 LOG 文件夹（只记运行信息，不记账号卡组） */\n  try {\n    var ce = console.error, cw = console.warn;\n    console.error = function() {\n      try { pageLog('[error] ' + Array.prototype.join.call(arguments, ' ')); } catch (e) {}\n      return ce.apply(console, arguments);\n    };\n    console.warn = function() {\n      try { pageLog('[warn] ' + Array.prototype.join.call(arguments, ' ')); } catch (e) {}\n      return cw.apply(console, arguments);\n    };\n    window.addEventListener('error', function(ev) {\n      try { pageLog('[error] ' + (ev.message || '') + ' @' + (ev.filename || '') + ':' + (ev.lineno || 0)); } catch (e) {}\n    });\n    window.addEventListener('unhandledrejection', function(ev) {\n      try {\n        var r = ev.reason;\n        pageLog('[reject] ' + (r && (r.stack || r.message) ? (r.stack || r.message) : r));\n      } catch (e) {}\n    });\n  } catch (e) {}\n\n  /* blob URL 映射：导出时 download() 新建 blob URL 再建 <a download> 点击 */\n  URL.createObjectURL = function(b) {\n    var u = origCreate.call(URL, b);\n    try { if (b && typeof b === 'object' && typeof b.size === 'number') blobByUrl[u] = b; } catch (e) {}\n    return u;\n  };\n  URL.revokeObjectURL = function(u) {\n    try { delete blobByUrl[u]; } catch (e) {}\n    return origRevoke.call(URL, u);\n  };\n\n  function pad2(n) { return n < 10 ? '0' + n : '' + n; }\n  function buildName(orig) {\n    var d = new Date();\n    var ts = d.getFullYear() + pad2(d.getMonth() + 1) + pad2(d.getDate()) + '_' + pad2(d.getHours()) + pad2(d.getMinutes()) + pad2(d.getSeconds());\n    var gz = /\\.gz$/i.test(orig || '');\n    var code = '';\n    try {\n      var r = JSON.parse(sessionStorage.getItem('vg-room') || 'null');\n      if (r && r.code) code = '_' + String(r.code).replace(/[^A-Za-z0-9_-]/g, '');\n    } catch (e) {}\n    return '回放_' + ts + code + (gz ? '.json.gz' : '.json');\n  }\n  function bytesToB64(bytes) {\n    var s = '';\n    var CH = 0x8000;\n    for (var i = 0; i < bytes.length; i += CH) {\n      s += String.fromCharCode.apply(null, bytes.subarray(i, Math.min(bytes.length, i + CH)));\n    }\n    return btoa(s);\n  }\n  function fallbackDownload(blob, origName) {\n    try {\n      var u = origCreate.call(URL, blob);\n      var a = document.createElement('a');\n      a.href = u;\n      a.download = origName || 'fight-replay.json.gz';\n      origClick.call(a);\n      setTimeout(function() { try { origRevoke.call(URL, u); } catch (e) {} }, 10000);\n    } catch (e) { fgNote(false, '回放保存失败：' + (e.message || e)); }\n  }\n  function saveBlob(blob, origName) {\n    var name = buildName(origName);\n    try {\n      if (window.FanguardSaver && window.FanguardSaver.saveReplay) {\n        blob.arrayBuffer().then(function(ab) {\n          var b64 = bytesToB64(new Uint8Array(ab));\n          window.FanguardSaver.saveReplay(name, b64);\n        }, function() {\n          fgNote(false, '读不回放数据，改用浏览器下载');\n          fallbackDownload(blob, origName);\n        });\n      } else {\n        // 页面带 <base href=\"https://fanguard-d.pages.dev/\">，相对地址 /__replay_save 会被解析到线上站；\n        // 必须用 location.origin 拼绝对地址，才打得到电脑版本地服务（否则 POST 404 → 回退浏览器下载）。\n        fetch(location.origin + '/__replay_save?name=' + encodeURIComponent(name), { method: 'POST', body: blob })\n          .then(function(r) {\n            if (!r.ok) throw new Error('HTTP ' + r.status);\n            return r.json();\n          })\n          .then(function(j) {\n            if (j && j.ok) fgNote(true, '回放已自动保存：' + name);\n            else { fgNote(false, '回放保存失败，改用浏览器下载'); fallbackDownload(blob, origName); }\n          })\n          .catch(function() { fgNote(false, '回放保存失败，改用浏览器下载'); fallbackDownload(blob, origName); });\n      }\n    } catch (e) {\n      fgNote(false, '回放保存异常：' + (e.message || e));\n      fallbackDownload(blob, origName);\n    }\n  }\n  window.__fgReplaySaved = function(ok, msg) {\n    if (ok) fgNote(true, '回放已自动保存：' + (msg || ''));\n    else fgNote(false, '回放自动保存失败：' + (msg || ''));\n  };\n\n  /* 拦截 <a download> 的点击（导出回放时 download() 会 a.click()） */\n  HTMLAnchorElement.prototype.click = function() {\n    try {\n      if (cap.pending) {\n        var dl = this.getAttribute ? this.getAttribute('download') : '';\n        var href = this.href || '';\n        if (dl && /^blob:/.test(href) && blobByUrl[href]) {\n          var blob = blobByUrl[href];\n          cap.pending = false;\n          if (cap.waitTimer) { clearTimeout(cap.waitTimer); cap.waitTimer = 0; }\n          saveBlob(blob, dl);\n          return;\n        }\n      }\n    } catch (e) {}\n    return origClick.apply(this, arguments);\n  };\n\n  function autoSave() {\n    cap.pending = true;\n    cap.started = Date.now();\n    var btn = document.getElementById('exportReplay');\n    if (!btn) { cap.pending = false; fgNote(false, '没找到保存回放入口'); return; }\n    try { btn.click(); } catch (e) { cap.pending = false; fgNote(false, '触发保存失败：' + (e.message || e)); return; }\n    if (cap.waitTimer) clearTimeout(cap.waitTimer);\n    cap.waitTimer = setTimeout(function() {\n      cap.waitTimer = 0;\n      if (cap.pending) {\n        cap.pending = false;\n        fgNote(false, '自动保存回放失败：取不到回放（可能房主已离开）');\n      }\n    }, 12000);\n  }\n\n  function tick() {\n    if (!enabled()) { lastKey = ''; return; }\n    var ph = document.getElementById('phase');\n    if (!ph) return;\n    var txt = ph.textContent || '';\n    if (!/(获胜|勝利|승리|wins?)/i.test(txt)) { lastKey = ''; return; }\n    var r = null;\n    try { r = JSON.parse(sessionStorage.getItem('vg-room') || 'null'); } catch (e) {}\n    if (!r || !r.peer) return;   /* 只处理联机对局 */\n    var key = String(r.code || '') + '|' + txt;\n    if (lastKey === key) return;\n    lastKey = key;\n    setTimeout(autoSave, 300);\n  }\n  setTimeout(function() { tick(); setInterval(tick, 500); }, 1000);\n  } catch (e) { try { console.warn('[fg-replay]', e); } catch (_) {} }\n})();\n";
// <<< NET_UI
// >>> ORIENT_UI
var ORIENT_UI = ";(function(){\n  /* 屏幕方向选择：只装在安卓自更新版里（有 FanguardOrientation 桥）才显示；电脑版没有桥，这一行不出现。 */\n  function mount(){\n    var bridge=window.FanguardOrientation;\n    if(!bridge||!bridge.get)return false;\n    var menu=document.querySelector('.settings-menu');\n    if(!menu)return false;\n    if(document.getElementById('orientSelect'))return true;\n    var label=document.createElement('label');\n    label.className='orient-row';\n    label.setAttribute('translate','no');\n    label.appendChild(document.createTextNode('屏幕方向'));\n    var sel=document.createElement('select');\n    sel.id='orientSelect';\n    sel.setAttribute('translate','no');\n    [['portrait','竖屏'],['landscape','横屏'],['auto','自动旋转（测试项）']].forEach(function(p){\n      var o=document.createElement('option');\n      o.value=p[0];o.textContent=p[1];sel.appendChild(o);\n    });\n    label.appendChild(sel);\n    var anchor=document.getElementById('openFeedback');\n    if(anchor&&anchor.parentNode===menu){menu.insertBefore(label,anchor.nextSibling);}\n    else{menu.insertBefore(label,menu.firstChild);}\n    try{sel.value=String(bridge.get()||'portrait');}catch(e){}\n    sel.addEventListener('change',function(){try{bridge.set(sel.value);}catch(e){}});\n    return true;\n  }\n  if(!mount()){\n    document.addEventListener('DOMContentLoaded',mount,{once:true});\n    setTimeout(mount,300);setTimeout(mount,1200);setTimeout(mount,2500);\n  }\n})();\n";
// <<< ORIENT_UI
var KO_FALLBACK = "/* ko-fallback: 韩文兜底词表，用于引擎临时拼出来、词典里没有的句子 */\nconst KO_FALLBACK = [[\"[라이드 덱에서 페르소나 라이드를 가진 카드를 1장 공개]으로, 페르소나 소울 티켓을 1장 패에 추가한다.\", \"[从骑升卡组公开 1 张具备人格骑升的卡]，将 1 张人格灵魂券加入手牌。\"], [\"당신의 뱅가드가 페르소나 라이드를 갖고 있다면, 페르소나 소울 티켓을 1장 패에 추가합니다.\", \"若你的先导者具备人格骑升，将 1 张人格灵魂券加入手牌。\"], [\"세로열을 1개 선택하여 그 세로열에 있는 당신의 리어가드 전부를 스탠드시킵니다.\", \"选择 1 个纵列，将该纵列上你所有的后防者重置。\"], [\"‘덱 저장’을 누르면 대전에서 선택할 수 있습니다.\", \"点击「保存卡组」后即可在对战中选择。\"], [\"'덱 저장'을 누르면 대전에서 선택할 수 있습니다.\", \"点击「保存卡组」后即可在对战中选择。\"], [\"당신의 뱅가드가 페르소나 라이드를 갖고 있다면\", \"若你的先导者具备人格骑升\"], [\"페르소나 라이드를 가진 카드를 1장 공개\", \"公开 1 张具备人格骑升的卡\"], [\"대전에서 선택할 수 있습니다\", \"可在大战中选择\"], [\"세로열을 1개 선택하여\", \"选择 1 个纵列并\"], [\"페르소나 소울 티켓\", \"人格灵魂券\"], [\"페르소나 실드 티켓\", \"人格护盾券\"], [\"장을 선택했습니다.\", \"张，已导入。\"], [\"메인·라이드 카드를\", \"主卡组与骑升卡组的卡\"], [\"그 세로열에 있는\", \"该纵列上的\"], [\"가진 카드를 1장\", \"1 张\"], [\"장을 선택했습니다\", \"张，已导入\"], [\"페르소나 라이드\", \"人格骑升\"], [\"리어가드 전부를\", \"所有后防者\"], [\"패에 추가합니다\", \"加入手牌\"], [\"드롭에 놓습니다\", \"放入弃卡区\"], [\"당신의 뱅가드가\", \"若你的先导者\"], [\"당신의 뱅가드를\", \"你的先导者\"], [\"1장을 선택하여\", \"选择 1 张并\"], [\"뱅가드 전부를\", \"所有先导者\"], [\"스탠드시킵니다\", \"重置\"], [\"레스트시킵니다\", \"横置\"], [\"라이드 덱에서\", \"从骑升卡组\"], [\"데미지 존에서\", \"从伤害区\"], [\"바인드 존에서\", \"从封存区\"], [\"패에 추가한다\", \"加入手牌\"], [\"라이드를 가진\", \"具备骑升的\"], [\"라이드를 갖고\", \"具备骑升\"], [\"1개 선택하여\", \"选择 1 个并\"], [\"가져오기 완료\", \"导入完成\"], [\"드로우합니다\", \"抽卡\"], [\"바인드합니다\", \"封存\"], [\"라이드합니다\", \"骑升\"], [\"오더 존에서\", \"从指令区\"], [\"데미지 존에\", \"放到伤害区\"], [\"바인드 존에\", \"放到封存区\"], [\"할 수 있다\", \"可以\"], [\"1장 드로우\", \"抽 1 张卡\"], [\"공개]으로,\", \"公开]，\"], [\"카드를 1장\", \"1 张卡\"], [\"소울 티켓\", \"灵魂券\"], [\"실드 티켓\", \"护盾券\"], [\"추가합니다\", \"加入\"], [\"회복합니다\", \"恢复\"], [\"이동합니다\", \"移动\"], [\"제거합니다\", \"移除\"], [\"파괴합니다\", \"破坏\"], [\"셔플합니다\", \"洗切\"], [\"공개합니다\", \"公开\"], [\"지불합니다\", \"支付\"], [\"실행합니다\", \"执行\"], [\"선택합니다\", \"选择\"], [\"사용합니다\", \"使用\"], [\"라이드 덱\", \"骑升卡组\"], [\"덱 아래로\", \"放到卡组底\"], [\"덱 아래에\", \"放到卡组底\"], [\"오더 존에\", \"放到指令区\"], [\"이상이라면\", \"以上时\"], [\"스탠드시킬\", \"重置\"], [\"리어가드를\", \"后防者\"], [\"버립니다\", \"丢弃\"], [\"찾습니다\", \"寻找\"], [\"놓습니다\", \"放置\"], [\"얻습니다\", \"获得\"], [\"콜합니다\", \"呼唤\"], [\"드롭에서\", \"从弃卡区\"], [\"소울에서\", \"从灵魂\"], [\"서클에서\", \"从圆阵\"], [\"덱 위로\", \"放到卡组顶\"], [\"(R)에\", \"到 (R)\"], [\"(V)에\", \"到 (V)\"], [\"(G)에\", \"到 (G)\"], [\"R에 콜\", \"呼唤到 (R)\"], [\"G에 콜\", \"呼唤到 (G)\"], [\"1장까지\", \"至多 1 张\"], [\"2장까지\", \"至多 2 张\"], [\"3장까지\", \"至多 3 张\"], [\"이하라면\", \"以下时\"], [\"이번 턴\", \"本回合\"], [\"리어가드\", \"后防者\"], [\"인터셉트\", \"拦截\"], [\"크리티컬\", \"暴击\"], [\"그레이드\", \"等级\"], [\"드라이브\", \"驱动\"], [\"드롭으로\", \"放入弃卡区\"], [\"덱 저장\", \"保存卡组\"], [\"줍니다\", \"给予\"], [\"패에서\", \"从手牌\"], [\"덱에서\", \"从卡组\"], [\"소울에\", \"放到灵魂\"], [\"드롭에\", \"放到弃卡区\"], [\"1장을\", \"1 张\"], [\"이 턴\", \"这个回合\"], [\"그 턴\", \"那个回合\"], [\"당신의\", \"你的\"], [\"자신의\", \"自己的\"], [\"상대의\", \"对手的\"], [\"있다면\", \"若持有\"], [\"없다면\", \"若不持有\"], [\"뱅가드\", \"先导者\"], [\"가디언\", \"守护者\"], [\"데미지\", \"伤害\"], [\"트리거\", \"触发\"], [\"코스트\", \"费用\"], [\"드로우\", \"抽卡\"], [\"합니다\", \"。\"], [\"입니다\", \"。\"], [\"전부를\", \"所有\"], [\"라이드\", \"骑升\"], [\"메인 \", \"主要 \"], [\"패로\", \"加入手牌\"], [\"패에\", \"到手牌\"], [\"1장\", \"1 张\"], [\"2장\", \"2 张\"], [\"3장\", \"3 张\"], [\"1개\", \"1 个\"], [\"1회\", \"1 次\"], [\"이상\", \"以上\"], [\"이하\", \"以下\"], [\"서로\", \"双方\"], [\"양쪽\", \"双方\"], [\"까지\", \"至\"], [\"부터\", \"起\"], [\"유닛\", \"单位\"], [\"서클\", \"圆阵\"], [\"소울\", \"灵魂\"], [\"드롭\", \"弃卡区\"], [\"파워\", \"力量\"], [\"실드\", \"护盾\"], [\"배틀\", \"战斗\"], [\"체크\", \"判定\"], [\"카드\", \"卡\"], [\"능력\", \"能力\"], [\"효과\", \"效果\"], [\"스킬\", \"技能\"], [\"목표\", \"目标\"], [\"위치\", \"位置\"], [\"전부\", \"全部\"], [\"모두\", \"全部\"], [\"당신\", \"你\"], [\"자신\", \"自己\"], [\"상대\", \"对手\"], [\"회복\", \"恢复\"], [\"추가\", \"加入\"], [\"공개\", \"公开\"], [\"선택\", \"选择\"], [\"사용\", \"使用\"], [\"발동\", \"发动\"], [\"한다\", \"。\"], [\"된다\", \"。\"], [\"주요\", \"主要\"], [\"패\", \"手牌\"], [\"덱\", \"卡组\"], [\"턴\", \"回合\"], [\"존\", \"区\"], [\"그\", \"该\"], [\"이\", \"此\"], [\"장\", \"张\"], [\"개\", \"个\"]];\nfunction koFallback(text) {\n  const korean = s => (s.match(/[\\uAC00-\\uD7A3]/g) || []).length;\n  const before = korean(text);\n  if (!before) return null;\n  let s = String(text == null ? '' : text);\n  let hit = false;\n  const HG = c => !!c && /[가-힣]/.test(c);\n  /* 单字条目后面紧跟助词（을/를/이/가/은/는）时也算词尾：장+을、개+를 */\n  const PART = /^[을를이가은는]$/;\n  const tail = c => !HG(c) || PART.test(c);\n  for (const p of KO_FALLBACK) {\n    if (!p[0] || s.indexOf(p[0]) < 0) continue;\n    if (p[0].length === 1) {\n      /* 单字条目（이/그 等）必须按词边界匹配：无边界会把 라이드 里的 이 换成「此」 */\n      let out = '', i = 0, any = false;\n      while (i < s.length) {\n        const at = s.indexOf(p[0], i);\n        if (at < 0) { out += s.slice(i); break; }\n        out += s.slice(i, at);\n        if (HG(s.charAt(at - 1)) || !tail(s.charAt(at + 1))) { out += p[0]; }\n        else { out += p[1]; any = true; }\n        i = at + 1;\n      }\n      s = out;\n      if (any) hit = true;\n    } else {\n      s = s.split(p[0]).join(p[1]);\n      hit = true;\n    }\n  }\n  if (!hit) return null;\n  s = s\n    .replace(/\\uD569\\uB2C8\\uB2E4|\\uC2B5\\uB2C8\\uB2E4|\\uC785\\uB2C8\\uB2E4/g, '\\u3002')\n    .replace(/\\uD55C\\uB2E4|\\uB41C\\uB2E4|\\uC774\\uB2E4/g, '\\u3002')\n    .replace(/[\\uC744\\uB97C]/g, '')\n    .replace(/[\\uC774\\uAC00](?=[\\s\\d\\[\\(\\u300c\\u300e,.!\\u3002]|$)/g, '')\n    .replace(/[\\uC740\\uB294](?=[\\s\\d\\[\\(\\u300c\\u300e,.!\\u3002]|$)/g, '')\n    .replace(/\\uC758/g, '\\u7684')\n    .replace(/[\\uC640\\uACFC](?=\\s)/g, '\\u548C');\n  if (korean(s) > 0) s = s.replace(/[\\uAC00-\\uD7A3]+/g, '');\n  s = s\n    .replace(/\\s{2,}/g, ' ')\n    .replace(/\\u3002\\s*\\u3002+/g, '\\u3002')\n    .replace(/\\u3002\\s*\\.+/g, '\\u3002')\n    .replace(/\\.+\\s*\\u3002/g, '\\u3002')\n    .replace(/\\.\\s*$/, '\\u3002')\n    .replace(/\\s+([\\uFF0C\\u3002\\u3001])/g, '$1')\n    .trim();\n  if (!s) return null;\n  if (korean(s) >= before) return null;\n  return s;\n}\n";
var HEARTBEAT = "\n"
    + ";(function(){\n"
    + "  var h=location.hostname;\n"
    + "  if(h!=='127.0.0.1'&&h!=='localhost')return;\n"
    + "  var dead=0;\n"
    + "  setInterval(function(){\n"
    + "    fetch(location.origin+'/__alive?t='+Date.now(),{cache:'no-store'}).then(function(){dead=0;}).catch(function(){\n"
    + "      dead++;\n"
    + "      if(dead<2)return;\n"
    + "      if(!document.getElementById('__hbx')){\n"
    + "        var d=document.createElement('div');\n"
    + "        d.id='__hbx';\n"
    + "        d.style.cssText='position:fixed;inset:0;z-index:2147483647;background:#0b1220;color:#e8eefc;'\n"
    + "          +'display:flex;flex-direction:column;align-items:center;justify-content:center;'\n"
    + "          +'font:16px/2.2 system-ui,sans-serif;text-align:center';\n"
    + "        d.innerHTML='<div style=\"font-size:20px\">本地服务已关闭</div>'\n"
    + "          +'<div style=\"opacity:.65;font-size:13px\">这个窗口可以关掉了</div>';\n"
    + "        document.body.appendChild(d);\n"
    + "      }\n"
    + "      try{window.close();}catch(e){}\n"
    + "    });\n"
    + "  },1000);\n"
    + "})();\n";

  var ZONE_KO_ZH = {
    deck: '卡组', hand: '手牌', soul: '灵魂', drop: '弃卡',
    ride: '骑升卡组', damage: '伤害', prison: '监狱',
    orderZone: '指令区', arms: '装备', attached: '着装',
    effectZone: '公开卡', guardian: '守护者', removed: '封存区',
    checkZone: '触发判定', monsterBox: '怪兽 BOX', gZone: 'G 区',
    specialMoveZone: '必杀技区', crests: '纹章', hearts: '心卡',
    legion: 'D 双斗搭档', gauge: '计量',
    'gauge:星域': '星域计量', 'gauge:バディ': '计量',
    hinamizawaLevel: '雏见泽症候群 Lv 标记',
    'gauge:自己改修': '自我改修计量', 'gauge:時刻印': '时刻印计量',
    'gauge:プラント': '种植计量'
  };

  function countOf(s, sub) {
    var n = 0, i = 0;
    for (;;) {
      i = s.indexOf(sub, i);
      if (i < 0) return n;
      n++;
      i += sub.length;
    }
  }

  // ---- 锚点容忍规则（p64-anchors）：和电脑版 build_zh.py 同一套 ----
  // 官方改页面时常见的三种漂移：同一句复制成多处、函数签名多一个默认参数、
  // UI 文案换写法。规则不再一律「必须恰好 N 处」。
  var MIN1_LABELS = ['text-fallback-1', 'text-fallback-2', 'card-name-fallback',
    'ai-hook', 'act-tag', 'act-tag-guard', 'check-caption', 'format-tag',
    'tag-paralysis', 'tag-rest', 'tag-collab', 'tag-heart', 'tag-energy',
    'btn-ride', 'btn-guard', 'tag-replay', 'tag-click', 'tag-conn',
    'sfx-on', 'sfx-off', 'deck-label-select', 'deck-label-crest',
    'deck-label-ride', 'i18n-trim'];
  var ANCHOR_MODE = {};
  for (var _mi = 0; _mi < MIN1_LABELS.length; _mi++) ANCHOR_MODE[MIN1_LABELS[_mi]] = 'min1';
  var ANCHOR_RULES = null, RULES_VER = null;

  // 云端规则表（几百字节）：以后官方再漂移只改这一份，不用重装 APK。
  async function loadRules() {
    try {
      var r = await fetch('/patch-rules.json?t=' + Date.now(), { cache: 'no-store' });
      if (!r.ok) return;
      var d = await r.json();
      if (!d || typeof d !== 'object') return;
      ANCHOR_RULES = d; RULES_VER = d.ver || null;
      try { console.log('[FGRULES] ' + (RULES_VER || 'embedded') + ' loaded'); } catch (e) {}
    } catch (e) {
      try { console.warn('[FGRULES] skipped: ' + (e && e.message)); } catch (e2) {}
    }
  }

  function modeOf(label) {
    if (ANCHOR_RULES) {
      var m = (ANCHOR_RULES.modes || {})[label];
      if (m) return m;
      var op = ANCHOR_RULES.optional || [];
      for (var i = 0; i < op.length; i++) if (op[i] === label) return 'opt';
    }
    return ANCHOR_MODE[label];
  }

  function rep(s, old, nw, label, expect) {
    if (expect === undefined) expect = 1;
    var mode = modeOf(label);
    if (typeof expect === 'string') { mode = expect; expect = 1; }
    var c = countOf(s, old);
    if (mode === 'opt') return c ? s.split(old).join(nw) : s;
    if (mode === 'min1') {
      if (c < 1) throw new Error('PATCH FAILED [' + label + ']: anchor not found');
      return s.split(old).join(nw);
    }
    // expect === 0 / mode any：可选，找到就换、找不到原样返回。
    if (mode === 'any' || expect === 0) {
      if (c > 1) throw new Error('PATCH FAILED [' + label + ']: expected at most 1 occurrence(s), found ' + c);
      return c === 0 ? s : s.split(old).join(nw);
    }
    if (c !== expect) throw new Error('PATCH FAILED [' + label + ']: expected ' + expect + ' occurrence(s), found ' + c);
    return s.split(old).join(nw);
  }

  /** 从 start 处的 '[' 找到配对的 ']'，跳过字符串里的括号。 */
  function jsonEnd(s, start) {
    var depth = 0, inStr = false, esc = false;
    for (var i = start; i < s.length; i++) {
      var ch = s[i];
      if (inStr) {
        if (esc) { esc = false; }
        else if (ch === '\\') { esc = true; }
        else if (ch === '"') { inStr = false; }
        continue;
      }
      if (ch === '"') { inStr = true; continue; }
      if (ch === '[' || ch === '{') depth++;
      else if (ch === ']' || ch === '}') { depth--; if (depth === 0) return i + 1; }
    }
    throw new Error('JSON array end not found');
  }

  function stripTags(v) {
    return v.replace(/<[^>]+>/g, '').replace(/\s+/g, ' ').trim();
  }

  function patchCsp(s) {
    s = rep(s, "img-src 'self' data: blob: file:;", "img-src 'self' data: blob: file: " + ORIGIN + ";", 'csp-img', 0);
    return rep(s, "base-uri 'none'", "base-uri 'self' " + ORIGIN, 'csp-base-uri', 0);
  }

  function patchAiHook(s) {
    /* 1.0.84 起签名变成 action(a,auto=false)，两版锚点都认 */
    var anchors = ['async function action(a,auto=false){', 'async function action(a){'];
    for (var i = 0; i < anchors.length; i++) {
      if (s.indexOf(anchors[i]) >= 0) return rep(s, anchors[i], AI_HOOK + anchors[i], 'ai-hook');
    }
    return rep(s, 'async function action(a){', AI_HOOK + 'async function action(a){', 'ai-hook');
  }

  // >>> DECKLOG_UI
var DECKLOG_UI = "function fgDeckFetch(url, init) {\n  var u = String(url), o = init || {};\n  /* \u8001 WebView\uff08Chrome < 124\uff09\u7684 ReadableStream \u4e0d\u80fd for await\uff0c\u9875\u9762\u5374\u662f\u8fd9\u4e48\u8bfb\u7684\uff0c\n     \u6240\u4ee5\u8fd9\u91cc\u81ea\u5df1\u62fc\u4e00\u4e2a\u300c\u50cf Response\u300d\u7684\u5bf9\u8c61\uff0cbody \u7528 Symbol.asyncIterator \u4ea4\u4e00\u6574\u5757\u3002 */\n  function fgResponse(st, tx) {\n    var code = st || 200;\n    var text = tx == null ? '' : String(tx);\n    var bytes = new TextEncoder().encode(text);\n    var body = {};\n    body[Symbol.asyncIterator] = function () {\n      var done = false;\n      return {\n        next: function () {\n          if (done) return Promise.resolve({ done: true, value: undefined });\n          done = true;\n          return Promise.resolve({ done: false, value: bytes });\n        }\n      };\n    };\n    return {\n      status: code,\n      ok: code >= 200 && code < 300,\n      body: body,\n      headers: { get: function () { return 'application/json'; } },\n      text: function () { return Promise.resolve(text); },\n      json: function () { return Promise.resolve(JSON.parse(text)); }\n    };\n  }\n  try {\n    if (window.FanguardNet && typeof window.FanguardNet.post === 'function') {\n      var raw = window.FanguardNet.post(u);\n      var r = JSON.parse(raw);\n      if (r && r.status) return Promise.resolve(fgResponse(r.status, r.body));\n      return Promise.reject(new Error((r && r.error) || 'decklog bridge failed'));\n    }\n  } catch (e) { }\n  if (/^(127\\.0\\.0\\.1|localhost)$/.test(location.hostname)) {\n    return fetch(location.origin + '/__decklog?u=' + encodeURIComponent(u), {\n      method: 'POST',\n      headers: { 'content-type': 'application/json' },\n      body: typeof o.body === 'string' ? o.body : '{}'\n    }).then(function (res) {\n      return res.text().then(function (t) { return fgResponse(res.status, t); });\n    });\n  }\n  return fetch(u, o);\n}\ntry { window.fgDeckFetch = fgDeckFetch; } catch (e) { }\n";
// <<< DECKLOG_UI

  var TRIG_CSS = "#fgct{position:fixed;right:14px;bottom:96px;z-index:2147483000;font:12px/1.35 'Segoe UI',system-ui,'Microsoft YaHei',sans-serif;color:#e8eef7;background:rgba(10,14,20,.94);border:1px solid #2c3849;border-radius:8px;box-shadow:0 10px 28px rgba(0,0,0,.55);user-select:none;-webkit-user-select:none;overflow:hidden}#fgct .bar{display:flex;align-items:center;gap:6px;padding:4px 6px;cursor:move;background:linear-gradient(#1b2433,#141b26);border-bottom:1px solid #2c3849;font-size:11px;color:#9aabc3}#fgct .bar .grip{color:#5f738f;letter-spacing:1px}#fgct .bar .t{color:#cfe3ff;font-weight:600}#fgct .bar .who{color:#7f93ad;font-size:10px}#fgct .bar button{margin-left:auto;appearance:none;border:1px solid #35455c;background:#1d2735;color:#b9cbe2;border-radius:4px;font:11px/16px inherit;padding:0 5px;cursor:pointer;height:18px}#fgct .bar button+button{margin-left:2px}#fgct .bar button:hover{background:#26364a;color:#e6f2ff}#fgct table{border-collapse:collapse;margin:0}#fgct td,#fgct th{border:1px solid #2c3849;padding:3px 9px;text-align:center;min-width:38px;font-weight:400;white-space:nowrap}#fgct th.rowh{text-align:right;color:#9aabc3;background:#151d28;padding-right:10px;min-width:96px;font-size:11px}#fgct tr.head th{background:#1a2431;color:#86c6ff;font-size:11px;font-weight:600}#fgct td.v{font-variant-numeric:tabular-nums;font-weight:700;color:#ffd479;font-size:13px}#fgct td.v.up{color:#7dffa8}#fgct td.v.zero{color:#5d6f86;font-weight:400}#fgct .foot{display:flex;flex-wrap:wrap;gap:4px 10px;padding:3px 8px;font-size:10px;color:#6b7f99;border-top:1px solid #232e3d;background:#0d131b}#fgct .foot b{color:#9fb6d1;font-weight:600}#fgct.min table,#fgct.min .foot{display:none}";
  var TRIG_HTML = "<div id=\"fgct\"><div class=\"bar\"><span class=\"grip\">&#10303;&#10303;</span><span class=\"t\">&#24050;&#30693;&#35302;&#21457;&#35745;&#25968;&#22120;</span><span class=\"who\" id=\"fgct-who\"></span><button data-act=\"swap\" title=\"&#20132;&#25442;&#33258;&#24049;&#47;&#23545;&#25163;\">&#8645;</button><button data-act=\"reset\" title=\"&#35774;&#24403;&#21069;&#20026;&#36215;&#28857;&#65292;&#20877;&#28857;&#19968;&#27425;&#21462;&#28040;\">&#8635;</button><button data-act=\"rebind\" title=\"重新获取对局：清掉基线、重新绑定当前这一局\">重取</button><button data-act=\"min\" title=\"&#25910;&#36215;/&#23637;&#24320;\">&#8211;</button></div><table><tr><th class=\"rowh\">&#23545;&#25163;</th><td class=\"v zero\" data-p=\"1\" data-t=\"1\">0</td><td class=\"v zero\" data-p=\"1\" data-t=\"4\">0</td><td class=\"v zero\" data-p=\"1\" data-t=\"6\">0</td><td class=\"v zero\" data-p=\"1\" data-t=\"2\">0</td><td class=\"v zero\" data-p=\"1\" data-t=\"5\">0</td></tr><tr class=\"head\"><th class=\"rowh\">&#24050;&#30693;&#35302;&#21457;&#35745;&#25968;&#22120;</th><th>&#36229;&#38480;&#35302;&#21457;</th><th>&#21069;</th><th>&#27835;</th><th>&#24341;</th><th>&#29190;</th></tr><tr><th class=\"rowh\">&#33258;&#24049;</th><td class=\"v zero\" data-p=\"0\" data-t=\"1\">0</td><td class=\"v zero\" data-p=\"0\" data-t=\"4\">0</td><td class=\"v zero\" data-p=\"0\" data-t=\"6\">0</td><td class=\"v zero\" data-p=\"0\" data-t=\"2\">0</td><td class=\"v zero\" data-p=\"0\" data-t=\"5\">0</td></tr></table><div class=\"foot\"><span>对手明面<b id=\"fgct-t1\">0</b>触发<b id=\"fgct-s1\">0</b></span><span>自己明面<b id=\"fgct-t0\">0</b>触发<b id=\"fgct-s0\">0</b></span></div></div>";
  var TRIG_JS = "<script id=\"fgct-js\">(function(){if(window.__FGCT_READY)return;window.__FGCT_READY=true;var TRIG=__TRIG__;var COLS=[1,4,6,2,5];window.__FGCT_TRIG=TRIG;/* 列语义取自 cardMetadata.trigger 文本: 1=over 超限 4=front 前 6=heal 治 2=draw 引 5=critical 爆 */var root=document.getElementById(\"fgct\");if(!root)return;var bar=root.querySelector(\".bar\"),who=document.getElementById(\"fgct-who\");var me=parseInt(localStorage.getItem(\"fgct.me\")||\"0\",10);if(me!==0&&me!==1)me=0;var base=null,lastDrops=[0,0],lastLog=-1,lastPhase=null;function live(){var s=window.__FGC_S;try{var sv=window.__vgBrowser&&window.__vgBrowser.service;if(sv&&sv.rooms&&sv.rooms.forEach){var best=null,bt=-1;sv.rooms.forEach(function(r){var st=r&&(r.state||r.initial);if(!st||!st.players||st.players.length!==2)return;var t=(r.updated||0)*1000+(st.logTotal||0);if(t>bt){bt=t;best=st;}});if(best){window.__FGC_S=best;s=best;}}}catch(e){}if(s&&s.players&&s.players.length===2)checkRound(s);return s}function checkRound(s){var d=[0,0];for(var i=0;i<2;i++)d[i]=((s.players[i]||{}).drop||[]).length;var nr=false;if(base){if(d[0]<lastDrops[0]||d[1]<lastDrops[1])nr=true;if((s.logTotal||0)<lastLog)nr=true;if(s.phase===\"mulligan\"&&lastPhase&&lastPhase!==\"mulligan\")nr=true;}lastDrops=d;lastLog=s.logTotal||0;lastPhase=s.phase;if(nr)base=null;return nr}var ZN={soul:\"\\u9b42\",drop:\"\\u5f03\\u724c\",damage:\"\\u4f24\\u5bb3\",guardian:\"\\u5b88\\u62a4\",checkZone:\"\\u5224\\u5b9a\",orderZone:\"\\u6307\\u4ee4\",arms:\"\\u88c5\\u5907\",attached:\"\\u7740\\u88c5\",effectZone:\"\\u516c\\u5f00\",removed:\"\\u5c01\\u5b58\",exiled:\"\\u9664\\u5916\",prison:\"\\u5c01\\u9501\",gZone:\"G\\u533a\",monsterBox:\"\\u602a\\u517d\",gauge:\"\\u8ba1\\u91cf\",buddySoul:\"\\u4f19\\u4f34\\u9b42\",callCostZone:\"\\u652f\\u4ed8\",field:\"\\u5355\\u4f4d\",weaponDeck:\"\\u6b66\\u5668\",specialMoveZone:\"\\u7279\\u6b8a\"};function zoneText(zn){var a=[];for(var k in zn){if(!zn[k])continue;a.push((ZN[k]||k)+zn[k]);}return a.join(\"  \");}function counts(p){var m={};for(var i=0;i<COLS.length;i++)m[COLS[i]]=0;var tot=0,trg=0,zn={},seen={};if(!p)return{m:m,tot:tot,trg:trg,zn:zn};/* 除卡组与手牌之外的明面区域全部计入（魂、伤害、弃牌、指令、装备、除外、封锁、G区、计量…） */var SKIP={deck:1,hand:1,ride:1,rideDeck:1,deckContents:1,weaponDeck:1,specialMoveZone:1,hearts:1,crests:1};function add(c,z){if(!c||c.hidden||!c.id)return;if(z===\"removed\"&&c.down===true)return;var u=String(c.uid||c.id+\"#\"+z);if(seen[u])return;seen[u]=1;tot++;zn[z]=(zn[z]||0)+1;var t=TRIG[c.id];if(t&&m[t]!==undefined){m[t]++;trg++;}}for(var k in p){if(SKIP[k])continue;var v=p[k];if(!v||Object.prototype.toString.call(v)!==\"[object Array]\")continue;for(var j=0;j<v.length;j++)add(v[j],k);}var f=p.field||[];for(var q=0;q<f.length;q++){var u2=f[q];if(!u2)continue;var us=u2.soul;if(us&&us.length)for(var w=0;w<us.length;w++)add(us[w],\"soul\");}return{m:m,tot:tot,trg:trg,zn:zn};}/* 开关读的是设置里「实验功能 → 已知触发计数器」，两个钩都要打开才显示面板 */function on(){try{var s=JSON.parse(localStorage.getItem(\"fanguard-net-v1\")||\"{}\");return !!(s&&s.exp&&s.trig)}catch(e){return false}}function paint(){var s=live();var page=(document.body&&document.body.dataset)?document.body.dataset.page:\"\";if(!s||!s.players||page!==\"battle\"||!on()){root.style.display=\"none\";return;}root.style.display=\"\";who.textContent=(me===0?\"我=P1\":\"我=P2\");for(var pi=0;pi<2;pi++){var c=counts(s.players[pi]);for(var ci=0;ci<COLS.length;ci++){var t=COLS[ci],v=c.m[t];if(base){var b=(base[pi]&&base[pi][t])||0;v=Math.max(0,v-b);}var els=root.querySelectorAll(\"[data-p=\\'\"+pi+\"\\'][data-t=\\'\"+t+\"\\']\");for(var k=0;k<els.length;k++){var el=els[k];el.textContent=v;el.className=\"v\"+(v===0?\" zero\":(base?\" up\":\"\"));}}var td=document.getElementById(\"fgct-t\"+pi),sd=document.getElementById(\"fgct-s\"+pi);if(td){td.textContent=c.tot;td.title=zoneText(c.zn);}if(sd)sd.textContent=c.trg;}}bar.addEventListener(\"click\",function(e){var b=e.target.closest?e.target.closest(\"button\"):null;if(!b)return;var act=b.getAttribute(\"data-act\");if(act===\"swap\"){me=1-me;localStorage.setItem(\"fgct.me\",String(me));base=null;paint();}else if(act===\"reset\"){if(base){base=null;}else{var s=window.__FGC_S;base={0:{},1:{}};if(s&&s.players){for(var pi=0;pi<2;pi++){base[pi]=counts(s.players[pi]).m;}}}paint();}else if(act===\"rebind\"){base=null;lastDrops=[0,0];lastLog=-1;lastPhase=null;var s2=live();if(s2&&s2.players){who.textContent=\"已重取\";setTimeout(paint,1200);}paint();}else if(act===\"min\"){root.classList.toggle(\"min\");}});var drag=null;bar.addEventListener(\"pointerdown\",function(e){if(e.target.closest&&e.target.closest(\"button\"))return;var r=root.getBoundingClientRect();drag={dx:e.clientX-r.left,dy:e.clientY-r.top,w:r.width};root.style.right=\"auto\";root.style.bottom=\"auto\";root.style.left=r.left+\"px\";root.style.top=r.top+\"px\";try{bar.setPointerCapture(e.pointerId);}catch(_){}});bar.addEventListener(\"pointermove\",function(e){if(!drag)return;var x=Math.max(0,Math.min(window.innerWidth-drag.w,e.clientX-drag.dx));var y=Math.max(0,Math.min(window.innerHeight-30,e.clientY-drag.dy));root.style.left=x+\"px\";root.style.top=y+\"px\";localStorage.setItem(\"fgct.pos\",Math.round(x)+\",\"+Math.round(y));});bar.addEventListener(\"pointerup\",function(e){drag=null;try{bar.releasePointerCapture(e.pointerId);}catch(_){}});try{var p=(localStorage.getItem(\"fgct.pos\")||\"\").split(\",\");if(p.length===2&&p[0]!==\"\"&&!isNaN(+p[0])){root.style.right=\"auto\";root.style.bottom=\"auto\";root.style.left=(+p[0])+\"px\";root.style.top=(+p[1])+\"px\";}}catch(_){}window.__FGCT={v:2,rebind:function(){base=null;lastDrops=[0,0];lastLog=-1;lastPhase=null;live();paint();},getBase:function(){return base},clearBase:function(){base=null;paint();},state:function(){return live();}};setInterval(paint,400);paint();})();</script>";

  /* 已知触发计数器：只统计双方弃牌区里公开的触发，默认隐藏，设置里开关打开才显示 */
var PINCH_ZOOM = "\n;(function(){\n  var sc=1,base=1,d0=0,pinch=false,lastTap=0,host=document.documentElement;\n  var raf=0,want=1,busy=false;\n  function d(t){var dx=t[0].clientX-t[1].clientX,dy=t[0].clientY-t[1].clientY;return(Math.sqrt(dx*dx+dy*dy))||1;}\n  function clamp(v){v=v<1?1:(v>3?3:v);return Math.round(v*50)/50;}\n  /* \u634f\u5408\u8fc7\u7a0b\u4e2d\u53ea\u505a transform \u9884\u89c8\uff08\u5408\u6210\u5c42\uff0c\u4e0d\u89e6\u53d1\u91cd\u6392\uff09\uff0c\u677e\u624b\u624d\u843d\u5230 zoom \u5e76\u91cd\u6392\u4e00\u6b21 */\n  function paint(){\n    raf=0;\n    if(want===sc)return;\n    sc=want;\n    host.style.transformOrigin='0 0';\n    host.style.transform=(sc===1?'':'scale('+sc+')');\n  }\n  function preview(v){\n    want=clamp(v);\n    if(!raf)raf=requestAnimationFrame(paint);\n  }\n  function commit(){\n    if(raf){cancelAnimationFrame(raf);raf=0;}\n    sc=want;\n    host.style.transform='';\n    host.style.zoom=(sc===1?'':sc);\n    try{window.dispatchEvent(new Event('resize'));}catch(e){}\n  }\n  window.addEventListener('touchstart',function(e){\n    if(e.touches.length===2){\n      pinch=true;d0=d(e.touches);base=sc;want=sc;\n      if(!busy){busy=true;document.body.style.transition='none';}\n    }\n  },{passive:true});\n  window.addEventListener('touchmove',function(e){\n    if(pinch&&e.touches.length===2){e.preventDefault();preview(base*(d(e.touches)/d0));}\n  },{passive:false});\n  window.addEventListener('touchend',function(e){\n    if(e.touches.length<2){\n      if(pinch){pinch=false;d0=0;commit();busy=false;document.body.style.transition='';}\n    }\n    if(e.touches.length===0){\n      var now=Date.now();\n      if(now-lastTap<280&&sc>1.01){want=1;commit();lastTap=0;return;}\n      lastTap=now;\n    }\n  },{passive:true});\n  window.addEventListener('touchcancel',function(){\n    if(pinch){pinch=false;d0=0;commit();busy=false;document.body.style.transition='';}\n  },{passive:true});\n})();\n";

  var TRIG_CSS = "#fgct{position:fixed;right:14px;bottom:96px;z-index:2147483000;font:12px/1.35 'Segoe UI',system-ui,'Microsoft YaHei',sans-serif;color:#e8eef7;background:rgba(10,14,20,.94);border:1px solid #2c3849;border-radius:8px;box-shadow:0 10px 28px rgba(0,0,0,.55);user-select:none;-webkit-user-select:none;overflow:hidden}#fgct .bar{display:flex;align-items:center;gap:6px;padding:4px 6px;cursor:move;background:linear-gradient(#1b2433,#141b26);border-bottom:1px solid #2c3849;font-size:11px;color:#9aabc3}#fgct .bar .grip{color:#5f738f;letter-spacing:1px}#fgct .bar .t{color:#cfe3ff;font-weight:600}#fgct .bar .who{color:#7f93ad;font-size:10px}#fgct .bar button{margin-left:auto;appearance:none;border:1px solid #35455c;background:#1d2735;color:#b9cbe2;border-radius:4px;font:11px/16px inherit;padding:0 5px;cursor:pointer;height:18px}#fgct .bar button+button{margin-left:2px}#fgct .bar button:hover{background:#26364a;color:#e6f2ff}#fgct table{border-collapse:collapse;margin:0}#fgct td,#fgct th{border:1px solid #2c3849;padding:3px 9px;text-align:center;min-width:38px;font-weight:400;white-space:nowrap}#fgct th.rowh{text-align:right;color:#9aabc3;background:#151d28;padding-right:10px;min-width:96px;font-size:11px}#fgct tr.head th{background:#1a2431;color:#86c6ff;font-size:11px;font-weight:600}#fgct td.v{font-variant-numeric:tabular-nums;font-weight:700;color:#ffd479;font-size:13px}#fgct td.v.up{color:#7dffa8}#fgct td.v.zero{color:#5d6f86;font-weight:400}#fgct .foot{display:flex;flex-wrap:wrap;gap:4px 10px;padding:3px 8px;font-size:10px;color:#6b7f99;border-top:1px solid #232e3d;background:#0d131b}#fgct .foot b{color:#9fb6d1;font-weight:600}#fgct.min table,#fgct.min .foot{display:none}";
  var TRIG_HTML = "<div id=\"fgct\"><div class=\"bar\"><span class=\"grip\">&#10303;&#10303;</span><span class=\"t\">&#24050;&#30693;&#35302;&#21457;&#35745;&#25968;&#22120;</span><span class=\"who\" id=\"fgct-who\"></span><button data-act=\"swap\" title=\"&#20132;&#25442;&#33258;&#24049;&#47;&#23545;&#25163;\">&#8645;</button><button data-act=\"reset\" title=\"&#35774;&#24403;&#21069;&#20026;&#36215;&#28857;&#65292;&#20877;&#28857;&#19968;&#27425;&#21462;&#28040;\">&#8635;</button><button data-act=\"rebind\" title=\"重新获取对局：清掉基线、重新绑定当前这一局\">重取</button><button data-act=\"min\" title=\"&#25910;&#36215;/&#23637;&#24320;\">&#8211;</button></div><table><tr><th class=\"rowh\">&#23545;&#25163;</th><td class=\"v zero\" data-p=\"1\" data-t=\"1\">0</td><td class=\"v zero\" data-p=\"1\" data-t=\"4\">0</td><td class=\"v zero\" data-p=\"1\" data-t=\"6\">0</td><td class=\"v zero\" data-p=\"1\" data-t=\"2\">0</td><td class=\"v zero\" data-p=\"1\" data-t=\"5\">0</td></tr><tr class=\"head\"><th class=\"rowh\">&#24050;&#30693;&#35302;&#21457;&#35745;&#25968;&#22120;</th><th>&#36229;&#38480;&#35302;&#21457;</th><th>&#21069;</th><th>&#27835;</th><th>&#24341;</th><th>&#29190;</th></tr><tr><th class=\"rowh\">&#33258;&#24049;</th><td class=\"v zero\" data-p=\"0\" data-t=\"1\">0</td><td class=\"v zero\" data-p=\"0\" data-t=\"4\">0</td><td class=\"v zero\" data-p=\"0\" data-t=\"6\">0</td><td class=\"v zero\" data-p=\"0\" data-t=\"2\">0</td><td class=\"v zero\" data-p=\"0\" data-t=\"5\">0</td></tr></table><div class=\"foot\"><span>对手明面<b id=\"fgct-t1\">0</b>触发<b id=\"fgct-s1\">0</b></span><span>自己明面<b id=\"fgct-t0\">0</b>触发<b id=\"fgct-s0\">0</b></span></div></div>";
  var TRIG_JS = "<script id=\"fgct-js\">(function(){if(window.__FGCT_READY)return;window.__FGCT_READY=true;var TRIG=__TRIG__;var COLS=[1,4,6,2,5];window.__FGCT_TRIG=TRIG;/* 列语义取自 cardMetadata.trigger 文本: 1=over 超限 4=front 前 6=heal 治 2=draw 引 5=critical 爆 */var root=document.getElementById(\"fgct\");if(!root)return;var bar=root.querySelector(\".bar\"),who=document.getElementById(\"fgct-who\");var me=parseInt(localStorage.getItem(\"fgct.me\")||\"0\",10);if(me!==0&&me!==1)me=0;var base=null,lastDrops=[0,0],lastLog=-1,lastPhase=null;function live(){var s=window.__FGC_S;try{var sv=window.__vgBrowser&&window.__vgBrowser.service;if(sv&&sv.rooms&&sv.rooms.forEach){var best=null,bt=-1;sv.rooms.forEach(function(r){var st=r&&(r.state||r.initial);if(!st||!st.players||st.players.length!==2)return;var t=(r.updated||0)*1000+(st.logTotal||0);if(t>bt){bt=t;best=st;}});if(best){window.__FGC_S=best;s=best;}}}catch(e){}if(s&&s.players&&s.players.length===2)checkRound(s);return s}function checkRound(s){var d=[0,0];for(var i=0;i<2;i++)d[i]=((s.players[i]||{}).drop||[]).length;var nr=false;if(base){if(d[0]<lastDrops[0]||d[1]<lastDrops[1])nr=true;if((s.logTotal||0)<lastLog)nr=true;if(s.phase===\"mulligan\"&&lastPhase&&lastPhase!==\"mulligan\")nr=true;}lastDrops=d;lastLog=s.logTotal||0;lastPhase=s.phase;if(nr)base=null;return nr}var ZN={soul:\"\\u9b42\",drop:\"\\u5f03\\u724c\",damage:\"\\u4f24\\u5bb3\",guardian:\"\\u5b88\\u62a4\",checkZone:\"\\u5224\\u5b9a\",orderZone:\"\\u6307\\u4ee4\",arms:\"\\u88c5\\u5907\",attached:\"\\u7740\\u88c5\",effectZone:\"\\u516c\\u5f00\",removed:\"\\u5c01\\u5b58\",exiled:\"\\u9664\\u5916\",prison:\"\\u5c01\\u9501\",gZone:\"G\\u533a\",monsterBox:\"\\u602a\\u517d\",gauge:\"\\u8ba1\\u91cf\",buddySoul:\"\\u4f19\\u4f34\\u9b42\",callCostZone:\"\\u652f\\u4ed8\",field:\"\\u5355\\u4f4d\",weaponDeck:\"\\u6b66\\u5668\",specialMoveZone:\"\\u7279\\u6b8a\"};function zoneText(zn){var a=[];for(var k in zn){if(!zn[k])continue;a.push((ZN[k]||k)+zn[k]);}return a.join(\"  \");}function counts(p){var m={};for(var i=0;i<COLS.length;i++)m[COLS[i]]=0;var tot=0,trg=0,zn={},seen={};if(!p)return{m:m,tot:tot,trg:trg,zn:zn};/* 除卡组与手牌之外的明面区域全部计入（魂、伤害、弃牌、指令、装备、除外、封锁、G区、计量…） */var SKIP={deck:1,hand:1,ride:1,rideDeck:1,deckContents:1,weaponDeck:1,specialMoveZone:1,hearts:1,crests:1};function add(c,z){if(!c||c.hidden||!c.id)return;if(z===\"removed\"&&c.down===true)return;var u=String(c.uid||c.id+\"#\"+z);if(seen[u])return;seen[u]=1;tot++;zn[z]=(zn[z]||0)+1;var t=TRIG[c.id];if(t&&m[t]!==undefined){m[t]++;trg++;}}for(var k in p){if(SKIP[k])continue;var v=p[k];if(!v||Object.prototype.toString.call(v)!==\"[object Array]\")continue;for(var j=0;j<v.length;j++)add(v[j],k);}var f=p.field||[];for(var q=0;q<f.length;q++){var u2=f[q];if(!u2)continue;var us=u2.soul;if(us&&us.length)for(var w=0;w<us.length;w++)add(us[w],\"soul\");}return{m:m,tot:tot,trg:trg,zn:zn};}/* 开关读的是设置里「实验功能 → 已知触发计数器」，两个钩都要打开才显示面板 */function on(){try{var s=JSON.parse(localStorage.getItem(\"fanguard-net-v1\")||\"{}\");return !!(s&&s.exp&&s.trig)}catch(e){return false}}function paint(){var s=live();var page=(document.body&&document.body.dataset)?document.body.dataset.page:\"\";if(!s||!s.players||page!==\"battle\"||!on()){root.style.display=\"none\";return;}root.style.display=\"\";who.textContent=(me===0?\"我=P1\":\"我=P2\");for(var pi=0;pi<2;pi++){var c=counts(s.players[pi]);for(var ci=0;ci<COLS.length;ci++){var t=COLS[ci],v=c.m[t];if(base){var b=(base[pi]&&base[pi][t])||0;v=Math.max(0,v-b);}var els=root.querySelectorAll(\"[data-p=\\'\"+pi+\"\\'][data-t=\\'\"+t+\"\\']\");for(var k=0;k<els.length;k++){var el=els[k];el.textContent=v;el.className=\"v\"+(v===0?\" zero\":(base?\" up\":\"\"));}}var td=document.getElementById(\"fgct-t\"+pi),sd=document.getElementById(\"fgct-s\"+pi);if(td){td.textContent=c.tot;td.title=zoneText(c.zn);}if(sd)sd.textContent=c.trg;}}bar.addEventListener(\"click\",function(e){var b=e.target.closest?e.target.closest(\"button\"):null;if(!b)return;var act=b.getAttribute(\"data-act\");if(act===\"swap\"){me=1-me;localStorage.setItem(\"fgct.me\",String(me));base=null;paint();}else if(act===\"reset\"){if(base){base=null;}else{var s=window.__FGC_S;base={0:{},1:{}};if(s&&s.players){for(var pi=0;pi<2;pi++){base[pi]=counts(s.players[pi]).m;}}}paint();}else if(act===\"rebind\"){base=null;lastDrops=[0,0];lastLog=-1;lastPhase=null;var s2=live();if(s2&&s2.players){who.textContent=\"已重取\";setTimeout(paint,1200);}paint();}else if(act===\"min\"){root.classList.toggle(\"min\");}});var drag=null;bar.addEventListener(\"pointerdown\",function(e){if(e.target.closest&&e.target.closest(\"button\"))return;var r=root.getBoundingClientRect();drag={dx:e.clientX-r.left,dy:e.clientY-r.top,w:r.width};root.style.right=\"auto\";root.style.bottom=\"auto\";root.style.left=r.left+\"px\";root.style.top=r.top+\"px\";try{bar.setPointerCapture(e.pointerId);}catch(_){}});bar.addEventListener(\"pointermove\",function(e){if(!drag)return;var x=Math.max(0,Math.min(window.innerWidth-drag.w,e.clientX-drag.dx));var y=Math.max(0,Math.min(window.innerHeight-30,e.clientY-drag.dy));root.style.left=x+\"px\";root.style.top=y+\"px\";localStorage.setItem(\"fgct.pos\",Math.round(x)+\",\"+Math.round(y));});bar.addEventListener(\"pointerup\",function(e){drag=null;try{bar.releasePointerCapture(e.pointerId);}catch(_){}});try{var p=(localStorage.getItem(\"fgct.pos\")||\"\").split(\",\");if(p.length===2&&p[0]!==\"\"&&!isNaN(+p[0])){root.style.right=\"auto\";root.style.bottom=\"auto\";root.style.left=(+p[0])+\"px\";root.style.top=(+p[1])+\"px\";}}catch(_){}window.__FGCT={v:2,rebind:function(){base=null;lastDrops=[0,0];lastLog=-1;lastPhase=null;live();paint();},getBase:function(){return base},clearBase:function(){base=null;paint();},state:function(){return live();}};setInterval(paint,400);paint();})();</script>";

  /* 已知触发计数器：只统计双方弃牌区里公开的触发，默认隐藏，设置里开关打开才显示 */
  function patchTracker(s) {
    if (s.indexOf('FGC-TRACKER') >= 0) return s;
    var marker = 'const raw=[{"id":"';
    var i = s.indexOf(marker);
    if (i < 0) throw new Error('PATCH FAILED [tracker]: card db not found');
    var start = i + 'const raw='.length, end = jsonEnd(s, start);
    var cards = JSON.parse(s.slice(start, end));
    var trig = {}, n = 0;
    for (var k = 0; k < cards.length; k++) {
      var c = cards[k], t = c.trigger;
      if (c.id && (t === 1 || t === 2 || t === 4 || t === 5 || t === 6)) { trig[c.id] = t; n++; }
    }
    var js = TRIG_JS.replace('__TRIG__', JSON.stringify(trig));
    var block = '<!--FGC-TRACKER--><style id="fgct-style">' + TRIG_CSS + '</style>' + TRIG_HTML + js + '<!--/FGC-TRACKER-->';
    s = s.replace('function note(s,t){', 'function note(s,t){try{window.__FGC_S=s}catch(e){}');
    var j = s.lastIndexOf('</body>');
    if (j < 0) throw new Error('PATCH FAILED [tracker]: body end not found');
    return s.slice(0, j) + block + s.slice(j);
  }
var PORTRAIT_CENTER = "\n;(function(){\n  var ff=window.matchMedia?window.matchMedia('(orientation:portrait)'):null;\n  function center(){\n    var b=document.body,m=document.getElementById('battle');\n    if(!b||!m||!b.hasAttribute('data-mobile-fight')){if(b)b.style.paddingTop='';return;}\n    /* \u5408\u5e76\u5305\uff1a\u7ad6\u5c4f\u624d\u505a\u4e0a\u4e0b\u5c45\u4e2d\uff0c\u6a2a\u5c4f\u672c\u6765\u94fa\u6ee1\uff0c\u4e0d\u80fd\u52a0\u7559\u767d */\n    if(window.innerWidth>=window.innerHeight){b.style.paddingTop='';return;}\n    var z=parseFloat(document.documentElement.style.zoom||'1')||1;\n    if(z>1.01){b.style.paddingTop='';return;}\n    var h=m.getBoundingClientRect().height,vh=window.innerHeight||0;\n    var pad=Math.max(0,Math.round((vh-h)/2));\n    b.style.paddingTop=pad+'px';\n    b.style.boxSizing='border-box';\n  }\n  document.addEventListener('DOMContentLoaded',center,{once:true});\n  window.addEventListener('resize',center,{passive:true});\n  window.addEventListener('orientationchange',function(){setTimeout(center,120);});\n  try{new MutationObserver(center).observe(document.body,{attributes:true,attributeFilter:['data-mobile-fight','data-page','data-mobile-deck']});}catch(e){}\n  setTimeout(center,400);setTimeout(center,1500);\n})();\n";
var EXPORT_HOOK = "\n/* export-hook */\n;(function(){\n  try{\n    var saver = window.FanguardSaver;\n    if(!saver || !saver.saveFile) return;          /* \u7535\u8111\u6d4f\u89c8\u5668\u91cc\u6ca1\u6709\u8fd9\u4e2a\u6865\uff0c\u4fdd\u6301\u539f\u751f\u4e0b\u8f7d */\n    var map = new Map();\n    try{\n      var origCreate = URL.createObjectURL;\n      URL.createObjectURL = function(b){\n        var u = origCreate.call(URL, b);\n        try{ map.set(u, b); }catch(e){}\n        return u;\n      };\n    }catch(e){}\n    var orig = HTMLAnchorElement.prototype.click;\n    HTMLAnchorElement.prototype.click = function(){\n      try{\n        var dl = this.getAttribute && this.getAttribute('download');\n        var href = this.href || '';\n        if(dl && /^blob:/i.test(href)){\n          var blob = map.get(href);\n          if(blob){\n            var fr = new FileReader();\n            fr.onload = function(){ try{ saver.saveFile(dl, String(fr.result)); }catch(e){} };\n            fr.readAsDataURL(blob);\n            return;                                 /* WebView \u81ea\u5e26\u7684 blob \u4e0b\u8f7d\u65e0\u6548\uff0c\u4ea4\u7ed9\u539f\u751f\u4fdd\u5b58 */\n          }\n        }\n      }catch(e){}\n      return orig.apply(this, arguments);\n    };\n  }catch(e){}\n})();\n";
  function repOpt(s, old, nw, label) {
    if (s.indexOf(old) < 0) { try { console.warn('miss ' + label); } catch (e) {} return s; }
    return s.split(old).join(nw);
  }
  function injTop(s, code) {
    var marker = '<script type="module">';
    if (code.slice(0, 60) && s.indexOf(code.slice(0, 60)) >= 0) return s;
    if (countOf(s, marker) !== 1) return s;
    return s.replace(marker, marker + '\n' + code + '\n');
  }
  function objEnd(s, openIdx) {
    var depth = 0;
    for (var i = openIdx; i < s.length; i++) {
      var ch = s[i];
      if (ch === '"' || ch === "'" || ch === String.fromCharCode(96)) {
        var q = ch; i++;
        while (i < s.length) {
          if (s[i] === '\\') { i += 2; continue; }
          if (s[i] === q) break;
          i++;
        }
      } else if (ch === '{') depth++;
      else if (ch === '}') { depth--; if (depth === 0) return i; }
    }
    throw new Error('unbalanced object');
  }
  function jsonArrayEnd(s, start) {
    var depth = 0, i = start, BT = String.fromCharCode(96);
    while (i < s.length) {
      var ch = s[i];
      if (ch === '"' || ch === "'" || ch === BT) {
        var q = ch; i++;
        while (i < s.length) {
          if (s[i] === '\\') { i += 2; continue; }
          if (s[i] === q) break;
          i++;
        }
      } else if (ch === '[') depth++;
      else if (ch === ']') { depth--; if (depth === 0) return i + 1; }
      i++;
    }
    throw new Error('unterminated array');
  }

  function patchDeckLogUi(s) {
    var a = 'let service=await new BrowserService({cards:raw,version:__build.version,persistence,support}).load()';
    if (s.indexOf(a) >= 0) s = s.replace(a, '/* decklog */' + DECKLOG_UI + a);
    else s = repOpt(s, 'const service=await new BrowserService(', '/* decklog */' + DECKLOG_UI + 'const service=await new BrowserService(', 'decklog-insert');
    return repOpt(s, 'deckLogFetch=deckLogBrowserFetch()', 'deckLogFetch=(window.fgDeckFetch||deckLogBrowserFetch())', 'decklog-fetcher');
  }

  function patchI18n(s) {
    s = rep(s, 'LANGUAGES=["ko","en","ja"]', 'LANGUAGES=["ko","en","ja","zh"]', 'languages');
    s = rep(s, 'exact12={en:new Map,ja:new Map}', 'exact12={en:new Map,ja:new Map,zh:new Map}', 'exact');
    s = rep(s, 'for(let[ko,en,ja]of TEXT2){', 'for(let[ko,en,ja,zh]of TEXT2){', 'loop');
    s = rep(s, 'if(!/\\{n?\\}/.test(ko)){exact12.en.set(ko,en),exact12.ja.set(ko,ja);continue}',
      'if(!/\\{n?\\}/.test(ko)){exact12.en.set(ko,en),exact12.ja.set(ko,ja),exact12.zh.set(ko,zh??en);continue}', 'exact-fill');
    s = rep(s, 'patterns.push({re:new RegExp(source),en,ja,weight:ko.replace(/\\{n?\\}/g,"").length})',
      'patterns.push({re:new RegExp(source),en,ja,zh:zh??en,weight:ko.replace(/\\{n?\\}/g,"").length})', 'patterns');
    s = rep(s, 'cache={en:new Map,ja:new Map}', 'cache={en:new Map,ja:new Map,zh:new Map}', 'cache');
    s = rep(s, 'nameOf=fn,cache.en.clear(),cache.ja.clear()', 'nameOf=fn,cache.en.clear(),cache.ja.clear(),cache.zh.clear()', 'cache-clear');
    var i = s.indexOf('function initialLanguage(){');
    var j = s.indexOf('}function fill(', i);
    if (i < 0 || j < i) throw new Error('PATCH FAILED [initial]: initialLanguage not found');
    s = s.slice(0, i) + 'function initialLanguage(){return "zh"}' + s.slice(j + 1);
    s = rep(s, 'let hit=exact12[lang].get(text);if(hit!==void 0)return hit;',
      'let hit=exact12[lang].get(text);if(hit!==void 0)return hit;if(lang==="zh"){let en=exact12.en.get(text);if(en!==void 0)return en;}',
      'zh-en-fallback');
    s = rep(s, 'function translateText(text,depth=0){', KO_FALLBACK + TRANSLATE_MEMO + 'function translateText(text,depth=0){', 'ko-fallback-insert');
    var hook = '(function(){try{if(out&&HANGUL.test(out)){let kf=koFallback(out);if(kf!==null&&(kf.match(/[가-힣]/g)||[]).length<(out.match(/[가-힣]/g)||[]).length)out=kf;}}catch(e){}})(),';
    s = rep(s, 'memo.set(text,out),out}', hook + 'memo.set(text,out),out}', 'ko-fallback-hook');
    return s;
  }

  function patchAiHook(s) {
    var anchors = ['async function action(a,auto18=!1){', 'async function action(a,auto=false){', 'async function action(a){'];
    for (var i = 0; i < anchors.length; i++) {
      if (s.indexOf(anchors[i]) >= 0) return s.replace(anchors[i], AI_HOOK + anchors[i]);
    }
    try { console.warn('miss ai-hook'); } catch (e) {}
    return s;
  }

  function patchCardMetadata(s, labels) {
    var i = s.indexOf('nationLabels={');
    if (i < 0) throw new Error('PATCH FAILED [meta-nations]: nationLabels not found');
    var ob = i + 'nationLabels='.length;
    var oe = objEnd(s, ob);
    s = s.slice(0, oe) + ',' + ZH_NATIONS + s.slice(oe);
    i = s.indexOf('orderLabels={');
    if (i < 0) throw new Error('PATCH FAILED [meta-orders]: orderLabels not found');
    ob = i + 'orderLabels='.length;
    oe = objEnd(s, ob);
    s = s.slice(0, oe) + ',' + ZH_ORDERS + s.slice(oe);
    var start = s.indexOf('function cardMetadata2(');
    if (start < 0) throw new Error('PATCH FAILED [meta-fn]: cardMetadata2() not found');
    var ob2 = s.indexOf('{', start);
    var oe2 = objEnd(s, ob2);
    var body = 'function cardMetadata2(card2){let lang2=gameLanguage(),meta=card2?.cardMetadata,'
      + 'nation=(card2?.nations||[]).map(nationName).join("/"),'
      + 'race11=card2?.order?"":(lang2==="zh"?(split2(meta?.races?.zh).length?split2(meta?.races?.zh):split2(meta?.races?.en)):lang2==="ko"?card2?.racesKo||[]:split2(meta?.races?.[lang2])).join("/")||(card2?.racesKo||[]).join("/"),'
      + 'clan=lang2==="zh"?(meta?.clanNames?.zh||meta?.clanNames?.en||meta?.clan):lang2==="ja"?meta?.clan||card2?.group:meta?.clanNames?.[lang2]||meta?.clanNames?.ko||meta?.clan||card2?.group,'
      + 'kinds2=card2?.order?meta?.orderKinds||[]:[],'
      + 'kindNames2=lang2==="ja"?kinds2:lang2==="zh"?(meta?.orderKindNames?.zh||kinds2):meta?.orderKindNames?.[lang2]||meta?.orderKindNames?.ko||[],'
      + 'type=[meta?.cardType?.ja==="ノーマルユニット"?"":(lang2==="zh"?(meta?.cardType?.zh||""):meta?.cardType?.[lang2]||meta?.cardType?.ko)||(orderLabels[lang2]||orderLabels.en)[card2?.order],'
      + '...kinds2.map((kind,i)=>kindNames2[i]||kind)].filter(Boolean).join("/");'
      + 'return[...new Set([nation,clan,type,race11].filter(Boolean))].join(" ' + BS2 + ' ")}';
    return s.slice(0, start) + body + s.slice(oe2 + 1);
  }

  function patchActTag(s) {
    var a = 'ja:new RegExp("【起】"+HEADING)},actParagraphs=';
    if (s.indexOf(a) >= 0) return s.replace(a, 'ja:new RegExp("【起】"+HEADING),zh:new RegExp("【起】"+HEADING)},actParagraphs=');
    return s;
  }

  function patchMiscUi(s) {
    var pairs = [
      ['· KO / EN / JA ·', '· KO / EN / JA / ZH ·'],
      ['<small>GRADE</small>', '<small>等级</small>'],
      ['<small>POWER</small>', '<small>力量</small>'],
      ['<small>SHIELD</small>', '<small>护盾</small>'],
      ['<span>GRADE <b>', '<span>等级 <b>'],
      ['<span>POWER <b>', '<span>力量 <b>'],
      ['<span>SHIELD <b>', '<span>护盾 <b>'],
      ['"GRADE "+g', '"等级"+g'],
      ["'GRADE '+g", "'等级 '+g"],
      ['<span class="eyebrow">FIGHT LOG</span>', '<span class="eyebrow">对战记录</span>']
    ];
    for (var i = 0; i < pairs.length; i++) s = repOpt(s, pairs[i][0], pairs[i][1], pairs[i][0].slice(0, 16));
    return s;
  }

  function patchDeckLabels(s) {
    s = repOpt(s, "'크레스트 선택'", "'选择纹章'", 'deck-label-crest');
    s = repOpt(s, "'라이드 선택'", "'选择骑升'", 'deck-label-ride');
    return repOpt(s, "'선택'", "'选择'", 'deck-label-select');
  }

  function rewriteZoneObj(s, name, map) {
    var i = s.indexOf(name + '={');
    if (i < 0) return s;
    var ob = i + name.length + 1;
    var oe = objEnd(s, ob);
    var body = s.slice(ob + 1, oe);
    var out = [], re = /"([^"]+)"\s*:\s*"([^"]*)"/g, m;
    while ((m = re.exec(body))) {
      var v = Object.prototype.hasOwnProperty.call(map, m[1]) ? map[m[1]] : m[2];
      out.push(JSON.stringify(m[1]) + ':' + JSON.stringify(v));
    }
    if (!out.length) return s;
    return s.slice(0, ob) + '{' + out.join(',') + '}' + s.slice(oe + 1);
  }

  function patchBoard(s) {
    s = rewriteZoneObj(s, 'zoneJp', { crest: '纹章区', orderZone: '指令区', damage: '伤害区', checkZone: '触发区', deck: '卡组区', ride: '骑升卡组', drop: '弃卡区', removed: '封存区' });
    s = rewriteZoneObj(s, 'zoneEn', { crest: '纹章', orderZone: '指令', damage: '伤害', checkZone: '触发', deck: '卡组', ride: '骑升卡组', drop: '弃卡', removed: '封存' });
    var pairs = [
      ['>HAND <b>', '>手牌 <b>'],
      ['<span>SOUL</span>', '<span>灵魂</span>'],
      ['<span class="chip">ORDER</span>', '<span class="chip">指令</span>'],
      ['TURN ' + String.fromCharCode(36) + '{state.turn}', '回合 ' + String.fromCharCode(36) + '{state.turn}'],
      ['PLAYER ' + String.fromCharCode(36) + '{seat+1}', '玩家 ' + String.fromCharCode(36) + '{seat+1}'],
      ['PLAYER ' + String.fromCharCode(36) + '{state.winner+1} WIN', '玩家 ' + String.fromCharCode(36) + '{state.winner+1} 获胜'],
      ['>DECK BUILD<', '>卡组构筑<'],
      ['>DECK IMPORT<', '>导入卡组<'],
      ['>PARALYSIS</span>', '>麻痹</span>'],
      ['>REST</span>', '>横置</span>'],
      ['>COLLAB</span>', '>联动</span>'],
      ['<span>HEART</span>', '<span>魂</span>'],
      ['<em>ENERGY</em>', '<em>能量</em>'],
      ['>RIDE</button>', '>骑升</button>'],
      ['>GUARD OK</button>', '>确定防御</button>'],
      ['>REPLAY</b>', '>回放</b>'],
      ['>CLICK</span>', '>点击</span>'],
      ['>BROWSER FIGHT</span>', '>浏览器对战</span>'],
      ['♪ SFX ON', '♪ 音效 开'],
      ['♪ SFX OFF', '♪ 音效 关'],
      ['<span class="format-tag">STANDARD</span>', '<span class="format-tag">D 标准</span>'],
      ['<small>STANDARD</small>', '<small>D 标准</small>']
    ];
    for (var i = 0; i < pairs.length; i++) s = repOpt(s, pairs[i][0], pairs[i][1], pairs[i][0].slice(0, 16));
    if (s.split('D STANDARD').length - 1 === 2) s = s.replace(/D STANDARD/g, 'D 标准');
    return s;
  }

  function patchCardTextFallback(s) {
    s = repOpt(s,
      'cardName=c=>c?.name?.[language]||c?.name?.ko||c?.name?.en||c?.name?.ja||c?.id||"?"',
      'cardName=c=>c?.name?.[language]||(language==="zh"?(c?.name?.en||c?.name?.ja):c?.name?.ko)||c?.name?.en||c?.name?.ja||c?.id||"?"',
      'card-name-fallback');
    s = repOpt(s,
      'let lang2=c.text[language]?language:["ko","en","ja"].find(l=>c.text[l])',
      'let lang2=c.text[language]?language:(language==="zh"?["ja","en","ko"]:["ko","en","ja"]).find(l=>c.text[l])',
      'text-fallback-1');
    s = repOpt(s,
      'let lang2=c.text?.[language2()]?language2():["ko","en","ja"].find(l=>c.text?.[l])',
      'let lang2=c.text?.[language2()]?language2():(language2()==="zh"?["ja","en","ko"]:["ko","en","ja"]).find(l=>c.text?.[l])',
      'text-fallback-2');
    var old = '(c.text[language]||c.text.ko||c.text.en||c.text.ja||"")';
    if (s.indexOf(old) >= 0) s = s.split(old).join('(c.text[language]||(language==="zh"?c.text.ja:c.text.ko)||c.text.en||c.text.ja||"")');
    return s;
  }

  function patchCardDb(s, names, text, labels) {
    var marker = 'cards:[{"id":"';
    var i = s.indexOf(marker);
    if (i < 0) throw new Error('PATCH FAILED [card-db]: card db not found');
    var start = s.indexOf('[', i);
    var end = jsonEnd(s, start);
    var cards = JSON.parse(s.slice(start, end));
    var racesZh = (labels && labels.races) || {};
    var clansZh = (labels && labels.clans) || {};
    var kindsZh = (labels && labels.kinds) || {};
    var typesZh = (labels && labels.types) || {};
    var nNames = 0, nText = 0, nMeta = 0, unknown = {};
    for (var k = 0; k < cards.length; k++) {
      var c = cards[k], cid = c.id;
      if (names[cid]) { (c.name || (c.name = {})); c.name.zh = names[cid]; nNames++; }
      if (text[cid]) { (c.text || (c.text = {})); c.text.zh = text[cid]; nText++; }
      var dual = c.dualis;
      if (dual && typeof dual === 'object') {
        if (names[cid + '#order']) { (dual.name || (dual.name = {})); dual.name.zh = names[cid + '#order']; nNames++; }
        if (text[cid + '#order']) { (dual.text || (dual.text = {})); dual.text.zh = text[cid + '#order']; nText++; }
      }
      var meta = c.cardMetadata;
      if (!meta || typeof meta !== 'object') continue;
      var touched = false;
      var races = meta.races;
      if (races && typeof races === 'object' && races.ja) {
        var toks = String(races.ja).split('/'), parts = [], hit = false;
        for (var t = 0; t < toks.length; t++) {
          var tok = toks[t].trim(), zh = racesZh[tok];
          if (zh) hit = true; else if (tok && tok !== '-') unknown[tok] = 1;
          parts.push(zh || tok);
        }
        if (hit) { races.zh = parts.join('/'); touched = true; }
      }
      if (meta.clanNames && typeof meta.clanNames === 'object' && clansZh[meta.clan]) {
        meta.clanNames.zh = clansZh[meta.clan]; touched = true;
      }
      var kinds = meta.orderKinds;
      if (Array.isArray(kinds) && meta.orderKindNames && typeof meta.orderKindNames === 'object') {
        var list = [], all = kinds.length > 0;
        for (var q = 0; q < kinds.length; q++) {
          var z = kindsZh[kinds[q]];
          if (!z) { all = false; break; }
          list.push(z);
        }
        if (all) { meta.orderKindNames.zh = list; touched = true; }
      }
      var ctype = meta.cardType;
      if (ctype && typeof ctype === 'object' && typesZh[ctype.ja]) { ctype.zh = typesZh[ctype.ja]; touched = true; }
      if (touched) nMeta++;
    }
    var body = JSON.stringify(cards);
    var stat = { cards: cards.length, names: nNames, text: nText, meta: nMeta, unknown: Object.keys(unknown) };
    return { s: s.slice(0, start) + body + s.slice(end), stat: stat };
  }

  function tplToJson(content) {
    var out = '';
    for (var i = 0; i < content.length; i++) {
      var c = content[i];
      if (c === '\\') {
        var n = content[++i];
        if (n === 'n') out += '\n';
        else if (n === 't') out += '\t';
        else if (n === 'r') out += '\r';
        else if (n === 'u') { out += String.fromCharCode(parseInt(content.substr(i + 1, 4), 16)); i += 4; }
        else if (n === 'x') { out += String.fromCharCode(parseInt(content.substr(i + 1, 2), 16)); i += 2; }
        else if (n === '\n') { /* line continuation */ }
        else out += (n === undefined ? '' : n);
      } else out += c;
    }
    return JSON.stringify(out);
  }

  function jsArrayToJson(txt) {
    var out = '', i = 0, BT = String.fromCharCode(96);
    while (i < txt.length) {
      var c = txt[i];
      if (c === '"') {
        var j = i + 1;
        while (j < txt.length) { if (txt[j] === '\\') { j += 2; continue; } if (txt[j] === '"') break; j++; }
        out += txt.slice(i, j + 1); i = j + 1;
      } else if (c === "'" || c === BT) {
        var k = i + 1, buf = '';
        while (k < txt.length) { if (txt[k] === '\\') { buf += txt[k] + txt[k + 1]; k += 2; continue; } if (txt[k] === c) break; buf += txt[k]; k++; }
        out += tplToJson(buf); i = k + 1;
      } else { out += c; i++; }
    }
    return out;
  }

  function patchTextTable(s, ui, extra) {
    var i = s.indexOf('TEXT2=[');
    if (i < 0) throw new Error('PATCH FAILED [text-table]: not found');
    var start = i + 'TEXT2='.length;
    var end = jsonArrayEnd(s, start);
    var arr = JSON.parse(jsArrayToJson(s.slice(start, end)));
    var out = [], missing = 0;
    for (var k = 0; k < arr.length; k++) {
      var e = arr[k], zh = ui[e[0]];
      if (zh === undefined) { missing++; zh = e[1]; }
      out.push([e[0], e[1], e[2], zh]);
    }
    var seen = {};
    for (var j = 0; j < out.length; j++) seen[out[j][0]] = 1;
    var added = 0, keys = Object.keys(extra || {}).sort();
    for (var q = 0; q < keys.length; q++) {
      var ko = keys[q], z = extra[ko], cand = [ko, stripTags(ko)];
      for (var r = 0; r < cand.length; r++) {
        var key = cand[r];
        if (!key || seen[key]) continue;
        seen[key] = 1; out.push([key, key, key, z]); added++;
      }
    }
    var body = 'TEXT2=' + JSON.stringify(out);
    return { s: s.slice(0, start) + body + s.slice(end), stat: { entries: out.length, missing: missing, added: added } };
  }

  function patchTracker(s) {
    if (s.indexOf('FGC-TRACKER') >= 0) return s;
    var marker = 'cards:[{"id":"';
    var i = s.indexOf(marker);
    if (i < 0) throw new Error('PATCH FAILED [tracker]: card db not found');
    var start = s.indexOf('[', i), end = jsonEnd(s, start);
    var cards = JSON.parse(s.slice(start, end));
    var trig = {}, n = 0;
    for (var k = 0; k < cards.length; k++) {
      var c = cards[k], t = c.trigger;
      if (c.id && (t === 1 || t === 2 || t === 4 || t === 5 || t === 6)) { trig[c.id] = t; n++; }
    }
    var js = TRIG_JS.replace('__TRIG__', JSON.stringify(trig));
    var block = '<!--FGC-TRACKER--><style id="fgct-style">' + TRIG_CSS + '</style>' + TRIG_HTML + js + '<!--/FGC-TRACKER-->';
    var noteRe = /function note\((\w+),(\w+)\)\{/;
    var mm = noteRe.exec(s);
    if (mm) s = s.slice(0, mm.index + mm[0].length) + 'try{window.__FGC_S=' + mm[1] + '}catch(e){}' + s.slice(mm.index + mm[0].length);
    else try { console.warn('miss note-hook'); } catch (e) {}
    var j = s.lastIndexOf('</body>');
    if (j < 0) throw new Error('PATCH FAILED [tracker]: body end not found');
    return s.slice(0, j) + block + s.slice(j);
  }

  function patchKwLabels(s) {
    var pairs = [
      ["label:'\u30c8\u30ea\u30d7\u30eb\u30c9\u30e9\u30a4\u30d6'", "label:'\u4e09\u5224'"],
      ["label: '\u30d6\u30fc\u30b9\u30c8'", "label: '\u652f\u63f4'"],
      ["label: '\u30a4\u30f3\u30bf\u30fc\u30bb\u30d7\u30c8'", "label: '\u622a\u51fb'"],
      ["label:'\u5148\u653b\u3067\u3082\u30a2\u30bf\u30c3\u30af\u3067\u304d\u308b'", "label:'\u5148\u653b\u4e5f\u80fd\u653b\u51fb'"]
    ];
    for (var i = 0; i < pairs.length; i++) s = repOpt(s, pairs[i][0], pairs[i][1], 'kw-' + i);
    return s;
  }

  function patchZoneLabels(s) {
    var i = s.indexOf('zoneLabels={');
    if (i < 0) throw new Error('PATCH FAILED [zone-ko]: zoneLabels object not found');
    var ob = i + 'zoneLabels='.length;
    var oe = objEnd(s, ob);
    var body = s.slice(ob + 1, oe);
    var pr = /(?:"([^"]+)"|'([^']+)'|([A-Za-z_][\w$]*))\s*:\s*(?:"([^"]*)"|'([^']*)')/g, mm, out = [];
    while ((mm = pr.exec(body))) {
      var key = mm[1] || mm[2] || mm[3];
      var val = Object.prototype.hasOwnProperty.call(ZONE_KO_ZH, key) ? ZONE_KO_ZH[key] : (mm[4] !== undefined ? mm[4] : mm[5]);
      out.push(JSON.stringify(key) + ':' + JSON.stringify(val));
    }
    if (out.length < 20) throw new Error('PATCH FAILED [zone-ko]: parsed only ' + out.length + ' pairs');
    return s.slice(0, ob) + '{' + out.join(',') + '}' + s.slice(oe + 1);
  }

  function b64(bytes) {
    var bin = '';
    for (var i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
    return btoa(bin);
  }

  /* ---------- 云端扩展脚本（p37-remote）----------
     从本地服务 /patch-ext.js 读扩展脚本（MainActivity 启动时把云端版本同步到 files/ext），
     插成 <script id="fgext-js"> 再一起算 CSP hash；取不到就静默跳过，主流程不受影响。 */
  async function loadExt() {
    try {
      var r = await fetch('/patch-ext.js?t=' + Date.now(), { cache: 'no-store' });
      if (!r || !r.ok) return '';
      var t = await r.text();
      if (!t || t.length < 24) return '';
      return String(t).replace(/<\/(script)/gi, '<\\/$1');
    } catch (e) { return ''; }
  }

  function patchExt(s, src) {
    if (!src) return s;
    if (s.indexOf('id="fgext-js"') >= 0) return s;
    var i = s.lastIndexOf('</body>');
    if (i < 0) return s;
    return s.slice(0, i) + '<!--FG-EXT-->\n<script id="fgext-js">\n' + src + '\n</script>\n' + s.slice(i);
  }

  async function patchScriptHash(s) {
    var bodies = [], re = /<script\b([^>]*)>([\s\S]*?)<\/script>/g, m;
    while ((m = re.exec(s))) {
      if (!m[2].trim()) continue;
      if (m[1].indexOf('application/json') >= 0 || m[1].indexOf('application/ld+json') >= 0) continue;
      bodies.push(m[2]);
    }
    if (!bodies.length) throw new Error('PATCH FAILED [hash]: inline script not found');
    if (!(self.crypto && self.crypto.subtle)) throw new Error('PATCH FAILED [hash]: crypto.subtle unavailable');
    var hs = [];
    for (var i = 0; i < bodies.length; i++) {
      var dig = await self.crypto.subtle.digest('SHA-256', new TextEncoder().encode(bodies[i]));
      hs.push(b64(new Uint8Array(dig)));
    }
    var cur = /script-src([^;]*);/.exec(s);
    if (!cur) throw new Error('PATCH FAILED [hash]: script-src hash not found');
    var keep = cur[1].replace(/'sha256-[^']+'/g, '').replace(/\s+/g, ' ').trim();
    var src2 = 'script-src ' + hs.map(function(h) { return "'sha256-" + h + "'"; }).join(' ') + (keep ? ' ' + keep : '') + ';';
    return { s: s.replace(cur[0], src2), hash: hs[0] };
  }

  
function patchNameSources(s) {
    s = rep(s, 'let n=nz(d.name.ja),', 'let n=nz(d.name?.ja||d.name?.ko||d.name?.en),', 'names2-body', 'min1');
    s = rep(s, '[d.name.ja,...d.aliases||[]]', '[d.name?.ja||d.name?.ko||d.name?.en,...d.aliases||[]]', 'names6-arr', 'opt');
    s = rep(s, '[x.name.ja,...x.aliases||[]', '[x.name?.ja||x.name?.ko||x.name?.en,...x.aliases||[]', 'names6-x', 'opt');
    s = rep(s, 'var cardNames=(d,u)=>[d.name.ja,', 'var cardNames=(d,u)=>[d.name?.ja||d.name?.ko||d.name?.en,', 'cardNames', 'min1');
    s = rep(s, '(a?.nameIdentity||a?.name?.ja||a?.name?.en)', '(a?.nameIdentity||a?.name?.ja||a?.name?.ko||a?.name?.en)', 'same-name-a', 'min1');
    s = rep(s, '(b?.nameIdentity||b?.name?.ja||b?.name?.en)', '(b?.nameIdentity||b?.name?.ja||b?.name?.ko||b?.name?.en)', 'same-name-b', 'min1');
    s = rep(s, 'identity=c=>c?.nameIdentity||c?.name?.ja||c?.name?.en||c?.name?.ko||c?.id', 'identity=c=>c?.nameIdentity||c?.name?.ja||c?.name?.ko||c?.name?.en||c?.id', 'identity', 'min1');
    return s;
}

async function patchAll(raw, data) {
    await loadRules();
    var s = String(raw).replace(/\r\n/g, '\n').replace(/\r/g, '\n');
    var ui = data.ui || {}, extra = data.extra || {}, names = data.names || {}, text = data.text || {}, labels = data.labels || {};

    s = patchCsp(s);
    s = rep(s, '<meta name="viewport" content="width=device-width, initial-scale=1">',
      '<meta name="viewport" content="width=device-width, initial-scale=1"><base href="' + ORIGIN + '/">', 'base');
    s = repOpt(s, '<meta name="viewport" content="width=device-width, initial-scale=1">',
      '<meta name="viewport" content="width=device-width, initial-scale=1, user-scalable=no">', 'viewport-meta');
    s = repOpt(s, ':"width=device-width, initial-scale=1";viewport.content',
      ':"width=device-width, initial-scale=1, user-scalable=no";viewport.content', 'viewport-js');
    s = repOpt(s, 'async function deckRequest(path,data){let r=await fetch(path,',
      'async function deckRequest(path,data){let r=await fetch(location.origin+path,', 'deck-request-origin');
    s = repOpt(s, 'async function deckRequest(path,data){const r=await fetch(path,',
      'async function deckRequest(path,data){const r=await fetch(location.origin+path,', 'deck-request-origin-old');
    s = repOpt(s, 'new EventSource("/alive")', 'new EventSource(location.origin+"/alive")', 'alive-origin');
    s = repOpt(s, "new EventSource('/alive')", "new EventSource(location.origin+'/alive')", 'alive-origin-old');
    s = rep(s, '<option value="ja">日本語</option></select>',
      '<option value="ja">日本語</option><option value="zh">简体中文</option></select>', 'menu');
    s = patchI18n(s);
    s = patchAiHook(s);
    s = patchDeckLogUi(s);
    s = patchCardMetadata(s, labels);
    s = repOpt(s, 'return(local||page?location2.origin+"/lobby":PUBLIC_LOBBY).replace(/^http/,"ws")',
      'return PUBLIC_LOBBY.replace(/^http/,"ws")', 'lobby');
    s = repOpt(s, 'if(room)throw Error("현재 방에서 나간 뒤 새 방을 만드세요.");',
      'if(room){try{await leaveRoom();}catch{}}room=null;if(room)throw Error("현재 방에서 나간 뒤 새 방을 만드세요.");', 'room-guard-create');
    s = repOpt(s, 'if(room)throw Error("현재 방에서 나간 뒤 참가하세요.");',
      'if(room){try{await leaveRoom();}catch{}}room=null;if(room)throw Error("현재 방에서 나간 뒤 참가하세요.");', 'room-guard-join');
    s = patchActTag(s);
    s = patchKwLabels(s);
    s = patchDeckLabels(s);
    s = patchZoneLabels(s);
    s = patchBoard(s);
    s = patchCardTextFallback(s);
    s = patchMiscUi(s);
    var db = patchCardDb(s, names, text, labels);
    s = db.s;
    var tt = patchTextTable(s, ui, extra);
    s = tt.s;
    var top = '\n' + HEARTBEAT + '\n/* pinch-zoom */' + PINCH_ZOOM + '\n/* portrait-center */' + PORTRAIT_CENTER + EXPORT_HOOK
      + '\n/* orient-ui */' + ORIENT_UI + '\n/* net-ui */' + NET_UI + '\n/* popover */' + POPOVER_SHIM;
    s = injTop(s, top);
    s = patchTracker(s);
    s = patchNameSources(s);
    s = patchExt(s, await loadExt());
    var h = await patchScriptHash(s);
    s = h.s;
    return {
      html: s,
      stat: {
        length: s.length,
        cards: db.stat.cards, names: db.stat.names, text: db.stat.text, meta: db.stat.meta,
        unknownRaces: db.stat.unknown,
        ui: tt.stat.entries, uiMissing: tt.stat.missing, uiAdded: tt.stat.added,
        hash: h.hash
      }
    };
  }

  self.__VGPATCH = patchAll;
})();
