# -*- coding: utf-8 -*-
"""Build a Simplified-Chinese localised copy of the FANGUARD single-file page.

Inputs (all optional; missing ones fall back to English / original text):
  zh_ui.json     {"<Korean source>": "<Chinese>"}   UI / engine message dictionary
  zh_names.json  {"<card id>": "<Chinese name>"}    card names
  zh_text.json   {"<card id>": "<Chinese text>"}    card effect text

Output: dist/index.html (single file, upright language menu gains 简体中文)
"""
import base64, hashlib, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, 'index.html')
DIST = os.path.join(HERE, 'dist')
ORIGIN = 'https://fanguard-d.pages.dev'


def load(name):
    p = os.path.join(HERE, name)
    if os.path.exists(p):
        with open(p, encoding='utf-8') as f:
            return json.load(f)
    return {}


# ---- 锚点容忍规则（p64-anchors）----
# 官方改页面时最常见的三种漂移：同一句复制成多处、函数签名多一个默认参数、
# UI 文案换个写法。规则不再一律「必须恰好 N 处」：
#   exact（默认） 恰好 N 处
#   min1          ≥1 处，找到几处换几处（官方把一句复制成两处也能过）
#   any           0 或 1 处
#   opt           0 处以上，随便几处
# 另外 patch-rules.json（云端可下发）能覆盖这里的默认值，终端启动时读一份，
# 以后官方再漂移只更新那份 1 KB 的表，不用重打 APK / 重发整包。
MIN1_LABELS = [
    'text-fallback-1', 'text-fallback-2', 'card-name-fallback',
    'ai-hook', 'act-tag', 'act-tag-guard',
    'check-caption', 'format-tag',
    'tag-paralysis', 'tag-rest', 'tag-collab', 'tag-heart', 'tag-energy',
    'btn-ride', 'btn-guard', 'tag-replay', 'tag-click', 'tag-conn',
    'sfx-on', 'sfx-off',
    'deck-label-select', 'deck-label-crest', 'deck-label-ride',
    'i18n-trim',
]
MODE = {k: 'min1' for k in MIN1_LABELS}
RULES_SRC = None


def load_rules():
    """读 patch-rules.json（云端下发；没有就用内置默认）。"""
    global RULES_SRC
    cands = [os.path.join(HERE, 'patch-rules.json'),
             os.path.join(HERE, '..', '..', 'patch-rules.json')]
    p = next((c for c in cands if os.path.exists(c)), None)
    if not p:
        return
    try:
        with open(p, encoding='utf-8') as f:
            d = json.load(f)
    except Exception as exc:
        print('  rules: 读取失败（用内置默认）: %s' % exc)
        return
    for k, v in (d.get('modes') or {}).items():
        if v in ('min1', 'any', 'opt', 'exact'):
            MODE[k] = v
    for k in (d.get('optional') or []):
        MODE[k] = 'opt'
    RULES_SRC = d.get('ver')
    print('  rules: %s（%d 条覆盖）' % (RULES_SRC or p, len(d.get('modes') or {})))


def apply(s, old, new, label, count=1):
    mode = MODE.get(label)
    if isinstance(count, str):          # 调用处也可以直接写模式
        mode, count = count, 1
    n = s.count(old)
    if mode == 'opt':
        return s.replace(old, new)
    if mode == 'min1':
        if n < 1:
            raise SystemExit(f'PATCH FAILED [{label}]: anchor not found')
        return s.replace(old, new)
    if mode == 'any':
        if n > 1:
            raise SystemExit(f'PATCH FAILED [{label}]: expected at most 1 occurrence(s), found {n}')
        return s.replace(old, new)
    if n != count:
        raise SystemExit(f'PATCH FAILED [{label}]: expected {count} occurrence(s), found {n}')
    return s.replace(old, new)


load_rules()


def patch_csp(s):
    """Allow the card images / <base> to point at the original site."""
    s = apply(s, "img-src 'self' data: blob: file:;", f"img-src 'self' data: blob: file: {ORIGIN};", 'csp-img')
    return apply(s, "base-uri 'none'", f"base-uri 'self' {ORIGIN}", 'csp-base-uri')


EXT_JS = os.path.join('pack', '工具', 'ext', 'patch-ext.js')


def patch_ext(s):
    """云端扩展脚本（p37-remote）：电脑版直接读盘，手机版由 patch.js 从 /patch-ext.js 拉。
    两边注入的是同一份 pack/工具/ext/patch-ext.js，保证行为一致。文件不存在就跳过。"""
    cands = [
        os.path.join(HERE, EXT_JS),
        os.path.join(HERE, 'ext', 'patch-ext.js'),
        os.path.join(HERE, '..', '..', 'ext', 'patch-ext.js'),
    ]
    p = next((c for c in cands if os.path.exists(c)), None)
    if not p:
        print('  ext script: 无（跳过）')
        return s
    src = open(p, 'r', encoding='utf-8-sig', newline='').read().strip()
    if len(src) < 24:
        return s
    src = src.replace('</script', '<\\/script')
    if '<script id="fgext-js">' in s:
        return s
    i = s.rfind('</body>')
    if i < 0:
        return s
    print('  ext script: %d bytes' % len(src))
    return s[:i] + '<!--FG-EXT-->\n<script id="fgext-js">\n' + src + '\n</script>\n' + s[i:]


def patch_script_hash(s):
    """The page pins its inline script(s) with a CSP sha256: any edit to the
    script body (i18n, card db, ...) needs the hash recomputed, otherwise the
    browser silently refuses to run the whole app. 注入计数器后页面里有两段内联
    脚本，两个 sha256 都要写进 script-src。"""
    bodies = []
    main = re.search(r'<script>(.*?)</script>', s, re.S)
    if not main:
        raise SystemExit('inline script not found')
    bodies.append(main.group(1))
    extra = re.search(r'<script id="fgct-js">(.*?)</script>', s, re.S)
    if extra:
        bodies.append(extra.group(1))
    ext2 = re.search(r'<script id="fgext-js">(.*?)</script>', s, re.S)
    if ext2:
        bodies.append(ext2.group(1))
    hs = [base64.b64encode(hashlib.sha256(b.encode('utf-8')).digest()).decode() for b in bodies]
    src = "script-src " + " ".join(f"'sha256-{h}'" for h in hs) + ' https://static.cloudflareinsights.com;'
    old = re.search(r'script-src [^;]*;', s)
    if not old:
        raise SystemExit('script-src hash not found')
    print('  csp script hash: ' + ' '.join(hs))
    return s.replace(old.group(0), src, 1)
# ---- 已知触发计数器（设置里「实验功能」下，默认关闭）----
TRIG_CSS = "#fgct{position:fixed;right:14px;bottom:96px;z-index:2147483000;font:12px/1.35 'Segoe UI',system-ui,'Microsoft YaHei',sans-serif;color:#e8eef7;background:rgba(10,14,20,.94);border:1px solid #2c3849;border-radius:8px;box-shadow:0 10px 28px rgba(0,0,0,.55);user-select:none;-webkit-user-select:none;overflow:hidden}#fgct .bar{display:flex;align-items:center;gap:6px;padding:4px 6px;cursor:move;background:linear-gradient(#1b2433,#141b26);border-bottom:1px solid #2c3849;font-size:11px;color:#9aabc3}#fgct .bar .grip{color:#5f738f;letter-spacing:1px}#fgct .bar .t{color:#cfe3ff;font-weight:600}#fgct .bar .who{color:#7f93ad;font-size:10px}#fgct .bar button{margin-left:auto;appearance:none;border:1px solid #35455c;background:#1d2735;color:#b9cbe2;border-radius:4px;font:11px/16px inherit;padding:0 5px;cursor:pointer;height:18px}#fgct .bar button+button{margin-left:2px}#fgct .bar button:hover{background:#26364a;color:#e6f2ff}#fgct table{border-collapse:collapse;margin:0}#fgct td,#fgct th{border:1px solid #2c3849;padding:3px 9px;text-align:center;min-width:38px;font-weight:400;white-space:nowrap}#fgct th.rowh{text-align:right;color:#9aabc3;background:#151d28;padding-right:10px;min-width:96px;font-size:11px}#fgct tr.head th{background:#1a2431;color:#86c6ff;font-size:11px;font-weight:600}#fgct td.v{font-variant-numeric:tabular-nums;font-weight:700;color:#ffd479;font-size:13px}#fgct td.v.up{color:#7dffa8}#fgct td.v.zero{color:#5d6f86;font-weight:400}#fgct .foot{display:flex;flex-wrap:wrap;gap:4px 10px;padding:3px 8px;font-size:10px;color:#6b7f99;border-top:1px solid #232e3d;background:#0d131b}#fgct .foot b{color:#9fb6d1;font-weight:600}#fgct.min table,#fgct.min .foot{display:none}"
TRIG_HTML = '<div id="fgct"><div class="bar"><span class="grip">&#10303;&#10303;</span><span class="t">&#24050;&#30693;&#35302;&#21457;&#35745;&#25968;&#22120;</span><span class="who" id="fgct-who"></span><button data-act="swap" title="&#20132;&#25442;&#33258;&#24049;&#47;&#23545;&#25163;">&#8645;</button><button data-act="reset" title="&#35774;&#24403;&#21069;&#20026;&#36215;&#28857;&#65292;&#20877;&#28857;&#19968;&#27425;&#21462;&#28040;">&#8635;</button><button data-act="rebind" title="重新获取对局：清掉基线、重新绑定当前这一局">重取</button><button data-act="min" title="&#25910;&#36215;/&#23637;&#24320;">&#8211;</button></div><table><tr><th class="rowh">&#23545;&#25163;</th><td class="v zero" data-p="1" data-t="1">0</td><td class="v zero" data-p="1" data-t="4">0</td><td class="v zero" data-p="1" data-t="6">0</td><td class="v zero" data-p="1" data-t="2">0</td><td class="v zero" data-p="1" data-t="5">0</td></tr><tr class="head"><th class="rowh">&#24050;&#30693;&#35302;&#21457;&#35745;&#25968;&#22120;</th><th>&#36229;&#38480;&#35302;&#21457;</th><th>&#21069;</th><th>&#27835;</th><th>&#24341;</th><th>&#29190;</th></tr><tr><th class="rowh">&#33258;&#24049;</th><td class="v zero" data-p="0" data-t="1">0</td><td class="v zero" data-p="0" data-t="4">0</td><td class="v zero" data-p="0" data-t="6">0</td><td class="v zero" data-p="0" data-t="2">0</td><td class="v zero" data-p="0" data-t="5">0</td></tr></table><div class="foot"><span>对手明面<b id="fgct-t1">0</b>触发<b id="fgct-s1">0</b></span><span>自己明面<b id="fgct-t0">0</b>触发<b id="fgct-s0">0</b></span></div></div>'
TRIG_JS = '<script id="fgct-js">(function(){if(window.__FGCT_READY)return;window.__FGCT_READY=true;var TRIG=__TRIG__;var COLS=[1,4,6,2,5];window.__FGCT_TRIG=TRIG;/* 列语义取自 cardMetadata.trigger 文本: 1=over 超限 4=front 前 6=heal 治 2=draw 引 5=critical 爆 */var root=document.getElementById("fgct");if(!root)return;var bar=root.querySelector(".bar"),who=document.getElementById("fgct-who");var me=parseInt(localStorage.getItem("fgct.me")||"0",10);if(me!==0&&me!==1)me=0;var base=null,lastDrops=[0,0],lastLog=-1,lastPhase=null;function live(){var s=window.__FGC_S;try{var sv=window.__vgBrowser&&window.__vgBrowser.service;if(sv&&sv.rooms&&sv.rooms.forEach){var best=null,bt=-1;sv.rooms.forEach(function(r){var st=r&&(r.state||r.initial);if(!st||!st.players||st.players.length!==2)return;var t=(r.updated||0)*1000+(st.logTotal||0);if(t>bt){bt=t;best=st;}});if(best){window.__FGC_S=best;s=best;}}}catch(e){}if(s&&s.players&&s.players.length===2)checkRound(s);return s}function checkRound(s){var d=[0,0];for(var i=0;i<2;i++)d[i]=((s.players[i]||{}).drop||[]).length;var nr=false;if(base){if(d[0]<lastDrops[0]||d[1]<lastDrops[1])nr=true;if((s.logTotal||0)<lastLog)nr=true;if(s.phase==="mulligan"&&lastPhase&&lastPhase!=="mulligan")nr=true;}lastDrops=d;lastLog=s.logTotal||0;lastPhase=s.phase;if(nr)base=null;return nr}var ZN={soul:"\\u9b42",drop:"\\u5f03\\u724c",damage:"\\u4f24\\u5bb3",guardian:"\\u5b88\\u62a4",checkZone:"\\u5224\\u5b9a",orderZone:"\\u6307\\u4ee4",arms:"\\u88c5\\u5907",attached:"\\u7740\\u88c5",effectZone:"\\u516c\\u5f00",removed:"\\u5c01\\u5b58",exiled:"\\u9664\\u5916",prison:"\\u5c01\\u9501",gZone:"G\\u533a",monsterBox:"\\u602a\\u517d",gauge:"\\u8ba1\\u91cf",buddySoul:"\\u4f19\\u4f34\\u9b42",callCostZone:"\\u652f\\u4ed8",field:"\\u5355\\u4f4d",weaponDeck:"\\u6b66\\u5668",specialMoveZone:"\\u7279\\u6b8a"};function zoneText(zn){var a=[];for(var k in zn){if(!zn[k])continue;a.push((ZN[k]||k)+zn[k]);}return a.join("  ");}function counts(p){var m={};for(var i=0;i<COLS.length;i++)m[COLS[i]]=0;var tot=0,trg=0,zn={},seen={};if(!p)return{m:m,tot:tot,trg:trg,zn:zn};/* 除卡组与手牌之外的明面区域全部计入（魂、伤害、弃牌、指令、装备、除外、封锁、G区、计量…） */var SKIP={deck:1,hand:1,ride:1,rideDeck:1,deckContents:1,weaponDeck:1,specialMoveZone:1,hearts:1,crests:1};function add(c,z){if(!c||c.hidden||!c.id)return;if(z==="removed"&&c.down===true)return;var u=String(c.uid||c.id+"#"+z);if(seen[u])return;seen[u]=1;tot++;zn[z]=(zn[z]||0)+1;var t=TRIG[c.id];if(t&&m[t]!==undefined){m[t]++;trg++;}}for(var k in p){if(SKIP[k])continue;var v=p[k];if(!v||Object.prototype.toString.call(v)!=="[object Array]")continue;for(var j=0;j<v.length;j++)add(v[j],k);}var f=p.field||[];for(var q=0;q<f.length;q++){var u2=f[q];if(!u2)continue;var us=u2.soul;if(us&&us.length)for(var w=0;w<us.length;w++)add(us[w],"soul");}return{m:m,tot:tot,trg:trg,zn:zn};}/* 开关读的是设置里「实验功能 → 已知触发计数器」，两个钩都要打开才显示面板 */function on(){try{var s=JSON.parse(localStorage.getItem("fanguard-net-v1")||"{}");return !!(s&&s.exp&&s.trig)}catch(e){return false}}function paint(){var s=live();var page=(document.body&&document.body.dataset)?document.body.dataset.page:"";if(!s||!s.players||page!=="battle"||!on()){root.style.display="none";return;}root.style.display="";who.textContent=(me===0?"我=P1":"我=P2");for(var pi=0;pi<2;pi++){var c=counts(s.players[pi]);for(var ci=0;ci<COLS.length;ci++){var t=COLS[ci],v=c.m[t];if(base){var b=(base[pi]&&base[pi][t])||0;v=Math.max(0,v-b);}var els=root.querySelectorAll("[data-p=\\\'"+pi+"\\\'][data-t=\\\'"+t+"\\\']");for(var k=0;k<els.length;k++){var el=els[k];el.textContent=v;el.className="v"+(v===0?" zero":(base?" up":""));}}var td=document.getElementById("fgct-t"+pi),sd=document.getElementById("fgct-s"+pi);if(td){td.textContent=c.tot;td.title=zoneText(c.zn);}if(sd)sd.textContent=c.trg;}}bar.addEventListener("click",function(e){var b=e.target.closest?e.target.closest("button"):null;if(!b)return;var act=b.getAttribute("data-act");if(act==="swap"){me=1-me;localStorage.setItem("fgct.me",String(me));base=null;paint();}else if(act==="reset"){if(base){base=null;}else{var s=window.__FGC_S;base={0:{},1:{}};if(s&&s.players){for(var pi=0;pi<2;pi++){base[pi]=counts(s.players[pi]).m;}}}paint();}else if(act==="rebind"){base=null;lastDrops=[0,0];lastLog=-1;lastPhase=null;var s2=live();if(s2&&s2.players){who.textContent="已重取";setTimeout(paint,1200);}paint();}else if(act==="min"){root.classList.toggle("min");}});var drag=null;bar.addEventListener("pointerdown",function(e){if(e.target.closest&&e.target.closest("button"))return;var r=root.getBoundingClientRect();drag={dx:e.clientX-r.left,dy:e.clientY-r.top,w:r.width};root.style.right="auto";root.style.bottom="auto";root.style.left=r.left+"px";root.style.top=r.top+"px";try{bar.setPointerCapture(e.pointerId);}catch(_){}});bar.addEventListener("pointermove",function(e){if(!drag)return;var x=Math.max(0,Math.min(window.innerWidth-drag.w,e.clientX-drag.dx));var y=Math.max(0,Math.min(window.innerHeight-30,e.clientY-drag.dy));root.style.left=x+"px";root.style.top=y+"px";localStorage.setItem("fgct.pos",Math.round(x)+","+Math.round(y));});bar.addEventListener("pointerup",function(e){drag=null;try{bar.releasePointerCapture(e.pointerId);}catch(_){}});try{var p=(localStorage.getItem("fgct.pos")||"").split(",");if(p.length===2&&p[0]!==""&&!isNaN(+p[0])){root.style.right="auto";root.style.bottom="auto";root.style.left=(+p[0])+"px";root.style.top=(+p[1])+"px";}}catch(_){}window.__FGCT={v:2,rebind:function(){base=null;lastDrops=[0,0];lastLog=-1;lastPhase=null;live();paint();},getBase:function(){return base},clearBase:function(){base=null;paint();},state:function(){return live();}};setInterval(paint,400);paint();})();</script>'


def patch_tracker(s):
    """注入「已知触发计数器」浮层：hook note() 留住 state，再挂一段内联脚本。
    只按弃牌区的 trigger 分桶统计（公开信息），默认隐藏，由设置里的开关控制显示。"""
    if 'FGC-TRACKER' in s:
        return s
    trig = {}
    for c in _cards_in(s):
        cid, t = c.get('id'), c.get('trigger')
        if cid and t in (1, 2, 4, 5, 6):
            trig[cid] = t
    jscode = TRIG_JS.replace('__TRIG__', json.dumps(trig, separators=(',', ':')))
    block = ('<!--FGC-TRACKER--><style id="fgct-style">' + TRIG_CSS + '</style>'
             + TRIG_HTML + jscode + '<!--/FGC-TRACKER-->')
    s = s.replace('function note(s,t){', 'function note(s,t){try{window.__FGC_S=s}catch(e){}', 1)
    i = s.rfind('</body>')
    if i < 0:
        raise SystemExit('body end not found')
    print(f'  trig cards {len(trig)}')
    return s[:i] + block + s[i:]

def patch_i18n_js(s):
    """Teach public/i18n.js about a fourth language, 'zh'."""
    s = apply(s, "const LANGUAGES=['ko','en','ja'];", "const LANGUAGES=['ko','en','ja','zh'];", 'languages')
    s = apply(s, "const exact={en:new Map(),ja:new Map()},patterns=[];",
              "const exact={en:new Map(),ja:new Map(),zh:new Map()},patterns=[];", 'exact')
    s = apply(s, "for(const [ko,en,ja] of TEXT){", "for(const [ko,en,ja,zh] of TEXT){", 'loop')
    s = apply(s, "if(!/\\{n?\\}/.test(ko)){exact.en.set(ko,en);exact.ja.set(ko,ja);continue;}",
              "if(!/\\{n?\\}/.test(ko)){exact.en.set(ko,en);exact.ja.set(ko,ja);exact.zh.set(ko,zh??en);continue;}",
              'exact-fill')
    s = apply(s, "patterns.push({re:new RegExp(source),en,ja,weight:ko.replace(/\\{n?\\}/g,'').length});",
              "patterns.push({re:new RegExp(source),en,ja,zh:zh??en,weight:ko.replace(/\\{n?\\}/g,'').length});",
              'patterns')
    s = apply(s, "const cache={en:new Map(),ja:new Map()};",
              "const cache={en:new Map(),ja:new Map(),zh:new Map()};", 'cache')
    s = apply(s, "cache.en.clear();cache.ja.clear();", "cache.en.clear();cache.ja.clear();cache.zh.clear();", 'cache-clear')
    s = apply(s, "return browser==='ko'||browser==='ja'?browser:'en';",
              "return 'zh';", 'initial')
    # A missing Chinese entry falls back to the English one instead of leaving Korean on screen.
    s = apply(s, "const hit=exact[lang].get(text);if(hit!==undefined)return hit;",
              "const hit=exact[lang].get(text);if(hit!==undefined)return hit;"
              "if(lang==='zh'){const en=exact.en.get(text);if(en!==undefined)return en;}", 'zh-en-fallback')
    return s


def patch_lobby(s):
    """Multiplayer: always use the public lobby, never ws://127.0.0.1/lobby."""
    return apply(s, "return (local||page?location.origin+'/lobby':PUBLIC_LOBBY).replace(/^http/,'ws');",
                "return PUBLIC_LOBBY.replace(/^http/,'ws');", 'lobby')


ZH_NATIONS = ("zh:{DragonEmpire:'龙族帝国',DarkStates:'暗邦',BrandtGate:'布兰特之门',"
              "KeterSanctuary:'王冠圣域',Stoicheia:'基元',LyricalMonasterio:'圣律诗院',"
              "CrayElemental:'无国家',PersonaSeries:'女神异闻录系列',"
              "BangDream:'BanG Dream！',BuddyFight:'伙伴对决',CoroCoro:'科罗科罗',"
              "InazumaEleven:'闪电十一人',Kabutack:'铁甲小宝',KingOfFighters:'拳皇',"
              "MonsterStrike:'怪物弹珠',Ragnarok:'仙境传说',ShamanKing:'通灵王',"
              "ToukenRanbu:'刀剑乱舞',Vspo:'VSPO！',WhenTheyCry:'鸣泣之时',DuetNightAbyss:'二重螺旋'}")
ZH_ORDERS = "zh:{1:'普通指令',2:'设置指令',3:'闪电指令',4:'触发指令'}"



# >>> AI_HOOK
AI_HOOK_JS = r"""try{if(localStorage.getItem('fanguard-dev')==='1'){window.__FG={get state(){return state},get actor(){return actor},act:function(a){return action(a)},choose:function(id,ids){return action({type:'choose',decisionId:id,choices:ids||[]})},card:function(id){var c=cache[id];return c?{id:c.id,grade:c.grade,cardType:c.cardType,name:c.name,power:c.power,shield:c.shield,clan:c.clan,races:c.races}:null},dbSize:function(){return Object.keys(cache||{}).length}};}}catch(e){}
"""
# <<< AI_HOOK

def patch_ai_hook(s):
    """暴露 window.__FG（state/actor/act/choose），仅 localStorage['fanguard-dev']==='1' 时生效。
    1.0.84 起官方把签名改成 async function action(a,auto=false){，两版锚点都认。"""
    for anchor in ('async function action(a,auto=false){', 'async function action(a){'):
        if anchor in s:
            return apply(s, anchor, AI_HOOK_JS + anchor, 'ai-hook')
    return apply(s, 'async function action(a){', AI_HOOK_JS + 'async function action(a){', 'ai-hook')

# >>> DECKLOG_UI
# 注意：页面有 <base href="https://fanguard-d.pages.dev/">，相对地址会被解析到线上站，必须用 location.origin 拼绝对地址
DECKLOG_JS = r"""function fgDeckFetch(url, init) {
  var u = String(url), o = init || {};
  /* 老 WebView（Chrome < 124）的 ReadableStream 不能 for await，页面却是这么读的，
     所以这里自己拼一个「像 Response」的对象，body 用 Symbol.asyncIterator 交一整块。 */
  function fgResponse(st, tx) {
    var code = st || 200;
    var text = tx == null ? '' : String(tx);
    var bytes = new TextEncoder().encode(text);
    var body = {};
    body[Symbol.asyncIterator] = function () {
      var done = false;
      return {
        next: function () {
          if (done) return Promise.resolve({ done: true, value: undefined });
          done = true;
          return Promise.resolve({ done: false, value: bytes });
        }
      };
    };
    return {
      status: code,
      ok: code >= 200 && code < 300,
      body: body,
      headers: { get: function () { return 'application/json'; } },
      text: function () { return Promise.resolve(text); },
      json: function () { return Promise.resolve(JSON.parse(text)); }
    };
  }
  try {
    if (window.FanguardNet && typeof window.FanguardNet.post === 'function') {
      var raw = window.FanguardNet.post(u);
      var r = JSON.parse(raw);
      if (r && r.status) return Promise.resolve(fgResponse(r.status, r.body));
      return Promise.reject(new Error((r && r.error) || 'decklog bridge failed'));
    }
  } catch (e) { }
  if (/^(127\.0\.0\.1|localhost)$/.test(location.hostname)) {
    return fetch(location.origin + '/__decklog?u=' + encodeURIComponent(u), {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: typeof o.body === 'string' ? o.body : '{}'
    }).then(function (res) {
      return res.text().then(function (t) { return fgResponse(res.status, t); });
    });
  }
  return fetch(u, o);
}
try { window.fgDeckFetch = fgDeckFetch; } catch (e) { }
"""
# <<< DECKLOG_UI

def patch_decklog_ui(s):
    """Deck Log 抓取改走本机代理：APK 走 FanguardNet 桥，电脑版走 serve.ps1 的 /__decklog。

    锚点用 `const service=await new BrowserService(`（全页唯一）：decklog 模块是懒加载的，
    服务对象在它之前就构造好了，所以必须在这行之前把 fgDeckFetch 定义好并挂到 window 上，
    构造函数里才能取到 `window.fgDeckFetch`。
    """
    anchor = 'const service=await new BrowserService('
    if s.count(anchor) != 1:
        raise SystemExit('PATCH FAILED [decklog-insert]: browser service anchor not unique')
    s = s.replace(anchor, '/* decklog */' + DECKLOG_JS + anchor, 1)
    return apply(s, 'deckLogFetch=deckLogBrowserFetch()',
                 'deckLogFetch=(window.fgDeckFetch||deckLogBrowserFetch())', 'decklog-fetcher')

def patch_i18n_trim(s):
    """A text node often carries the label's leading space (" 인터넷 직접 연결 (추천)"). Look the
    trimmed text up first, otherwise the edge-trim below would cut the value into halves."""
    old = " const rough=[];let out=lookup(text,depth,rough);"
    new = (" const rough=[];let out=lookup(text,depth,rough);\n"
           " const trimmed=text.trim();\n"
           " if(out===null&&trimmed!==text&&trimmed){const hit=lookup(trimmed,depth,rough);"
           "if(hit!==null)out=text.replace(trimmed,hit);}")
    return apply(s, old, new, 'i18n-trim')


def insert_lang_block(s, decl, block, label):
    """在 <decl> ... }; 结束前插入一段 zh:{...}（block 自带 zh: 前缀）。"""
    i = s.find(decl)
    if i < 0:
        raise SystemExit('PATCH FAILED [%s]: %s not found' % (label, decl))
    j = s.find('\n};', i)
    if j < 0:
        raise SystemExit('PATCH FAILED [%s]: block end not found' % label)
    return s[:j] + ',\n ' + block + s[j:]


def patch_card_metadata(s, labels):
    """card-metadata.js keeps nation / order / clan / race / type labels per language: give it
    zh tables and rewrite cardMetadata() so every zh lookup has a fallback instead of throwing."""
    # 官方会往 nationLabels / orderLabels 里继续加新国家（联动企划），锚点写死某个结尾会失效。
    # 改成「找到声明，再在它的结束 }; 之前插入 zh 段」，官方加多少国家都不受影响。
    s = insert_lang_block(s, 'const nationLabels={', ZH_NATIONS, 'meta-nations')
    s = insert_lang_block(s, 'const orderLabels={', ZH_ORDERS, 'meta-orders')
    table = {k: labels.get(k) or {} for k in ('races', 'clans', 'kinds', 'types')}
    js = ('const LABEL=' + json.dumps(table, ensure_ascii=False, separators=(',', ':')) + ';\n')
    start = s.find('function cardMetadata(card){')
    if start < 0:
        raise SystemExit('PATCH FAILED [meta-fn]: cardMetadata() not found')
    tail = "return [...new Set([nation,clan,type,race].filter(Boolean))].join(' \\\\ ');\n}"
    end = s.find(tail, start)
    if end < 0:
        raise SystemExit('PATCH FAILED [meta-fn]: cardMetadata() tail not found')
    end += len(tail)
    body = """function cardMetadata(card){
 const lang=gameLanguage(),meta=card?.cardMetadata;
 const nation=(card?.nations||[]).map(nationName).join('/');
 const jaRace=split(meta?.races?.ja);
 const race=card?.order?'':(lang==='zh'?jaRace.map(r=>LABEL.races[r]||r):lang==='ko'?(card?.racesKo||[]):split(meta?.races?.[lang])).join('/')||(card?.racesKo||[]).join('/');
 const clan=(lang==='zh'?(LABEL.clans[meta?.clan]||meta?.clanNames?.en||meta?.clan):(meta?.clanNames?.[lang]||meta?.clanNames?.ko||meta?.clan))||card?.group;
 const kinds=card?.order?(meta?.orderKinds||[]):[];
 const kindNames=lang==='ja'?kinds:lang==='zh'?kinds.map(k=>LABEL.kinds[k]||k):(meta?.orderKindNames?.[lang]||meta?.orderKindNames?.en||meta?.orderKindNames?.ko||[]);
 const hideNormalType=meta?.cardType?.ja==='ノーマルユニット';
 const zhType=lang==='zh'?(LABEL.types[meta?.cardType?.ja]||meta?.cardType?.en):null;
 const type=[hideNormalType?'':(lang==='zh'?zhType:meta?.cardType?.[lang]||meta?.cardType?.ko||(orderLabels[lang]||orderLabels.en)[card?.order]),...kinds.map((kind,i)=>kindNames[i]||kind)].filter(Boolean).join('/');
 return [...new Set([nation,clan,type,race].filter(Boolean))].join(' \\\\ ');
}"""
    print(f'  labels: races {len(table["races"])}, clans {len(table["clans"])}, '
          f'kinds {len(table["kinds"])}, types {len(table["types"])}')
    return s[:start] + js + body + s[end:]


def patch_act_tag(s):
    if 'ACT_TAG=' not in s:
        return s
    zhpat = "zh:new RegExp('\u3010\u8d77\u3011'+HEADING)}"
    zhpat2 = 'zh:new RegExp("\u3010\u8d77\u3011"+HEADING)}'
    if zhpat in s or zhpat2 in s:
        return s
    olds = [
        ("ja:new RegExp('\u3010\u8d77\u3011'+HEADING)};", "ja:new RegExp('\u3010\u8d77\u3011'+HEADING),zh:new RegExp('\u3010\u8d77\u3011'+HEADING)};"),
        ('ja:new RegExp("\u3010\u8d77\u3011"+HEADING)},actParagraphs=', 'ja:new RegExp("\u3010\u8d77\u3011"+HEADING),zh:new RegExp("\u3010\u8d77\u3011"+HEADING)},actParagraphs='),
    ]
    done = False
    for old, new in olds:
        if old in s:
            s = s.replace(old, new)
            done = True
            break
    if not done:
        print('  miss act-tag')
    old2 = 'ACT_TAG[lang].test('
    if old2 in s:
        s = s.replace(old2, '(ACT_TAG[lang]||ACT_TAG.ja).test(')
    return s


def patch_deck_labels(s):
    s = _rep_opt(s, "'\ud06c\ub808\uc2a4\ud2b8 \uc120\ud0dd'", "'\u9009\u62e9\u7eb9\u7ae0'", 'deck-label-crest')
    s = _rep_opt(s, "'\ub77c\uc774\ub4dc \uc120\ud0dd'", "'\u9009\u62e9\u9a91\u5347'", 'deck-label-ride')
    s = _rep_opt(s, "'\uc120\ud0dd'", "'\u9009\u62e9'", 'deck-label-select')
    return s


def patch_misc_ui(s):
    """A few labels the game spells in English in its own markup."""
    if '· KO / EN / JA ·' not in s:
        raise SystemExit('PATCH FAILED [lang-badges]')
    s = s.replace('· KO / EN / JA ·', '· KO / EN / JA / ZH ·')
    for old, new, label in (
        ('<small>GRADE</small>', '<small>等级</small>', 'grade-1'),
        ('<small>POWER</small>', '<small>力量</small>', 'power-1'),
        ('<small>SHIELD</small>', '<small>护盾</small>', 'shield-1'),
        ('<span>GRADE <b>', '<span>等级 <b>', 'grade-2'),
        ('<span>POWER <b>', '<span>力量 <b>', 'power-2'),
        ('<span>SHIELD <b>', '<span>护盾 <b>', 'shield-2'),
        ("'GRADE '+g", "'等级 '+g", 'grade-3'),
        ('"GRADE "+g', '"等级"+g', 'grade-4'),
        ('<span class="eyebrow">FIGHT LOG</span>', '<span class="eyebrow">对战记录</span>', 'fight-log'),
        # My Page 存储用量：页面直接写在模板字符串里，不走 TEXT2
        ('<span>사용량: <strong', '<span>使用量：<strong', 'storage-usage'),
        # 〔スキル〕 names: with Chinese card text there is no Japanese pattern left; never matchAll(undefined)
        ('matchAll(SKILL[lang])', 'matchAll(SKILL[lang]||SKILL.en)', 'skill-lang'),
    ):
        s = _rep_opt(s, old, new, label)
    return s


KW_LABELS = (
    ("label:'トリプルドライブ'", "label:'三判'"),
    ("label: 'ブースト'", "label: '支援'"),
    ("label: 'インターセプト'", "label: '截击'"),
    ("label:'先攻でもアタックできる'", "label:'先攻也能攻击'"),
)

def patch_kw_labels(s):
    n = 0
    for old, new in KW_LABELS:
        if old in s:
            s = s.replace(old, new, 1)
            n += 1
    if n:
        print('kw labels:', n)
    return s

def patch_board(s):
    """The battle mat, its zone labels and the fight cues are drawn in Japanese and English."""
    for old, new, label in (
        ("const zoneJp={crest:'クレストゾーン',orderZone:'オーダーゾーン',damage:'ダメージゾーン',checkZone:'トリガーゾーン',deck:'山札ゾーン',ride:'ライドデッキ',drop:'ドロップゾーン',removed:'バインドゾーン'};",
         "const zoneJp={crest:'纹章区',orderZone:'指令区',damage:'伤害区',checkZone:'触发区',deck:'卡组区',ride:'骑升卡组',drop:'弃卡区',removed:'封存区'};",
         'zone-jp'),
        ("const zoneEn={crest:'CREST',orderZone:'ORDER',damage:'DAMAGE',checkZone:'TRIGGER',deck:'DECK',ride:'RIDE',drop:'DROP',removed:'BIND'};",
         "const zoneEn={crest:'纹章',orderZone:'指令',damage:'伤害',checkZone:'触发',deck:'卡组',ride:'骑升卡组',drop:'弃卡',removed:'封存'};",
         'zone-en'),
        ("${own?'YOUR FIELD':'OPPONENT'}", "${own?'你的场地':'对手'}", 'side-tag'),
        ('>HAND <b>', '>手牌 <b>', 'hand-tag'),
        ('<span>SOUL</span>', '<span>灵魂</span>', 'soul-tag'),
        ('<span class="chip">ORDER</span>', '<span class="chip">指令</span>', 'chip-order'),
        ("title:'STAND UP',subtitle:'VANGUARD!'", "title:'起立',subtitle:'先导者！'", 'cue-start'),
        ("subtitle:'VICTORY'", "subtitle:'胜利'", 'cue-victory'),
        ("title:'GET TRIGGER'", "title:'触发判定'", 'cue-trigger'),
        ("subtitle:'YOUR TURN'", "subtitle:'你的回合'", 'cue-turn'),
        ('TURN ${state.turn}', '回合 ${state.turn}', 'turn'),
        ('PLAYER ${seat+1}', '玩家 ${seat+1}', 'seat'),
        ('PLAYER ${state.winner+1} WIN', '玩家 ${state.winner+1} 获胜', 'win'),
        ("({mulligan:'MULLIGAN',turnStartEffects:'턴 시작',standEffects:'스탠드',ride:'RIDE',main:'MAIN',battle:'BATTLE',guard:'GUARD',end:'END'})",
         "({mulligan:'重抽',turnStartEffects:'回合开始',standEffects:'重置',ride:'骑升',main:'主要',battle:'战斗',guard:'守护',end:'结束'})",
         'phase'),
        ('>DECK BUILD<', '>卡组构筑<', 'deck-build'),
        ('>DECK IMPORT<', '>导入卡组<', 'deck-import'),
        # 1.0.63 起有「监狱」等新区域，这些名字来自韩文表 zoneLabels（中文界面会落到它上面）
    ):
        s = apply(s, old, new, label)
    # Badges on the mat: REST / PARALYSIS / COLLAB / HEART / ENERGY and the action buttons.
    for old, new, expect, label in (
        ('>PARALYSIS</span>', '>麻痹</span>', 1, 'tag-paralysis'),
        ('>REST</span>', '>横置</span>', 2, 'tag-rest'),
        ('>COLLAB</span>', '>联动</span>', 1, 'tag-collab'),
        ('<span>HEART</span>', '<span>魂</span>', 1, 'tag-heart'),
        ('<em>ENERGY</em>', '<em>能量</em>', 1, 'tag-energy'),
        ('>RIDE</button>', '>骑升</button>', 2, 'btn-ride'),
        ('>GUARD OK</button>', '>确定防御</button>', 1, 'btn-guard'),
        ('>REPLAY</b>', '>回放</b>', 1, 'tag-replay'),
        ('>CLICK</span>', '>点击</span>', 1, 'tag-click'),
        ('>BROWSER FIGHT</span>', '>浏览器对战</span>', 1, 'tag-conn'),
        ('♪ SFX ON', '♪ 音效 开', 2, 'sfx-on'),
        ('♪ SFX OFF', '♪ 音效 关', 1, 'sfx-off'),
    ):
        if s.count(old) != expect:
            raise SystemExit(f'PATCH FAILED [{label}] expected {expect}, found {s.count(old)}')
        s = s.replace(old, new)
    # "DRIVE CHECK" / "DAMAGE CHECK" caption the check dialog and the fight cues.
    if s.count("?'DRIVE CHECK':'DAMAGE CHECK'") != 3:
        raise SystemExit('PATCH FAILED [check-caption]')
    s = s.replace("?'DRIVE CHECK':'DAMAGE CHECK'", "?'驱动判定':'伤害判定'")
    if s.count('D STANDARD') == 2:
        s = s.replace('D STANDARD', 'D 标准')
    else:
        # 1.0.94 起官方把格式标签简写成 STANDARD（去掉前面的 D）
        a1 = '<span class="format-tag">STANDARD</span>'
        a2 = '<small>STANDARD</small>'
        if s.count(a1) < 1 and s.count(a2) < 1:
            raise SystemExit('PATCH FAILED [format-tag]')
        s = s.replace(a1, '<span class="format-tag">D 标准</span>')
        s = s.replace(a2, '<small>D 标准</small>')
    return s


def patch_card_text_fallback(s):
    # Card names: a card without a Chinese name falls back to English (not Korean).
    s = apply(s, "const cardName=c=>c?.name?.[language]||c?.name?.ko||c?.name?.en||c?.name?.ja||c?.id||'?';",
              "const cardName=c=>c?.name?.[language]||(language==='zh'?c?.name?.en:c?.name?.ko)||c?.name?.en||c?.name?.ko||c?.name?.ja||c?.id||'?';",
              'card-name-fallback')
    s = apply(s, "const lang=c.text[language]?language:['ko','en','ja'].find(l=>c.text[l]);",
              "const lang=c.text[language]?language:(language==='zh'?['ja','en','ko']:['ko','en','ja']).find(l=>c.text[l]);",
              'text-fallback-1')
    s = apply(s, "${(c.text[language]||c.text.ko||c.text.en||c.text.ja||'').replace(/^-$/,'')}",
              "${(c.text[language]||(language==='zh'?c.text.ja:c.text.ko)||c.text.en||c.text.ja||'').replace(/^-$/,'')}",
              'text-fallback-2', 2)
    return s


def _cards_in(s):
    marker = 'const raw=[{"id":'
    i = s.find(marker)
    if i < 0:
        raise SystemExit('card db not found')
    start = i + len('const raw=')
    cards, _ = json.JSONDecoder().raw_decode(s[start:])
    return cards


def realign_dict(s, zh_names, zh_text):
    """Official re-numbering guard.

    The vendor occasionally moves a card to another id (same id, different card).
    A dict keyed by id would then paint the wrong Chinese onto it. We keep a
    snapshot of the last build's id -> ja-name (zh_idja.json) and, whenever an id
    now carries a different ja name, look the Chinese up by ja name instead.
    """
    path = os.path.join(HERE, 'zh_idja.json')
    if not os.path.exists(path):
        print('  realign: zh_idja.json absent, skip')
        return zh_names, zh_text, 0
    with open(path, encoding='utf-8') as f:
        prev = json.load(f)
    ja2n, ja2t = {}, {}
    for cid, k in prev.items():
        if not k:
            continue
        if cid in zh_names:
            ja2n.setdefault(k, set()).add(zh_names[cid])
        if cid in zh_text:
            ja2t.setdefault(k, set()).add(zh_text[cid])
    names = dict(zh_names)
    texts = dict(zh_text)
    moved = 0
    for c in _cards_in(s):
        cid = c.get('id')
        ja = ((c.get('name') or {}).get('ja') or '').strip()
        oja = prev.get(cid)
        if not ja or not oja or oja == ja:
            continue
        vs = ja2n.get(ja)
        if vs and len(vs) == 1:
            names[cid] = next(iter(vs))
            ts = ja2t.get(ja)
            if ts and len(ts) == 1:
                texts[cid] = next(iter(ts))
            moved += 1
        else:
            print(f'  realign: ambiguous id {cid} ({oja} -> {ja}), kept as is')
    if moved:
        print(f'  realign: {moved} card(s) re-mapped by ja name (official re-numbering)')
    return names, texts, moved


def save_idja(s):
    """Remember this build's id -> ja names so the next build can realign."""
    idja = {}
    for c in _cards_in(s):
        idja[c.get('id')] = ((c.get('name') or {}).get('ja') or '').strip()
    with open(os.path.join(HERE, 'zh_idja.json'), 'w', encoding='utf-8') as f:
        json.dump(idja, f, ensure_ascii=False, separators=(',', ':'))
    print(f'  id-ja map written: {len(idja)} cards')


def patch_card_db(s, zh_names, zh_text, zh_labels):
    """Add name.zh / text.zh and the card-metadata tables' zh to every card."""
    marker = 'const raw=[{"id":'
    i = s.find(marker)
    if i < 0:
        raise SystemExit('card db not found')
    start = i + len('const raw=')
    cards, end = json.JSONDecoder().raw_decode(s[start:])
    end += start
    races_zh = zh_labels.get('races', {})
    clans_zh = zh_labels.get('clans', {})
    kinds_zh = zh_labels.get('kinds', {})
    types_zh = zh_labels.get('types', {})
    n_names = n_text = n_meta = 0
    unknown_races = set()

    for c in cards:
        cid = c.get('id')
        nm = zh_names.get(cid)
        if nm:
            c.setdefault('name', {})['zh'] = nm
            n_names += 1
        tx = zh_text.get(cid)
        if tx:
            c.setdefault('text', {})['zh'] = tx
            n_text += 1
        # 双重卡（dualis）的另一面：词典键用 "<id>#order"
        dual = c.get('dualis')
        if isinstance(dual, dict):
            nm2 = zh_names.get(cid + '#order')
            if nm2:
                dual.setdefault('name', {})['zh'] = nm2
                n_names += 1
            tx2 = zh_text.get(cid + '#order')
            if tx2:
                dual.setdefault('text', {})['zh'] = tx2
                n_text += 1

        meta = c.get('cardMetadata')
        if not isinstance(meta, dict):
            continue
        touched = False

        races = meta.get('races')
        if isinstance(races, dict) and races.get('ja'):
            parts, hit = [], False
            for tok in [x.strip() for x in str(races['ja']).split('/')]:
                zh = races_zh.get(tok)
                if zh:
                    hit = True
                elif tok and tok != '-':
                    unknown_races.add(tok)
                parts.append(zh or tok)
            if hit:
                races['zh'] = '/'.join(parts)
                touched = True

        clan_ja = meta.get('clan')
        if isinstance(meta.get('clanNames'), dict) and clan_ja in clans_zh:
            meta['clanNames']['zh'] = clans_zh[clan_ja]
            touched = True

        kinds = meta.get('orderKinds')
        names = meta.get('orderKindNames')
        if isinstance(kinds, list) and isinstance(names, dict):
            zh_list = [kinds_zh.get(k) for k in kinds]
            if all(zh_list):
                names['zh'] = zh_list
                touched = True

        ctype = meta.get('cardType')
        if isinstance(ctype, dict) and ctype.get('ja') in types_zh:
            ctype['zh'] = types_zh[ctype['ja']]
            touched = True

        if touched:
            n_meta += 1

    body = json.dumps(cards, ensure_ascii=False, separators=(',', ':'))
    print(f'  card db: {len(cards)} cards, names zh={n_names}, text zh={n_text}, metadata zh={n_meta}')
    if unknown_races:
        print(f'  races without Chinese ({len(unknown_races)}): {sorted(unknown_races)[:12]}')
    return s[:start] + body + s[end:]


def _strip_tags(v):
    t = re.sub(r'<[^>]+>', '', v)
    return re.sub(r'\s+', ' ', t).strip()


def _js_array_text(s, start):
    i = start
    depth = 0
    n = len(s)
    BT = chr(96)
    while i < n:
        ch = s[i]
        if ch == '"' or ch == "'" or ch == BT:
            q = ch
            i += 1
            while i < n:
                if s[i] == '\\':
                    i += 2
                    continue
                if s[i] == q:
                    break
                i += 1
        elif ch == '[':
            depth += 1
        elif ch == ']':
            depth -= 1
            if depth == 0:
                return s[start:i + 1]
        i += 1
    raise SystemExit('unterminated array literal')


def _js_literal(s, i):
    """纯 Python 解析 JS 字面量（字符串/反引号模板字符串/数组/对象/数字），不依赖 node。"""
    n = len(s)

    def skip(i):
        while i < n and s[i] in ' \t\r\n':
            i += 1
        return i

    def err(i, msg):
        raise SystemExit('JS literal: %s at %d (%r)' % (msg, i, s[i:i + 40]))

    def parse_escape(i):
        # s[i] == '\\'，返回 (字符, 新位置)
        i += 1
        if i >= n:
            err(i, 'unterminated escape')
        e = s[i]
        i += 1
        if e == 'n':
            return '\n', i
        if e == 'r':
            return '\r', i
        if e == 't':
            return '\t', i
        if e == 'b':
            return '\b', i
        if e == 'f':
            return '\f', i
        if e == 'v':
            return '\v', i
        if e == '0':
            return '\0', i
        if e == 'x':
            return chr(int(s[i:i + 2], 16)), i + 2
        if e == 'u':
            if s[i:i + 1] == '{':
                j = s.find('}', i)
                if j < 0:
                    err(i, 'bad \\u{}')
                return chr(int(s[i + 1:j], 16)), j + 1
            return chr(int(s[i:i + 4], 16)), i + 4
        if e == '\r':
            if s[i:i + 1] == '\n':
                i += 1
            return '', i
        if e == '\n':
            return '', i
        return e, i

    def parse_str(i):
        q = s[i]
        i += 1
        out = []
        while i < n:
            c = s[i]
            if c == q:
                return ''.join(out), i + 1
            if c == '\\':
                ch, i = parse_escape(i)
                out.append(ch)
                continue
            out.append(c)
            i += 1
        err(i, 'unterminated string')

    def parse_template(i):
        i += 1
        out = []
        while i < n:
            c = s[i]
            if c == '`':
                return ''.join(out), i + 1
            if c == '\\':
                ch, i = parse_escape(i)
                out.append(ch)
                continue
            if c == '$' and s[i + 1:i + 2] == '{':
                err(i, 'template interpolation not supported')
            out.append(c)
            i += 1
        err(i, 'unterminated template')

    def parse_value(i):
        i = skip(i)
        if i >= n:
            err(i, 'unexpected end')
        c = s[i]
        if c == '"' or c == "'":
            return parse_str(i)
        if c == '`':
            return parse_template(i)
        if c == '[':
            arr = []
            i = skip(i + 1)
            if i < n and s[i] == ']':
                return arr, i + 1
            while True:
                v, i = parse_value(i)
                arr.append(v)
                i = skip(i)
                if i >= n:
                    err(i, 'unterminated array')
                if s[i] == ',':
                    i = skip(i + 1)
                    if i < n and s[i] == ']':
                        return arr, i + 1
                    continue
                if s[i] == ']':
                    return arr, i + 1
                err(i, 'expected , or ]')
        if c == '{':
            obj = {}
            i = skip(i + 1)
            if i < n and s[i] == '}':
                return obj, i + 1
            while True:
                i = skip(i)
                if s[i] in '"\'`':
                    k, i = (parse_template(i) if s[i] == '`' else parse_str(i))
                else:
                    j = i
                    while j < n and (s[j].isalnum() or s[j] in '_$'):
                        j += 1
                    if j == i:
                        err(i, 'bad object key')
                    k, i = s[i:j], j
                i = skip(i)
                if s[i:i + 1] != ':':
                    err(i, 'expected :')
                v, i = parse_value(i + 1)
                obj[k] = v
                i = skip(i)
                if i < n and s[i] == ',':
                    i = skip(i + 1)
                    if i < n and s[i] == '}':
                        return obj, i + 1
                    continue
                if i < n and s[i] == '}':
                    return obj, i + 1
                err(i, 'expected , or }')
        if c == '-' or c.isdigit():
            j = i
            if s[j] == '-':
                j += 1
            while j < n and (s[j].isdigit() or s[j] in '.eE+-'):
                if s[j] in '+-' and s[j - 1] not in 'eE':
                    break
                j += 1
            t = s[i:j]
            return (float(t) if any(x in t for x in '.eE') else int(t)), j
        for kw, val in (('true', True), ('false', False), ('null', None), ('undefined', None)):
            if s.startswith(kw, i) and not (i + len(kw) < n and (s[i + len(kw)].isalnum() or s[i + len(kw)] in '_$')):
                return val, i + len(kw)
        err(i, 'unexpected char')

    return parse_value(i)


def patch_text_table(s, zh_ui, zh_extra=None):
    i = s.find('TEXT2=[')
    if i < 0:
        raise SystemExit('TEXT2 not found')
    start = i + len('TEXT2=')
    try:
        arr, end = json.JSONDecoder().raw_decode(s[start:])
        span_end = start + end
    except Exception:
        # 官方 TEXT2 里混有反引号模板字符串等非 JSON 写法：纯 Python 解析，不依赖 node
        arr, span_end = _js_literal(s, start)   # 返回的是绝对下标
    out_rows, missing = [], 0
    for row in arr:
        ko, en, ja = row[0], row[1], row[2]
        zh = zh_ui.get(ko)
        if zh is None:
            missing += 1
            zh = en
        out_rows.append([ko, en, ja, zh])
    seen = {e[0] for e in out_rows}
    added = 0
    for ko, zh in sorted((zh_extra or {}).items()):
        for key in (ko, _strip_tags(ko)):
            if not key or key in seen:
                continue
            seen.add(key)
            out_rows.append([key, key, key, zh])
            added += 1
    body = json.dumps(out_rows, ensure_ascii=False, separators=(',', ':'))
    print('  ui dictionary: %d entries (%d without Chinese, English used; %d engine strings appended)'
          % (len(out_rows), missing, added))
    return s[:start] + body + s[span_end:]
def patch_stale_room(s):
    """断线/重启后 room 变量残留，导致「请先离开当前房间」而无法建房或参赛。
    建房与参赛前先自动离开残留房间。"""
    s = apply(s, "if(room)throw Error('현재 방에서 나간 뒤 새 방을 만드세요.');",
              "if(room){try{await leaveRoom();}catch{}}room=null;if(room)throw Error('현재 방에서 나간 뒤 새 방을 만드세요.');",
              'room-guard-create')
    s = apply(s, "if(room)throw Error('현재 방에서 나간 뒤 참가하세요.');",
              "if(room){try{await leaveRoom();}catch{}}room=null;if(room)throw Error('현재 방에서 나간 뒤 참가하세요.');",
              'room-guard-join')
    return s


def patch_room_panel(s):
    """建房者看不到房间面板：entered() 里的 poll() 在 busy 状态直接返回，
    随后 closeMatch() 把 #board 还给首页，房间视图要等对手加入才出现。
    建房成功后延时把房间视图重绘到 #board（reset 清掉 render 的去重缓存）。"""
    old = "try{await listen();await entered(room);}catch(e){"
    new = ("try{await listen();await entered(room);"
           "setTimeout(async()=>{try{if(!room)return;const _b=await api(roomPath(),undefined,true);"
           "if(!room||!_b||!_b.waiting||_b.state)return;"
           "closeMatch();gameLobby.reset();gameLobby.render(_b);}catch(_e){}},1600);"
           "}catch(e){")
    return apply(s, old, new, 'room-panel-open')


POPOVER_SHIM = r""";(function(){try{
  if(!window.HTMLElement||!window.HTMLElement.prototype)return;
  var p=window.HTMLElement.prototype;
  if(typeof p.showPopover==='function')return;
  var st=document.createElement('style');
  st.textContent='[popover]:not([data-pop]){display:none !important}[popover][data-pop]{display:block !important}#deckExportDialog:not([data-pop]){display:none !important}';
  (document.head||document.documentElement).appendChild(st);
  p.showPopover=function(){this.setAttribute('data-pop','');};
  p.hidePopover=function(){this.removeAttribute('data-pop');};
  p.togglePopover=function(){this.hasAttribute('data-pop')?this.removeAttribute('data-pop'):this.setAttribute('data-pop','');};
  var m=p.matches;
  p.matches=function(sel){if(sel===':popover-open')return this.hasAttribute('data-pop');return m.call(this,sel);};
}catch(e){}})();"""


def patch_popover(s):
    """老 WebView(Chrome<114) 没有 Popover API，会让 popover 元素常显。"""
    if 'data-pop' in s:
        return s
    marker = '<script>'
    cnt = s.count(marker)
    if cnt != 1:
        raise SystemExit('PATCH FAILED [popover]: script tag count %d' % cnt)
    return s.replace(marker, marker + POPOVER_SHIM, 1)


def patch_zoom(s):
    """手机文本框聚焦会被 WebView 自动放大且不还原：禁止用户缩放。
    注意只能加 user-scalable=no：再加 maximum-scale=1 会让 width=1200 的移动端
    布局失去「自动缩放到屏幕宽度」的能力，画面会被横向裁切。"""
    s = apply(s, '<meta name="viewport" content="width=device-width, initial-scale=1">',
              '<meta name="viewport" content="width=device-width, initial-scale=1, user-scalable=no">',
              'viewport-meta')
    old = "?'width=1200'+(fight&&chatZoom?', minimum-scale='+chatZoom+', maximum-scale='+chatZoom:''):'width=device-width, initial-scale=1'"
    new = ("?'width=1200'+(fight&&chatZoom?', minimum-scale='+chatZoom+', maximum-scale='+chatZoom:"
           "', user-scalable=no'):'width=device-width, initial-scale=1, user-scalable=no'")
    s = apply(s, old, new, 'viewport-js')
    return s


HEARTBEAT = r"""
;(function(){
  var h=location.hostname;
  if(h!=='127.0.0.1'&&h!=='localhost')return;
  var dead=0;
  setInterval(function(){
    fetch(location.origin+'/__alive?t='+Date.now(),{cache:'no-store'}).then(function(){dead=0;}).catch(function(){
      dead++;
      if(dead<2)return;
      if(!document.getElementById('__hbx')){
        var d=document.createElement('div');
        d.id='__hbx';
        d.style.cssText='position:fixed;inset:0;z-index:2147483647;background:#0b1220;color:#e8eefc;'
          +'display:flex;flex-direction:column;align-items:center;justify-content:center;'
          +'font:16px/2.2 system-ui,sans-serif;text-align:center';
        d.innerHTML='<div style="font-size:20px">本地服务已关闭</div>'
          +'<div style="opacity:.65;font-size:13px">这个窗口可以关掉了</div>';
        document.body.appendChild(d);
      }
      try{window.close();}catch(e){}
    });
  },1000);
})();
"""


def patch_local_api(s):
    """注入的 <base href> 会让站内所有相对地址都指向官方站，连 fetch('/decks') 和
    EventSource('/alive') 也跑到官方站去。本地服务器提供的接口必须钉在 location.origin 上，
    否则卡组落盘永远失败（页面会静默回落到 localStorage）。"""
    s = apply(s, 'async function deckRequest(path,data){const r=await fetch(path,',
              'async function deckRequest(path,data){const r=await fetch(location.origin+path,',
              'deck-request-origin')
    s = apply(s, "new EventSource('/alive')", "new EventSource(location.origin+'/alive')", 'alive-origin')
    return s


def patch_heartbeat(s):
    """关掉启动窗口后，本地服务消失 —— 让页面自己发现并关闭浏览器窗口（不影响用户其它标签页）。"""
    s = apply(s, '<script>', '<script>\n' + HEARTBEAT, 'heartbeat')
    return s


ZONE_KO_ZH = {
    'deck': '卡组', 'hand': '手牌', 'soul': '灵魂', 'drop': '弃卡',
    'ride': '骑升卡组', 'damage': '伤害', 'prison': '监狱',
    'orderZone': '指令区', 'arms': '装备', 'attached': '着装',
    'effectZone': '公开卡', 'guardian': '守护者', 'removed': '封存区',
    'checkZone': '触发判定', 'monsterBox': '怪兽 BOX', 'gZone': 'G 区',
    'specialMoveZone': '必杀技区', 'crests': '纹章', 'hearts': '心卡',
    'legion': 'D 双斗搭档', 'gauge': '计量',
    'gauge:星域': '星域计量', 'gauge:バディ': '计量',
    'hinamizawaLevel': '雏见泽症候群 Lv 标记',
    'gauge:自己改修': '自我改修计量', 'gauge:時刻印': '时刻印计量',
    'gauge:プラント': '种植计量',
}


def patch_zone_labels(s):
    """zoneLabels 是韩文区域名表，中文界面会落到它上面（1.0.63 新增「监狱」等区域）。"""
    m = re.search(r"const zoneLabels=\{([^{}]*)\};", s)
    if not m:
        raise SystemExit('PATCH FAILED [zone-ko]: zoneLabels object not found')
    body = m.group(1)
    pairs = re.findall(r"(?:'([^']+)'|([A-Za-z_$][\w$]*))\s*:\s*'([^']*)'", body)
    if len(pairs) < 20:
        raise SystemExit(f'PATCH FAILED [zone-ko]: parsed only {len(pairs)} pairs')
    out = []
    for qk, bare, val in pairs:
        key = qk or bare
        out.append("'%s':'%s'" % (key, ZONE_KO_ZH.get(key, val)))
    s = s[:m.start()] + 'const zoneLabels={' + ','.join(out) + '};' + s[m.end():]
    return s


# >>> NET_UI
NET_JS = r""";(function(){
  try {
  /* 汉化版自己的功能面板：顶部栏齿轮旁边多一个同款齿轮按钮，点开是「汉化版工具」，
     里面放 屏幕方向 + 实验功能（默认关）→ 网络线路（实验性，默认关）。
     网络线路三档：保持原版 / 尝试国内中转·直连 / 自定义中转。不做自动测速。 */
  var KEY = 'fanguard-net-v1';
  /* 国内公共 STUN（真机实测可用的四台，20–50ms） */
  var CN_STUN = ['stun:hitv.com:3478', 'stun:chat.bilibili.com:3478', 'stun:douyucdn.cn:18000', 'stun:miwifi.com:3478'];
  var MODES = [
    ['orig', '保持原版'],
    ['cn', '尝试国内中转/直连'],
    ['custom', '自定义中转']
  ];

  function load() {
    try {
      var v = JSON.parse(localStorage.getItem(KEY) || '{}');
      return v && typeof v === 'object' ? v : {};
    } catch (e) { return {}; }
  }
  function save(v) {
    try { localStorage.setItem(KEY, JSON.stringify(v)); } catch (e) {}
  }
  function state() {
    var s = load();
    /* 老版本四档（auto/cn/turn/off）迁到新三档 */
    if (s.mode === 'auto') s.mode = 'cn';
    if (s.mode === 'turn') s.mode = 'custom';
    if (s.mode === 'off') s.mode = 'orig';
    if (s.mode !== 'orig' && s.mode !== 'cn' && s.mode !== 'custom') s.mode = 'orig';
    if (!s.turn) s.turn = { urls: '', user: '', pass: '' };
    s.exp = !!s.exp;
    s.netOn = !!s.netOn;
    s.replayOn = !!s.replayOn;
    return s;
  }
  function active(s) { return !!(s.exp && s.netOn); }

  /* ---------- 生效中的服务器列表（保持原版 = 空数组 = 完全不干预） ---------- */
  function servers() {
    var s = state();
    if (!active(s)) return [];
    if (s.mode === 'orig') return [];
    if (s.mode === 'custom') {
      var t = s.turn || {};
      if (!t.urls) return [];
      var one = { urls: t.urls };
      if (t.user) { one.username = t.user; one.credential = t.pass || ''; }
      return [one];
    }
    return CN_STUN.map(function(u) { return { urls: u }; });
  }

  function install() {
    var Orig = window.RTCPeerConnection;
    if (!Orig || Orig.__fgPatched) return;
    var Patched = function(config, opts) {
      try {
        var extra = servers();
        /* 显式给了空 iceServers 的是局域网模式：不要往里塞外网 STUN */
        if (config && Array.isArray(config.iceServers) && config.iceServers.length === 0) extra = [];
        if (extra.length) {
          config = config ? Object.assign({}, config) : {};
          var list = (config.iceServers || []).slice();
          extra.forEach(function(e) {
            var has = list.some(function(x) {
              var a = x && x.urls, b = e.urls;
              return String(a) === String(b) || (Array.isArray(a) && a.indexOf(b) >= 0);
            });
            if (!has) list.push(e);
          });
          config.iceServers = list;
        }
      } catch (e) {}
      return new Orig(config, opts);
    };
    Patched.prototype = Orig.prototype;
    Patched.__fgPatched = true;
    window.RTCPeerConnection = Patched;
    if (window.webkitRTCPeerConnection) window.webkitRTCPeerConnection = Patched;
  }

  /* ---------- 面板元素 ---------- */
  var panelEl = null, bodyEl = null, hintEl = null, orientBox = null, replayCb = null, replayHint = null;

  function hintText(s) {
    if (s.mode === 'orig') return '保持官方设置：不额外加任何服务器，行为与官方一致。';
    if (s.mode === 'custom') {
      return s.turn && s.turn.urls
        ? '已填中转地址：' + s.turn.urls + '。能直连就直连，连不上才走它。'
        : '留空即可。有需要再把 turn:域名:3478 和账号密码发给你朋友填。';
    }
    return '会额外附带 4 台国内公共打洞服务器，能直连时延迟更低；不通就还是走官方。';
  }

  function refresh() {
    var s = state();
    if (hintEl) hintEl.textContent = hintText(s);
    var turnBox = document.getElementById('netTurnBox');
    if (turnBox) turnBox.style.display = s.mode === 'custom' ? 'flex' : 'none';
    if (panelEl) panelEl.style.display = '';   /* 面板常驻：不勾实验功能也能看到勾选框 */
    var fold = document.getElementById('netPanel');
    if (fold) fold.style.display = s.exp ? 'flex' : 'none';
    if (bodyEl) bodyEl.style.display = active(s) ? 'flex' : 'none';
    if (replayCb) replayCb.checked = s.replayOn;
    updateReplayHint();
  }

  function checkRow(text) {
    var l = document.createElement('label');
    l.style.cssText = 'display:flex;flex-direction:row;align-items:center;justify-content:flex-start;gap:8px;font-size:13px;padding:3px 0;';
    var cb = document.createElement('input');
    cb.type = 'checkbox';
    cb.style.cssText = 'width:16px;height:16px;flex:0 0 auto;';
    l.appendChild(cb);
    l.appendChild(document.createTextNode(text));
    return { el: l, cb: cb };
  }

  /* 屏幕方向：优先把设置菜单里注入的那一行搬过来；没有就自己建一个 */
  function ensureOrientation() {
    if (!orientBox) return;
    var sel = document.getElementById('orientSelect');
    if (sel) {
      var lbl = sel.closest('label');
      if (lbl && lbl.parentNode !== orientBox) orientBox.appendChild(lbl);
      return;
    }
    if (orientBox.querySelector('#fgOrientSel')) return;
    var bridge = window.FanguardOrientation;
    if (!bridge) return; /* 电脑版不出这一行 */
    var l = document.createElement('label');
    l.style.cssText = 'display:flex;align-items:center;justify-content:space-between;gap:8px;font-size:13px;';
    l.setAttribute('translate', 'no');
    l.appendChild(document.createTextNode('屏幕方向'));
    var s = document.createElement('select');
    s.id = 'fgOrientSel';
    s.setAttribute('translate', 'no');
    [['portrait', '竖屏'], ['landscape', '横屏'], ['auto', '自动旋转（测试项）']].forEach(function(m) {
      var o = document.createElement('option');
      o.value = m[0]; o.textContent = m[1];
      s.appendChild(o);
    });
    try { s.value = bridge.get() || 'portrait'; } catch (e) {}
    s.addEventListener('change', function() { try { bridge.set(s.value); } catch (e) {} });
    l.appendChild(s);
    orientBox.appendChild(l);
  }

  /* ---------- 对局结束自动保存回放 ---------- */
  function replayFolderInfo() {
    try {
      if (window.FanguardSaver && window.FanguardSaver.getReplayFolderState) {
        var raw = window.FanguardSaver.getReplayFolderState();
        var j = JSON.parse(raw || '{}');
        return j && typeof j === 'object' ? j : {};
      }
    } catch (e) {}
    return null;
  }
  function updateReplayHint() {
    if (!replayHint) return;
    var bridge = !!(window.FanguardSaver && window.FanguardSaver.saveReplay);
    if (bridge) {
      var j = replayFolderInfo();
      replayHint.textContent = (j && j.ok)
        ? '对局结束自动存进：' + (j.label || 'FANGUARD汉化版 缓存文件') + '\\回放（日志在 \\LOG）'
        : '打开时选一次文件夹就行；之后每次自动存到所选位置下的「FANGUARD汉化版 缓存文件」。';
    } else {
      replayHint.textContent = '对局结束自动存到：工具\\自保存的对局回放';
    }
  }
  function onReplayToggle() {
    var st = state();
    st.replayOn = !!(replayCb && replayCb.checked);
    save(st);
    if (st.replayOn && window.FanguardSaver && window.FanguardSaver.chooseReplayFolder) {
      var j = replayFolderInfo();
      if (!j || !j.ok) {
        window.__fgReplayFolderResult = function(ok, msg) {
          try {
            var s2 = state();
            if (!ok) s2.replayOn = false;
            save(s2);
            refresh();
            if (ok && window.__fgReplayToast) {
              window.__fgReplayToast(true, '回放将自动保存到 ' + (msg || 'FANGUARD汉化版 缓存文件') + '\\回放');
            }
          } catch (e) {}
        };
        try { window.FanguardSaver.chooseReplayFolder(); } catch (e) {}
      }
    }
    refresh();
  }

  function mount() {
    var host = document.querySelector('.header-tools');
    var gear = document.querySelector('details.settings');
    if (!host || !gear) return false;
    if (document.getElementById('fgTools')) { ensureOrientation(); return true; }
    var s = state();

    /* 复制一个同款齿轮按钮（结构和图标跟设置一模一样） */
    var box = document.createElement('details');
    box.id = 'fgTools';
    box.className = 'settings fg-tools';
    var sum = gear.querySelector('summary');
    box.appendChild(sum ? sum.cloneNode(true) : document.createElement('summary'));
    box.querySelector('summary').setAttribute('title', '汉化版工具');

    panelEl = document.createElement('div');
    panelEl.className = 'settings-menu fg-panel';
    panelEl.id = 'fgPanel';
    /* 固定定位：绝对定位会以 32px 宽的齿轮为包含块，右对齐后左边会跑到屏幕外 */
    panelEl.style.cssText = 'width:290px;padding:10px 12px;flex-direction:column;gap:6px;position:fixed;right:8px;top:50px;max-height:70vh;overflow-y:auto;';
    function placePanel() {
      try {
        var r = box.getBoundingClientRect();
        var top = Math.max(44, Math.round(r.bottom + 6));
        panelEl.style.top = top + 'px';
        panelEl.style.maxHeight = Math.max(140, innerHeight - top - 10) + 'px';
      } catch (e) {}
    }

    var title = document.createElement('div');
    title.style.cssText = 'font-size:12px;opacity:.6;padding-bottom:2px;';
    title.textContent = '汉化版工具';
    panelEl.appendChild(title);

    orientBox = document.createElement('div');
    orientBox.id = 'fgOrientBox';
    orientBox.style.cssText = 'display:flex;flex-direction:column;gap:6px;';
    panelEl.appendChild(orientBox);

    var rep = checkRow('对局结束自动保存回放');
    rep.el.id = 'fgReplayBox';
    rep.cb.id = 'fgReplayOn';
    rep.cb.checked = s.replayOn;
    panelEl.appendChild(rep.el);

    replayHint = document.createElement('div');
    replayHint.id = 'fgReplayHint';
    replayHint.style.cssText = 'font-size:12px;opacity:.75;line-height:1.5;text-align:left;padding:0 0 4px 0;word-break:break-all;';
    panelEl.appendChild(replayHint);

    rep.cb.addEventListener('change', onReplayToggle);
    replayCb = rep.cb;

    var exp = checkRow('实验功能（测试项）');
    exp.el.id = 'netExpBox';
    exp.cb.checked = s.exp;
    panelEl.appendChild(exp.el);

    var fold = document.createElement('div');
    fold.id = 'netPanel';
    fold.style.cssText = 'display:' + (s.exp ? '' : 'none') + ';flex-direction:column;gap:6px;padding-left:10px;border-left:1px solid rgba(255,255,255,.12);margin-left:2px;';

    var en = checkRow('网络线路（实验性）');
    en.el.id = 'netEnableBox';
    en.cb.id = 'netEnable';
    en.cb.checked = s.netOn;
    fold.appendChild(en.el);

    bodyEl = document.createElement('div');
    bodyEl.id = 'netBody';
    bodyEl.style.cssText = 'display:' + (active(s) ? '' : 'none') + ';flex-direction:column;gap:6px;padding-left:10px;';

    var head = document.createElement('label');
    head.style.cssText = 'display:flex;flex-direction:row;align-items:center;justify-content:space-between;gap:8px;font-size:13px;width:100%;';
    head.appendChild(document.createTextNode('线路'));
    var sel = document.createElement('select');
    sel.id = 'netSelect';
    sel.setAttribute('translate', 'no');
    MODES.forEach(function(m) {
      var o = document.createElement('option');
      o.value = m[0]; o.textContent = m[1];
      sel.appendChild(o);
    });
    sel.value = s.mode;
    head.appendChild(sel);
    bodyEl.appendChild(head);

    var turnBox = document.createElement('div');
    turnBox.id = 'netTurnBox';
    turnBox.style.cssText = 'display:none;flex-direction:column;gap:4px;';
    ['urls', 'user', 'pass'].forEach(function(k) {
      var inp = document.createElement('input');
      inp.id = 'netTurn_' + k;
      inp.type = k === 'pass' ? 'password' : 'text';
      inp.placeholder = k === 'urls' ? 'turn:你的域名:3478' : (k === 'user' ? '用户名' : '密码');
      inp.setAttribute('translate', 'no');
      inp.style.cssText = 'width:100%;box-sizing:border-box;padding:6px 8px;border-radius:6px;border:1px solid rgba(255,255,255,.18);background:rgba(0,0,0,.35);color:inherit;font-size:12px;';
      inp.value = (s.turn && s.turn[k]) || '';
      inp.addEventListener('change', function() {
        var st = state();
        st.turn[k] = inp.value.trim();
        save(st);
        refresh();
      });
      turnBox.appendChild(inp);
    });
    bodyEl.appendChild(turnBox);

    hintEl = document.createElement('div');
    hintEl.id = 'netHint';
    hintEl.style.cssText = 'font-size:12px;opacity:.75;line-height:1.5;text-align:left;';
    bodyEl.appendChild(hintEl);

    fold.appendChild(bodyEl);
    panelEl.appendChild(fold);
    box.appendChild(panelEl);

    exp.cb.addEventListener('change', function() {
      var st = state();
      st.exp = exp.cb.checked;
      save(st);
      refresh();
    });
    en.cb.addEventListener('change', function() {
      var st = state();
      st.netOn = en.cb.checked;
      save(st);
      refresh();
    });
    sel.addEventListener('change', function() {
      var st = state();
      st.mode = sel.value;
      save(st);
      refresh();
    });

    /* 放到齿轮容器旁边（横向并排），而不是塞进 .settings-wrap 里（那是个竖排容器） */
    var wrap = gear.parentNode;
    if (wrap && wrap.parentNode === host) host.insertBefore(box, wrap);
    else if (wrap) wrap.insertBefore(box, gear);
    else host.appendChild(box);

    ensureOrientation();
    refresh();
    try {
      box.addEventListener('toggle', function () { if (box.open) placePanel(); });
      window.addEventListener('resize', placePanel);
      window.addEventListener('orientationchange', placePanel);
    } catch (e) {}
    return true;
  }

  /* 放到当前脚本跑完之后再动手：绝不打断页面自己的初始化 */
  function boot() {
    try {
      state();
      install();
      if (!mount()) {
        document.addEventListener('DOMContentLoaded', mount, { once: true });
        setTimeout(mount, 300); setTimeout(mount, 1200); setTimeout(mount, 2500);
      }
      setTimeout(ensureOrientation, 1500);
      setTimeout(ensureOrientation, 3000);
    } catch (e) { try { console.warn('[fg-tools]', e); } catch (_) {} }
  }
  setTimeout(boot, 0);
  } catch (e) { try { console.warn('[fg-tools]', e); } catch (_) {} }
})();

;(function(){
  try {
  /* 对局结束自动保存回放：开关在「汉化版工具」里；不改游戏逻辑，只在结束时替你点一次「导出回放」，
     截住它生成的 blob 再交给电脑版本地服务 / 手机版 FanguardSaver 落盘。 */
  var KEY = 'fanguard-net-v1';
  var origCreate = URL.createObjectURL;
  var origRevoke = URL.revokeObjectURL;
  var origClick = HTMLAnchorElement.prototype.click;
  var blobByUrl = {};
  var cap = { pending: false, started: 0, waitTimer: 0 };
  var lastKey = '';
  var toastEl = null;

  function pageLog(line) {
    try {
      if (window.FanguardSaver && window.FanguardSaver.appendLog) {
        window.FanguardSaver.appendLog(String(line).slice(0, 2000));
      }
    } catch (e) {}
  }
  function enabled() {
    try {
      var s = JSON.parse(localStorage.getItem(KEY) || '{}');
      return !!(s && s.replayOn);
    } catch (e) { return false; }
  }
  function fgNote(ok, msg) {
    try { console.log('[fg-replay] ' + (ok ? 'OK' : 'FAIL') + ' ' + msg); } catch (e) {}
    try { pageLog('[replay] ' + (ok ? 'OK' : 'FAIL') + ' ' + msg); } catch (e) {}
    try {
      if (!toastEl) {
        toastEl = document.createElement('div');
        toastEl.id = 'fgReplayToast';
        toastEl.style.cssText = 'position:fixed;left:50%;bottom:22px;transform:translateX(-50%);z-index:99999;background:rgba(20,26,38,.92);color:#e8eef7;font-size:13px;padding:8px 14px;border-radius:8px;border:1px solid rgba(255,255,255,.16);pointer-events:none;transition:opacity .4s;max-width:80vw;text-align:center;';
        (document.body || document.documentElement).appendChild(toastEl);
      }
      toastEl.textContent = msg;
      toastEl.style.opacity = '1';
      if (toastEl.__t) clearTimeout(toastEl.__t);
      toastEl.__t = setTimeout(function() { toastEl.style.opacity = '0'; }, 2600);
    } catch (e) {}
  }
  window.__fgReplayToast = fgNote;

  /* 控制台警告/错误也写进手机端 LOG 文件夹（只记运行信息，不记账号卡组） */
  try {
    var ce = console.error, cw = console.warn;
    console.error = function() {
      try { pageLog('[error] ' + Array.prototype.join.call(arguments, ' ')); } catch (e) {}
      return ce.apply(console, arguments);
    };
    console.warn = function() {
      try { pageLog('[warn] ' + Array.prototype.join.call(arguments, ' ')); } catch (e) {}
      return cw.apply(console, arguments);
    };
    window.addEventListener('error', function(ev) {
      try { pageLog('[error] ' + (ev.message || '') + ' @' + (ev.filename || '') + ':' + (ev.lineno || 0)); } catch (e) {}
    });
    window.addEventListener('unhandledrejection', function(ev) {
      try {
        var r = ev.reason;
        pageLog('[reject] ' + (r && (r.stack || r.message) ? (r.stack || r.message) : r));
      } catch (e) {}
    });
  } catch (e) {}

  /* blob URL 映射：导出时 download() 新建 blob URL 再建 <a download> 点击 */
  URL.createObjectURL = function(b) {
    var u = origCreate.call(URL, b);
    try { if (b && typeof b === 'object' && typeof b.size === 'number') blobByUrl[u] = b; } catch (e) {}
    return u;
  };
  URL.revokeObjectURL = function(u) {
    try { delete blobByUrl[u]; } catch (e) {}
    return origRevoke.call(URL, u);
  };

  function pad2(n) { return n < 10 ? '0' + n : '' + n; }
  function buildName(orig) {
    var d = new Date();
    var ts = d.getFullYear() + pad2(d.getMonth() + 1) + pad2(d.getDate()) + '_' + pad2(d.getHours()) + pad2(d.getMinutes()) + pad2(d.getSeconds());
    var gz = /\.gz$/i.test(orig || '');
    var code = '';
    try {
      var r = JSON.parse(sessionStorage.getItem('vg-room') || 'null');
      if (r && r.code) code = '_' + String(r.code).replace(/[^A-Za-z0-9_-]/g, '');
    } catch (e) {}
    return '回放_' + ts + code + (gz ? '.json.gz' : '.json');
  }
  function bytesToB64(bytes) {
    var s = '';
    var CH = 0x8000;
    for (var i = 0; i < bytes.length; i += CH) {
      s += String.fromCharCode.apply(null, bytes.subarray(i, Math.min(bytes.length, i + CH)));
    }
    return btoa(s);
  }
  function fallbackDownload(blob, origName) {
    try {
      var u = origCreate.call(URL, blob);
      var a = document.createElement('a');
      a.href = u;
      a.download = origName || 'fight-replay.json.gz';
      origClick.call(a);
      setTimeout(function() { try { origRevoke.call(URL, u); } catch (e) {} }, 10000);
    } catch (e) { fgNote(false, '回放保存失败：' + (e.message || e)); }
  }
  function saveBlob(blob, origName) {
    var name = buildName(origName);
    try {
      if (window.FanguardSaver && window.FanguardSaver.saveReplay) {
        blob.arrayBuffer().then(function(ab) {
          var b64 = bytesToB64(new Uint8Array(ab));
          window.FanguardSaver.saveReplay(name, b64);
        }, function() {
          fgNote(false, '读不回放数据，改用浏览器下载');
          fallbackDownload(blob, origName);
        });
      } else {
        // 页面带 <base href="https://fanguard-d.pages.dev/">，相对地址 /__replay_save 会被解析到线上站；
        // 必须用 location.origin 拼绝对地址，才打得到电脑版本地服务（否则 POST 404 → 回退浏览器下载）。
        fetch(location.origin + '/__replay_save?name=' + encodeURIComponent(name), { method: 'POST', body: blob })
          .then(function(r) {
            if (!r.ok) throw new Error('HTTP ' + r.status);
            return r.json();
          })
          .then(function(j) {
            if (j && j.ok) fgNote(true, '回放已自动保存：' + name);
            else { fgNote(false, '回放保存失败，改用浏览器下载'); fallbackDownload(blob, origName); }
          })
          .catch(function() { fgNote(false, '回放保存失败，改用浏览器下载'); fallbackDownload(blob, origName); });
      }
    } catch (e) {
      fgNote(false, '回放保存异常：' + (e.message || e));
      fallbackDownload(blob, origName);
    }
  }
  window.__fgReplaySaved = function(ok, msg) {
    if (ok) fgNote(true, '回放已自动保存：' + (msg || ''));
    else fgNote(false, '回放自动保存失败：' + (msg || ''));
  };

  /* 拦截 <a download> 的点击（导出回放时 download() 会 a.click()） */
  HTMLAnchorElement.prototype.click = function() {
    try {
      if (cap.pending) {
        var dl = this.getAttribute ? this.getAttribute('download') : '';
        var href = this.href || '';
        if (dl && /^blob:/.test(href) && blobByUrl[href]) {
          var blob = blobByUrl[href];
          cap.pending = false;
          if (cap.waitTimer) { clearTimeout(cap.waitTimer); cap.waitTimer = 0; }
          saveBlob(blob, dl);
          return;
        }
      }
    } catch (e) {}
    return origClick.apply(this, arguments);
  };

  function autoSave() {
    cap.pending = true;
    cap.started = Date.now();
    var btn = document.getElementById('exportReplay');
    if (!btn) { cap.pending = false; fgNote(false, '没找到保存回放入口'); return; }
    try { btn.click(); } catch (e) { cap.pending = false; fgNote(false, '触发保存失败：' + (e.message || e)); return; }
    if (cap.waitTimer) clearTimeout(cap.waitTimer);
    cap.waitTimer = setTimeout(function() {
      cap.waitTimer = 0;
      if (cap.pending) {
        cap.pending = false;
        fgNote(false, '自动保存回放失败：取不到回放（可能房主已离开）');
      }
    }, 12000);
  }

  function tick() {
    if (!enabled()) { lastKey = ''; return; }
    var ph = document.getElementById('phase');
    if (!ph) return;
    var txt = ph.textContent || '';
    if (!/(获胜|勝利|승리|wins?)/i.test(txt)) { lastKey = ''; return; }
    var r = null;
    try { r = JSON.parse(sessionStorage.getItem('vg-room') || 'null'); } catch (e) {}
    if (!r || !r.peer) return;   /* 只处理联机对局 */
    var key = String(r.code || '') + '|' + txt;
    if (lastKey === key) return;
    lastKey = key;
    setTimeout(autoSave, 300);
  }
  setTimeout(function() { tick(); setInterval(tick, 500); }, 1000);
  } catch (e) { try { console.warn('[fg-replay]', e); } catch (_) {} }
})();
"""
# <<< NET_UI

# >>> ORIENT_UI
ORIENT_JS = r""";(function(){
  /* 屏幕方向选择：只装在安卓自更新版里（有 FanguardOrientation 桥）才显示；电脑版没有桥，这一行不出现。 */
  function mount(){
    var bridge=window.FanguardOrientation;
    if(!bridge||!bridge.get)return false;
    var menu=document.querySelector('.settings-menu');
    if(!menu)return false;
    if(document.getElementById('orientSelect'))return true;
    var label=document.createElement('label');
    label.className='orient-row';
    label.setAttribute('translate','no');
    label.appendChild(document.createTextNode('屏幕方向'));
    var sel=document.createElement('select');
    sel.id='orientSelect';
    sel.setAttribute('translate','no');
    [['portrait','竖屏'],['landscape','横屏'],['auto','自动旋转（测试项）']].forEach(function(p){
      var o=document.createElement('option');
      o.value=p[0];o.textContent=p[1];sel.appendChild(o);
    });
    label.appendChild(sel);
    var anchor=document.getElementById('openFeedback');
    if(anchor&&anchor.parentNode===menu){menu.insertBefore(label,anchor.nextSibling);}
    else{menu.insertBefore(label,menu.firstChild);}
    try{sel.value=String(bridge.get()||'portrait');}catch(e){}
    sel.addEventListener('change',function(){try{bridge.set(sel.value);}catch(e){}});
    return true;
  }
  if(!mount()){
    document.addEventListener('DOMContentLoaded',mount,{once:true});
    setTimeout(mount,300);setTimeout(mount,1200);setTimeout(mount,2500);
  }
})();
"""
# <<< ORIENT_UI

PORTRAIT_CENTER_JS = r"""
;(function(){
  var ff=window.matchMedia?window.matchMedia('(orientation:portrait)'):null;
  function center(){
    var b=document.body,m=document.getElementById('battle');
    if(!b||!m||!b.hasAttribute('data-mobile-fight')){if(b)b.style.paddingTop='';return;}
    /* 合并包：竖屏才做上下居中，横屏本来铺满，不能加留白 */
    if(window.innerWidth>=window.innerHeight){b.style.paddingTop='';return;}
    var z=parseFloat(document.documentElement.style.zoom||'1')||1;
    if(z>1.01){b.style.paddingTop='';return;}
    var h=m.getBoundingClientRect().height,vh=window.innerHeight||0;
    var pad=Math.max(0,Math.round((vh-h)/2));
    b.style.paddingTop=pad+'px';
    b.style.boxSizing='border-box';
  }
  document.addEventListener('DOMContentLoaded',center,{once:true});
  window.addEventListener('resize',center,{passive:true});
  window.addEventListener('orientationchange',function(){setTimeout(center,120);});
  try{new MutationObserver(center).observe(document.body,{attributes:true,attributeFilter:['data-mobile-fight','data-page','data-mobile-deck']});}catch(e){}
  setTimeout(center,400);setTimeout(center,1500);
})();
"""


def patch_portrait_center(s):
    """移动端战场是 1200px 宽的横版布局：竖屏时浏览器按屏宽缩放，内容只占上半屏，
    画面贴顶、下方一大片黑。这里把战场整体垂直居中；内容比屏幕高时 pad 归零（不裁切）。"""
    if 'portrait-center' in s:
        return s
    marker = '<script>'
    cnt = s.count(marker)
    if cnt != 1:
        raise SystemExit('PATCH FAILED [portrait-center]: script tag count %d' % cnt)
    return s.replace(marker, marker + '\n/* portrait-center */' + PORTRAIT_CENTER_JS, 1)


PINCH_ZOOM_JS = r"""
;(function(){
  var sc=1,base=1,d0=0,pinch=false,lastTap=0,host=document.documentElement;
  var raf=0,want=1,busy=false;
  function d(t){var dx=t[0].clientX-t[1].clientX,dy=t[0].clientY-t[1].clientY;return(Math.sqrt(dx*dx+dy*dy))||1;}
  function clamp(v){v=v<1?1:(v>3?3:v);return Math.round(v*50)/50;}
  /* 捏合过程中只做 transform 预览（合成层，不触发重排），松手才落到 zoom 并重排一次 */
  function paint(){
    raf=0;
    if(want===sc)return;
    sc=want;
    host.style.transformOrigin='0 0';
    host.style.transform=(sc===1?'':'scale('+sc+')');
  }
  function preview(v){
    want=clamp(v);
    if(!raf)raf=requestAnimationFrame(paint);
  }
  function commit(){
    if(raf){cancelAnimationFrame(raf);raf=0;}
    sc=want;
    host.style.transform='';
    host.style.zoom=(sc===1?'':sc);
    try{window.dispatchEvent(new Event('resize'));}catch(e){}
  }
  window.addEventListener('touchstart',function(e){
    if(e.touches.length===2){
      pinch=true;d0=d(e.touches);base=sc;want=sc;
      if(!busy){busy=true;document.body.style.transition='none';}
    }
  },{passive:true});
  window.addEventListener('touchmove',function(e){
    if(pinch&&e.touches.length===2){e.preventDefault();preview(base*(d(e.touches)/d0));}
  },{passive:false});
  window.addEventListener('touchend',function(e){
    if(e.touches.length<2){
      if(pinch){pinch=false;d0=0;commit();busy=false;document.body.style.transition='';}
    }
    if(e.touches.length===0){
      var now=Date.now();
      if(now-lastTap<280&&sc>1.01){want=1;commit();lastTap=0;return;}
      lastTap=now;
    }
  },{passive:true});
  window.addEventListener('touchcancel',function(){
    if(pinch){pinch=false;d0=0;commit();busy=false;document.body.style.transition='';}
  },{passive:true});
})();
"""


# >>> KO_FALLBACK
KO_FALLBACK_JS = r"""/* ko-fallback: 韩文兜底词表，用于引擎临时拼出来、词典里没有的句子 */
const KO_FALLBACK = [["[라이드 덱에서 페르소나 라이드를 가진 카드를 1장 공개]으로, 페르소나 소울 티켓을 1장 패에 추가한다.", "[从骑升卡组公开 1 张具备人格骑升的卡]，将 1 张人格灵魂券加入手牌。"], ["당신의 뱅가드가 페르소나 라이드를 갖고 있다면, 페르소나 소울 티켓을 1장 패에 추가합니다.", "若你的先导者具备人格骑升，将 1 张人格灵魂券加入手牌。"], ["세로열을 1개 선택하여 그 세로열에 있는 당신의 리어가드 전부를 스탠드시킵니다.", "选择 1 个纵列，将该纵列上你所有的后防者重置。"], ["‘덱 저장’을 누르면 대전에서 선택할 수 있습니다.", "点击「保存卡组」后即可在对战中选择。"], ["'덱 저장'을 누르면 대전에서 선택할 수 있습니다.", "点击「保存卡组」后即可在对战中选择。"], ["당신의 뱅가드가 페르소나 라이드를 갖고 있다면", "若你的先导者具备人格骑升"], ["페르소나 라이드를 가진 카드를 1장 공개", "公开 1 张具备人格骑升的卡"], ["대전에서 선택할 수 있습니다", "可在大战中选择"], ["세로열을 1개 선택하여", "选择 1 个纵列并"], ["페르소나 소울 티켓", "人格灵魂券"], ["페르소나 실드 티켓", "人格护盾券"], ["장을 선택했습니다.", "张，已导入。"], ["메인·라이드 카드를", "主卡组与骑升卡组的卡"], ["그 세로열에 있는", "该纵列上的"], ["가진 카드를 1장", "1 张"], ["장을 선택했습니다", "张，已导入"], ["페르소나 라이드", "人格骑升"], ["리어가드 전부를", "所有后防者"], ["패에 추가합니다", "加入手牌"], ["드롭에 놓습니다", "放入弃卡区"], ["당신의 뱅가드가", "若你的先导者"], ["당신의 뱅가드를", "你的先导者"], ["1장을 선택하여", "选择 1 张并"], ["뱅가드 전부를", "所有先导者"], ["스탠드시킵니다", "重置"], ["레스트시킵니다", "横置"], ["라이드 덱에서", "从骑升卡组"], ["데미지 존에서", "从伤害区"], ["바인드 존에서", "从封存区"], ["패에 추가한다", "加入手牌"], ["라이드를 가진", "具备骑升的"], ["라이드를 갖고", "具备骑升"], ["1개 선택하여", "选择 1 个并"], ["가져오기 완료", "导入完成"], ["드로우합니다", "抽卡"], ["바인드합니다", "封存"], ["라이드합니다", "骑升"], ["오더 존에서", "从指令区"], ["데미지 존에", "放到伤害区"], ["바인드 존에", "放到封存区"], ["할 수 있다", "可以"], ["1장 드로우", "抽 1 张卡"], ["공개]으로,", "公开]，"], ["카드를 1장", "1 张卡"], ["소울 티켓", "灵魂券"], ["실드 티켓", "护盾券"], ["추가합니다", "加入"], ["회복합니다", "恢复"], ["이동합니다", "移动"], ["제거합니다", "移除"], ["파괴합니다", "破坏"], ["셔플합니다", "洗切"], ["공개합니다", "公开"], ["지불합니다", "支付"], ["실행합니다", "执行"], ["선택합니다", "选择"], ["사용합니다", "使用"], ["라이드 덱", "骑升卡组"], ["덱 아래로", "放到卡组底"], ["덱 아래에", "放到卡组底"], ["오더 존에", "放到指令区"], ["이상이라면", "以上时"], ["스탠드시킬", "重置"], ["리어가드를", "后防者"], ["버립니다", "丢弃"], ["찾습니다", "寻找"], ["놓습니다", "放置"], ["얻습니다", "获得"], ["콜합니다", "呼唤"], ["드롭에서", "从弃卡区"], ["소울에서", "从灵魂"], ["서클에서", "从圆阵"], ["덱 위로", "放到卡组顶"], ["(R)에", "到 (R)"], ["(V)에", "到 (V)"], ["(G)에", "到 (G)"], ["R에 콜", "呼唤到 (R)"], ["G에 콜", "呼唤到 (G)"], ["1장까지", "至多 1 张"], ["2장까지", "至多 2 张"], ["3장까지", "至多 3 张"], ["이하라면", "以下时"], ["이번 턴", "本回合"], ["리어가드", "后防者"], ["인터셉트", "拦截"], ["크리티컬", "暴击"], ["그레이드", "等级"], ["드라이브", "驱动"], ["드롭으로", "放入弃卡区"], ["덱 저장", "保存卡组"], ["줍니다", "给予"], ["패에서", "从手牌"], ["덱에서", "从卡组"], ["소울에", "放到灵魂"], ["드롭에", "放到弃卡区"], ["1장을", "1 张"], ["이 턴", "这个回合"], ["그 턴", "那个回合"], ["당신의", "你的"], ["자신의", "自己的"], ["상대의", "对手的"], ["있다면", "若持有"], ["없다면", "若不持有"], ["뱅가드", "先导者"], ["가디언", "守护者"], ["데미지", "伤害"], ["트리거", "触发"], ["코스트", "费用"], ["드로우", "抽卡"], ["합니다", "。"], ["입니다", "。"], ["전부를", "所有"], ["라이드", "骑升"], ["메인 ", "主要 "], ["패로", "加入手牌"], ["패에", "到手牌"], ["1장", "1 张"], ["2장", "2 张"], ["3장", "3 张"], ["1개", "1 个"], ["1회", "1 次"], ["이상", "以上"], ["이하", "以下"], ["서로", "双方"], ["양쪽", "双方"], ["까지", "至"], ["부터", "起"], ["유닛", "单位"], ["서클", "圆阵"], ["소울", "灵魂"], ["드롭", "弃卡区"], ["파워", "力量"], ["실드", "护盾"], ["배틀", "战斗"], ["체크", "判定"], ["카드", "卡"], ["능력", "能力"], ["효과", "效果"], ["스킬", "技能"], ["목표", "目标"], ["위치", "位置"], ["전부", "全部"], ["모두", "全部"], ["당신", "你"], ["자신", "自己"], ["상대", "对手"], ["회복", "恢复"], ["추가", "加入"], ["공개", "公开"], ["선택", "选择"], ["사용", "使用"], ["발동", "发动"], ["한다", "。"], ["된다", "。"], ["주요", "主要"], ["패", "手牌"], ["덱", "卡组"], ["턴", "回合"], ["존", "区"], ["그", "该"], ["이", "此"], ["장", "张"], ["개", "个"]];
function koFallback(text) {
  const korean = s => (s.match(/[\uAC00-\uD7A3]/g) || []).length;
  const before = korean(text);
  if (!before) return null;
  let s = String(text == null ? '' : text);
  let hit = false;
  const HG = c => !!c && /[가-힣]/.test(c);
  /* 单字条目后面紧跟助词（을/를/이/가/은/는）时也算词尾：장+을、개+를 */
  const PART = /^[을를이가은는]$/;
  const tail = c => !HG(c) || PART.test(c);
  for (const p of KO_FALLBACK) {
    if (!p[0] || s.indexOf(p[0]) < 0) continue;
    if (p[0].length === 1) {
      /* 单字条目（이/그 等）必须按词边界匹配：无边界会把 라이드 里的 이 换成「此」 */
      let out = '', i = 0, any = false;
      while (i < s.length) {
        const at = s.indexOf(p[0], i);
        if (at < 0) { out += s.slice(i); break; }
        out += s.slice(i, at);
        if (HG(s.charAt(at - 1)) || !tail(s.charAt(at + 1))) { out += p[0]; }
        else { out += p[1]; any = true; }
        i = at + 1;
      }
      s = out;
      if (any) hit = true;
    } else {
      s = s.split(p[0]).join(p[1]);
      hit = true;
    }
  }
  if (!hit) return null;
  s = s
    .replace(/\uD569\uB2C8\uB2E4|\uC2B5\uB2C8\uB2E4|\uC785\uB2C8\uB2E4/g, '\u3002')
    .replace(/\uD55C\uB2E4|\uB41C\uB2E4|\uC774\uB2E4/g, '\u3002')
    .replace(/[\uC744\uB97C]/g, '')
    .replace(/[\uC774\uAC00](?=[\s\d\[\(\u300c\u300e,.!\u3002]|$)/g, '')
    .replace(/[\uC740\uB294](?=[\s\d\[\(\u300c\u300e,.!\u3002]|$)/g, '')
    .replace(/\uC758/g, '\u7684')
    .replace(/[\uC640\uACFC](?=\s)/g, '\u548C');
  if (korean(s) > 0) s = s.replace(/[\uAC00-\uD7A3]+/g, '');
  s = s
    .replace(/\s{2,}/g, ' ')
    .replace(/\u3002\s*\u3002+/g, '\u3002')
    .replace(/\u3002\s*\.+/g, '\u3002')
    .replace(/\.+\s*\u3002/g, '\u3002')
    .replace(/\.\s*$/, '\u3002')
    .replace(/\s+([\uFF0C\u3002\u3001])/g, '$1')
    .trim();
  if (!s) return null;
  if (korean(s) >= before) return null;
  return s;
}
"""
# <<< KO_FALLBACK


EXPORT_HOOK_JS = r"""
/* export-hook */
;(function(){
  try{
    var saver = window.FanguardSaver;
    if(!saver || !saver.saveFile) return;          /* 电脑浏览器里没有这个桥，保持原生下载 */
    var map = new Map();
    try{
      var origCreate = URL.createObjectURL;
      URL.createObjectURL = function(b){
        var u = origCreate.call(URL, b);
        try{ map.set(u, b); }catch(e){}
        return u;
      };
    }catch(e){}
    var orig = HTMLAnchorElement.prototype.click;
    HTMLAnchorElement.prototype.click = function(){
      try{
        var dl = this.getAttribute && this.getAttribute('download');
        var href = this.href || '';
        if(dl && /^blob:/i.test(href)){
          var blob = map.get(href);
          if(blob){
            var fr = new FileReader();
            fr.onload = function(){ try{ saver.saveFile(dl, String(fr.result)); }catch(e){} };
            fr.readAsDataURL(blob);
            return;                                 /* WebView 自带的 blob 下载无效，交给原生保存 */
          }
        }
      }catch(e){}
      return orig.apply(this, arguments);
    };
  }catch(e){}
})();
"""


def patch_network_settings(s):
    """设置里的「网络线路」：国内 STUN 自动探测 + 自建中转 + 关闭。电脑版同样可用。"""
    if '/* net-ui */' in s:
        return s
    cnt = s.count('<script>')
    if cnt != 1:
        raise SystemExit('PATCH FAILED [net-ui]: script tag count %d' % cnt)
    return s.replace('<script>', '<script>\n/* net-ui */' + NET_JS, 1)


def patch_orientation_setting(s):
    """安卓自更新版才有的「屏幕方向」下拉（竖屏 / 横屏 / 自动旋转·测试项）。
    靠 FanguardOrientation 桥工作；电脑版没有桥，脚本自己跳过，菜单里不会多出这一行。"""
    if '/* orient-ui */' in s:
        return s
    cnt = s.count('<script>')
    if cnt != 1:
        raise SystemExit('PATCH FAILED [orient-ui]: script tag count %d' % cnt)
    return s.replace('<script>', '<script>\n/* orient-ui */' + ORIENT_JS, 1)


def patch_export_hook(s):
    if '/* export-hook */' in s:
        return s
    cnt = s.count('<script>')
    if cnt != 1:
        raise SystemExit('PATCH FAILED [export-hook]: script tag count %d' % cnt)
    return s.replace('<script>', '<script>' + EXPORT_HOOK_JS, 1)


# >>> TRANSLATE_MEMO
TRANSLATE_MEMO_JS = r""";(function(){
  /* 翻译结果记忆化：棋盘每次重绘都会把同一批文本再翻一遍（1600+ 文本节点 × 每节点上百条正则），
     命中缓存后单次交互的主线程开销从两三百毫秒降到几毫秒。语言切换由 documentElement.lang 区分。 */
  try{
    var f=window.__fgTT||translateText;
    if(f.__fgmemo)return;
    var m=new Map(),cap=12000;
    var w=function(t,d){
      var key=(document.documentElement.lang||'')+'|#|'+(d||0)+'|#|'+t;
      var v=m.get(key);
      if(v!==undefined)return v;
      v=f(t,d);
      if(m.size>cap)m.clear();
      m.set(key,v);
      return v;
    };
    w.__fgmemo=true;
    window.__fgTT=w;
    translateText=w;
  }catch(e){}
})();"""
# <<< TRANSLATE_MEMO


def patch_ko_fallback(s):
    """引擎临时拼出来的韩文（效果处理弹窗里的能力句子等）：词典查不到时按词表兜底替换。"""
    if '/* ko-fallback */' in s:
        return s
    s = apply(s, 'function translateText(text,depth=0){',
              KO_FALLBACK_JS + TRANSLATE_MEMO_JS + 'function translateText(text,depth=0){', 'ko-fallback-insert')
    old = 'if(out===null)out=rough.length?rough.reduce((a,b)=>korean(b)<korean(a)?b:a):cardNames(text);'
    new = old + 'if(out&&HANGUL.test(out)){const kf=koFallback(out);if(kf!==null&&korean(kf)<korean(out))out=kf;}'
    return apply(s, old, new, 'ko-fallback-hook')


def patch_pinch_zoom(s):
    """手机上一指拖、双指缩放：放大看卡图与效果文（双击复位）。
    注意不能靠 viewport 的 user-scalable 打开系统缩放——那会让输入框聚焦时整页被放大不还原。"""
    if '/* pinch-zoom */' in s:
        return s
    marker = '<script>'
    cnt = s.count(marker)
    if cnt != 1:
        raise SystemExit('PATCH FAILED [pinch-zoom]: script tag count %d' % cnt)
    return s.replace(marker, marker + '\n/* pinch-zoom */' + PINCH_ZOOM_JS, 1)


# ===================== p69-port: 1.0.96 structural patch layer =====================
def _inj_top(s, code):
    marker = '<script type="module">'
    key = code[:80]
    if key and key in s:
        return s
    if s.count(marker) != 1:
        raise SystemExit('module script marker count %d' % s.count(marker))
    return s.replace(marker, marker + '\n' + code + '\n', 1)


def _step(name, fn, s):
    try:
        return fn(s)
    except SystemExit as e:
        print('  [SKIP] %s: %s' % (name, e))
        return s
    except Exception as e:
        print('  [SKIP] %s: %s: %s' % (name, type(e).__name__, e))
        return s


def _rep_opt(s, old, new, label, expect=None):
    n = s.count(old)
    if n == 0:
        print('  miss %s' % label)
        return s
    if expect is not None and n != expect:
        print('  %s: count %d (expected %d) -> replaced all' % (label, n, expect))
    return s.replace(old, new)


def _obj_end(s, open_idx):
    """open_idx points at '{'; return index of matching '}'."""
    depth = 0
    i = open_idx
    n = len(s)
    while i < n:
        ch = s[i]
        if ch == '"' or ch == "'":
            q = ch
            i += 1
            while i < n:
                if s[i] == '\\':
                    i += 2
                    continue
                if s[i] == q:
                    break
                i += 1
        elif ch == '{':
            depth += 1
        elif ch == '}':
            depth -= 1
            if depth == 0:
                return i
        i += 1
    raise SystemExit('unbalanced object')


def patch_script_hash(s):
    """Hash every inline script block (module + injected classic blocks)."""
    bodies = []
    for m in re.finditer(r'<script\b([^>]*)>(.*?)</script>', s, re.S):
        attrs, body = m.group(1), m.group(2)
        if not body.strip():
            continue
        if 'application/json' in attrs or 'application/ld+json' in attrs:
            continue
        bodies.append(body)
    if not bodies:
        raise SystemExit('inline script not found')
    hs = [base64.b64encode(hashlib.sha256(b.encode('utf-8')).digest()).decode() for b in bodies]
    src = "script-src " + " ".join(f"'sha256-{h}'" for h in hs) + ' https://static.cloudflareinsights.com;'
    old = re.search(r'script-src [^;]*;', s)
    if not old:
        raise SystemExit('script-src hash not found')
    print('  csp script hash: ' + ' '.join(hs))
    return s.replace(old.group(0), src, 1)


CARD_MARK96 = 'cards:[{"id":"'


def _cards96(s):
    i = s.find(CARD_MARK96)
    if i < 0:
        raise SystemExit('card db not found')
    start = s.find('[', i)
    cards, end = json.JSONDecoder().raw_decode(s[start:])
    return cards, start, start + end


def patch_i18n_js(s):
    s = apply(s, 'LANGUAGES=["ko","en","ja"]', 'LANGUAGES=["ko","en","ja","zh"]', 'languages')
    s = apply(s, 'exact12={en:new Map,ja:new Map}', 'exact12={en:new Map,ja:new Map,zh:new Map}', 'exact')
    s = apply(s, 'for(let[ko,en,ja]of TEXT2){', 'for(let[ko,en,ja,zh]of TEXT2){', 'loop')
    s = apply(s, 'if(!/\\{n?\\}/.test(ko)){exact12.en.set(ko,en),exact12.ja.set(ko,ja);continue}',
              'if(!/\\{n?\\}/.test(ko)){exact12.en.set(ko,en),exact12.ja.set(ko,ja),exact12.zh.set(ko,zh??en);continue}', 'exact-fill')
    s = apply(s, 'patterns.push({re:new RegExp(source),en,ja,weight:ko.replace(/\\{n?\\}/g,"").length})',
              'patterns.push({re:new RegExp(source),en,ja,zh:zh??en,weight:ko.replace(/\\{n?\\}/g,"").length})', 'patterns')
    s = apply(s, 'cache={en:new Map,ja:new Map}', 'cache={en:new Map,ja:new Map,zh:new Map}', 'cache')
    s = apply(s, 'nameOf=fn,cache.en.clear(),cache.ja.clear()', 'nameOf=fn,cache.en.clear(),cache.ja.clear(),cache.zh.clear()', 'cache-clear')
    i = s.find('function initialLanguage(){')
    if i < 0:
        raise SystemExit('initialLanguage not found')
    j = s.find('}function fill(', i)
    if j < 0:
        raise SystemExit('initialLanguage end not found')
    s = s[:i] + 'function initialLanguage(){return "zh"}' + s[j + 1:]
    s = apply(s, 'let hit=exact12[lang].get(text);if(hit!==void 0)return hit;',
              'let hit=exact12[lang].get(text);if(hit!==void 0)return hit;if(lang==="zh"){let en=exact12.en.get(text);if(en!==void 0)return en;}', 'zh-en-fallback')
    return s


def patch_card_metadata(s, labels):
    # nationLabels / orderLabels zh
    for decl, obj in (('nationLabels={', ZH_NATIONS), ('orderLabels={', ZH_ORDERS)):
        i = s.find(decl)
        if i < 0:
            raise SystemExit('%s not found' % decl)
        ob = i + len(decl) - 1
        oe = _obj_end(s, ob)
        block = obj.split(':', 1)[1] if obj.startswith('zh:') else obj
        s = s[:oe] + ',zh:' + block + s[oe:]
    start = s.find('function cardMetadata2(')
    if start < 0:
        raise SystemExit('cardMetadata2 not found')
    ob = s.find('{', start)
    oe = _obj_end(s, ob)
    body = ('function cardMetadata2(card2){let lang2=gameLanguage(),meta=card2?.cardMetadata,'
            'nation=(card2?.nations||[]).map(nationName).join("/"),'
            'race11=card2?.order?"":(lang2==="zh"?(split2(meta?.races?.zh).length?split2(meta?.races?.zh):split2(meta?.races?.en)):lang2==="ko"?card2?.racesKo||[]:split2(meta?.races?.[lang2])).join("/")||(card2?.racesKo||[]).join("/"),'
            'clan=lang2==="zh"?(meta?.clanNames?.zh||meta?.clanNames?.en||meta?.clan):lang2==="ja"?meta?.clan||card2?.group:meta?.clanNames?.[lang2]||meta?.clanNames?.ko||meta?.clan||card2?.group,'
            'kinds2=card2?.order?meta?.orderKinds||[]:[],'
            'kindNames2=lang2==="ja"?kinds2:lang2==="zh"?(meta?.orderKindNames?.zh||kinds2):meta?.orderKindNames?.[lang2]||meta?.orderKindNames?.ko||[],'
            'type=[meta?.cardType?.ja==="ノーマルユニット"?"":(lang2==="zh"?(meta?.cardType?.zh||""):meta?.cardType?.[lang2]||meta?.cardType?.ko)||(orderLabels[lang2]||orderLabels.en)[card2?.order],'
            '...kinds2.map((kind,i)=>kindNames2[i]||kind)].filter(Boolean).join("/");'
            'return[...new Set([nation,clan,type,race11].filter(Boolean))].join(" \\\\ ")}')
    return s[:start] + body + s[oe + 1:]


def patch_card_text_fallback(s):
    s = _rep_opt(s,
        'cardName=c=>c?.name?.[language]||c?.name?.ko||c?.name?.en||c?.name?.ja||c?.id||"?"',
        'cardName=c=>c?.name?.[language]||(language==="zh"?(c?.name?.en||c?.name?.ja):c?.name?.ko)||c?.name?.en||c?.name?.ja||c?.id||"?"',
        'card-name-fallback')
    s = _rep_opt(s,
        'let lang2=c.text[language]?language:["ko","en","ja"].find(l=>c.text[l])',
        'let lang2=c.text[language]?language:(language==="zh"?["ja","en","ko"]:["ko","en","ja"]).find(l=>c.text[l])',
        'text-fallback-1')
    s = _rep_opt(s,
        'let lang2=c.text?.[language2()]?language2():["ko","en","ja"].find(l=>c.text?.[l])',
        'let lang2=c.text?.[language2()]?language2():(language2()==="zh"?["ja","en","ko"]:["ko","en","ja"]).find(l=>c.text?.[l])',
        'text-fallback-2')
    old = '(c.text[language]||c.text.ko||c.text.en||c.text.ja||"")'
    new = '(c.text[language]||(language==="zh"?c.text.ja:c.text.ko)||c.text.en||c.text.ja||"")'
    if old in s:
        s = s.replace(old, new)
    else:
        print('  miss text-fallback-3')
    return s


def patch_lobby(s):
    return apply(s,
        'return(local||page?location2.origin+"/lobby":PUBLIC_LOBBY).replace(/^http/,"ws")',
        'return PUBLIC_LOBBY.replace(/^http/,"ws")', 'lobby')


def patch_ai_hook(s):
    anchor = 'async function action(a,auto18=!1){'
    return apply(s, anchor, AI_HOOK_JS + anchor, 'ai-hook')


def patch_decklog_ui(s):
    anchor = 'let service=await new BrowserService({cards:raw,version:__build.version,persistence,support}).load()'
    if s.count(anchor) != 1:
        raise SystemExit('decklog anchor count %d' % s.count(anchor))
    s = s.replace(anchor, '/* decklog */' + DECKLOG_JS + anchor, 1)
    return apply(s, 'deckLogFetch=deckLogBrowserFetch()',
                 'deckLogFetch=(window.fgDeckFetch||deckLogBrowserFetch())', 'decklog-fetcher')


def patch_stale_room(s):
    s = apply(s, 'if(room)throw Error("현재 방에서 나간 뒤 새 방을 만드세요.");',
              'if(room){try{await leaveRoom();}catch{}}room=null;if(room)throw Error("현재 방에서 나간 뒤 새 방을 만드세요.");',
              'room-guard-create')
    s = apply(s, 'if(room)throw Error("현재 방에서 나간 뒤 참가하세요.");',
              'if(room){try{await leaveRoom();}catch{}}room=null;if(room)throw Error("현재 방에서 나간 뒤 참가하세요.");',
              'room-guard-join')
    return s


def patch_zone_labels(s):
    i = s.find('zoneLabels={')
    if i < 0:
        raise SystemExit('zoneLabels not found')
    ob = i + len('zoneLabels=')
    oe = _obj_end(s, ob)
    body = s[ob + 1:oe]
    pairs = re.findall(r'(?:"([^"]+)"|\'([^\']+)\'|([A-Za-z_$][\w$]*))\s*:\s*(?:"([^"]*)"|\'([^\']*)\')', body)
    if len(pairs) < 20:
        raise SystemExit('zoneLabels parsed %d' % len(pairs))
    out = []
    for q1, q2, bare, v1, v2 in pairs:
        key = q1 or q2 or bare
        val = v1 if v1 != '' else v2
        if val is None:
            val = v1
        out.append(json.dumps(key, ensure_ascii=False) + ':' + json.dumps(ZONE_KO_ZH.get(key, val), ensure_ascii=False))
    return s[:ob] + '{' + ','.join(out) + '}' + s[oe + 1:]


def patch_misc_ui(s):
    pairs = [
        ('· KO / EN / JA ·', '· KO / EN / JA / ZH ·'),
        ('<small>GRADE</small>', '<small>等级</small>'),
        ('<small>POWER</small>', '<small>力量</small>'),
        ('<small>SHIELD</small>', '<small>护盾</small>'),
        ('<span>GRADE <b>', '<span>等级 <b>'),
        ('<span>POWER <b>', '<span>力量 <b>'),
        ('<span>SHIELD <b>', '<span>护盾 <b>'),
        ("'GRADE '+g", "'等级 '+g"),
        ('<span class="eyebrow">FIGHT LOG</span>', '<span class="eyebrow">对战记录</span>'),
        ('matchAll(SKILL[lang])', 'matchAll(SKILL[lang]||SKILL.en)'),
        ('<span>사용량: <strong', '<span>使用量：<strong'),
    ]
    for a, b in pairs:
        s = _rep_opt(s, a, b, a[:24])
    return s


def patch_board(s):
    m = re.search(r'zoneJp=\{([^{}]*)\}', s)
    if m:
        zmap = {'crest': '纹章区', 'orderZone': '指令区', 'damage': '伤害区', 'checkZone': '触发区',
                'deck': '卡组区', 'ride': '骑升卡组', 'drop': '弃卡区', 'removed': '封存区'}
        pairs = re.findall(r'([A-Za-z_$][\w$]*)\s*:\s*"([^"]*)"', m.group(1))
        if pairs:
            out = []
            for k, v in pairs:
                out.append(json.dumps(k) + ':' + json.dumps(zmap.get(k, v), ensure_ascii=False))
            s = s[:m.start()] + 'zoneJp={' + ','.join(out) + '}' + s[m.end():]
    m = re.search(r'zoneEn=\{([^{}]*)\}', s)
    if m:
        emap = {'crest': '纹章', 'orderZone': '指令', 'damage': '伤害', 'checkZone': '触发',
                'deck': '卡组', 'ride': '骑升卡组', 'drop': '弃卡', 'removed': '封存'}
        pairs = re.findall(r'([A-Za-z_$][\w$]*)\s*:\s*"([^"]*)"', m.group(1))
        if pairs:
            out = []
            for k, v in pairs:
                out.append(json.dumps(k) + ':' + json.dumps(emap.get(k, v), ensure_ascii=False))
            s = s[:m.start()] + 'zoneEn={' + ','.join(out) + '}' + s[m.end():]
    pairs = [
        ('>HAND <b>', '>手牌 <b>'),
        ('<span>SOUL</span>', '<span>灵魂</span>'),
        ('<span class="chip">ORDER</span>', '<span class="chip">指令</span>'),
        ('TURN @D@{state.turn}', '回合 @D@{state.turn}'),
        ('PLAYER @D@{seat+1}', '玩家 @D@{seat+1}'),
        ('PLAYER @D@{state.winner+1} WIN', '玩家 @D@{state.winner+1} 获胜'),
        ('>DECK BUILD<', '>卡组构筑<'),
        ('>DECK IMPORT<', '>导入卡组<'),
        ('>PARALYSIS</span>', '>麻痹</span>'),
        ('>REST</span>', '>横置</span>'),
        ('>COLLAB</span>', '>联动</span>'),
        ('<span>HEART</span>', '<span>魂</span>'),
        ('<em>ENERGY</em>', '<em>能量</em>'),
        ('>RIDE</button>', '>骑升</button>'),
        ('>GUARD OK</button>', '>确定防御</button>'),
        ('>REPLAY</b>', '>回放</b>'),
        ('>CLICK</span>', '>点击</span>'),
        ('>BROWSER FIGHT</span>', '>浏览器对战</span>'),
        ('♪ SFX ON', '♪ 音效 开'),
        ('♪ SFX OFF', '♪ 音效 关'),
        ('<span class="format-tag">STANDARD</span>', '<span class="format-tag">D 标准</span>'),
        ('<small>STANDARD</small>', '<small>D 标准</small>'),
    ]
    for a, b in pairs:
        a = a.replace('@D@', chr(36))
        b = b.replace('@D@', chr(36))
        s = _rep_opt(s, a, b, a[:24])
    return s


def patch_network_settings(s):
    return _inj_top(s, NET_JS)


def patch_orientation_setting(s):
    return _inj_top(s, ORIENT_JS)


def patch_export_hook(s):
    return _inj_top(s, EXPORT_HOOK_JS)


def patch_pinch_zoom(s):
    return _inj_top(s, PINCH_ZOOM_JS)


def patch_popover(s):
    return _inj_top(s, POPOVER_SHIM)


def patch_heartbeat(s):
    return _inj_top(s, HEARTBEAT)


def patch_zoom(s):
    s = apply(s, '<meta name="viewport" content="width=device-width, initial-scale=1">',
              '<meta name="viewport" content="width=device-width, initial-scale=1, user-scalable=no">', 'viewport-meta')
    s = _rep_opt(s, ':"width=device-width, initial-scale=1";viewport.content',
                 ':"width=device-width, initial-scale=1, user-scalable=no";viewport.content', 'viewport-js')
    return s


def patch_local_api(s):
    s = _rep_opt(s, 'async function deckRequest(path,data){let r=await fetch(path,',
                 'async function deckRequest(path,data){let r=await fetch(location.origin+path,', 'deck-request-origin')
    s = _rep_opt(s, 'new EventSource("/alive")', 'new EventSource(location.origin+"/alive")', 'alive-origin')
    return s


def patch_tracker(s):
    if 'FGC-TRACKER' in s:
        return s
    cards, _, _ = _cards96(s)
    trig = {}
    for c in cards:
        cid, t = c.get('id'), c.get('trigger')
        if cid and t in (1, 2, 4, 5, 6):
            trig[cid] = t
    jscode = TRIG_JS.replace('__TRIG__', json.dumps(trig, separators=(',', ':')))
    block = ('<!--FGC-TRACKER--><style id="fgct-style">' + TRIG_CSS + '</style>'
             + TRIG_HTML + jscode + '<!--/FGC-TRACKER-->')
    m = re.search(r'function note\((\w+),(\w+)\)\{', s)
    if m:
        s = s[:m.end()] + ('try{window.__FGC_S=%s}catch(e){}' % m.group(1)) + s[m.end():]
    else:
        print('  warn: note() hook anchor not found')
    i = s.rfind('</body>')
    if i < 0:
        raise SystemExit('body end not found')
    print('  trig cards %d' % len(trig))
    return s[:i] + block + s[i:]


def realign_dict(s, zh_names, zh_text):
    path = os.path.join(HERE, 'zh_idja.json')
    if not os.path.exists(path):
        print('  realign: zh_idja.json absent, skip')
        return zh_names, zh_text, 0
    with open(path, encoding='utf-8') as f:
        prev = json.load(f)
    ja2n, ja2t = {}, {}
    for cid, k in prev.items():
        if not k:
            continue
        if cid in zh_names:
            ja2n.setdefault(k, set()).add(zh_names[cid])
        if cid in zh_text:
            ja2t.setdefault(k, set()).add(zh_text[cid])
    names = dict(zh_names)
    texts = dict(zh_text)
    moved = 0
    cards, _, _ = _cards96(s)
    for c in cards:
        cid = c.get('id')
        ja = ((c.get('name') or {}).get('ja') or '').strip()
        oja = prev.get(cid)
        if not ja or not oja or oja == ja:
            continue
        vs = ja2n.get(ja)
        if vs and len(vs) == 1:
            names[cid] = next(iter(vs))
            ts = ja2t.get(ja)
            if ts and len(ts) == 1:
                texts[cid] = next(iter(ts))
            moved += 1
        else:
            print('  realign: ambiguous id %s (%s -> %s), kept as is' % (cid, oja, ja))
    if moved:
        print('  realign: %d card(s) re-mapped by ja name' % moved)
    return names, texts, moved


def save_idja(s):
    cards, _, _ = _cards96(s)
    idja = {}
    for c in cards:
        idja[c.get('id')] = ((c.get('name') or {}).get('ja') or '').strip()
    with open(os.path.join(HERE, 'zh_idja.json'), 'w', encoding='utf-8') as f:
        json.dump(idja, f, ensure_ascii=False, separators=(',', ':'))
    print('  id-ja map written: %d cards' % len(idja))


def patch_card_db(s, zh_names, zh_text, zh_labels):
    cards, start, end = _cards96(s)
    races_zh = zh_labels.get('races', {})
    clans_zh = zh_labels.get('clans', {})
    kinds_zh = zh_labels.get('kinds', {})
    types_zh = zh_labels.get('types', {})
    n_names = n_text = n_meta = 0
    unknown_races = set()
    for c in cards:
        cid = c.get('id')
        nm = zh_names.get(cid)
        if nm:
            c.setdefault('name', {})['zh'] = nm
            n_names += 1
        tx = zh_text.get(cid)
        if tx:
            c.setdefault('text', {})['zh'] = tx
            n_text += 1
        dual = c.get('dualis')
        if isinstance(dual, dict):
            nm2 = zh_names.get(cid + '#order')
            if nm2:
                dual.setdefault('name', {})['zh'] = nm2
                n_names += 1
            tx2 = zh_text.get(cid + '#order')
            if tx2:
                dual.setdefault('text', {})['zh'] = tx2
                n_text += 1
        meta = c.get('cardMetadata')
        if not isinstance(meta, dict):
            continue
        touched = False
        races = meta.get('races')
        if isinstance(races, dict) and races.get('ja'):
            parts, hit = [], False
            for tok in [x.strip() for x in str(races['ja']).split('/')]:
                zh = races_zh.get(tok)
                if zh:
                    hit = True
                elif tok and tok != '-':
                    unknown_races.add(tok)
                parts.append(zh or tok)
            if hit:
                races['zh'] = '/'.join(parts)
                touched = True
        clan_ja = meta.get('clan')
        if isinstance(meta.get('clanNames'), dict) and clan_ja in clans_zh:
            meta['clanNames']['zh'] = clans_zh[clan_ja]
            touched = True
        kinds = meta.get('orderKinds')
        names = meta.get('orderKindNames')
        if isinstance(kinds, list) and isinstance(names, dict):
            zh_list = [kinds_zh.get(k) for k in kinds]
            if all(zh_list):
                names['zh'] = zh_list
                touched = True
        ctype = meta.get('cardType')
        if isinstance(ctype, dict) and ctype.get('ja') in types_zh:
            ctype['zh'] = types_zh[ctype['ja']]
            touched = True
        if touched:
            n_meta += 1
    body = json.dumps(cards, ensure_ascii=False, separators=(',', ':'))
    print('  card db: %d cards, names zh=%d, text zh=%d, metadata zh=%d' % (len(cards), n_names, n_text, n_meta))
    if unknown_races:
        print('  races without Chinese (%d): %s' % (len(unknown_races), sorted(unknown_races)[:12]))
    return s[:start] + body + s[end:]



def patch_name_sources(s):
    """把引擎里所有「卡名判定 / 过滤」统一锁到日文原名，日文缺失时退回韩文、再退英文；
    简体中文只参与显示，绝不参与匹配。"""
    s = apply(s, 'let n=nz(d.name.ja),', 'let n=nz(d.name?.ja||d.name?.ko||d.name?.en),', 'names2-body', 'min1')
    s = apply(s, '[d.name.ja,...d.aliases||[]]', '[d.name?.ja||d.name?.ko||d.name?.en,...d.aliases||[]]', 'names6-arr', 'opt')
    s = apply(s, '[x.name.ja,...x.aliases||[]', '[x.name?.ja||x.name?.ko||x.name?.en,...x.aliases||[]', 'names6-x', 'opt')
    s = apply(s, 'var cardNames=(d,u)=>[d.name.ja,', 'var cardNames=(d,u)=>[d.name?.ja||d.name?.ko||d.name?.en,', 'cardNames', 'min1')
    s = apply(s, '(a?.nameIdentity||a?.name?.ja||a?.name?.en)', '(a?.nameIdentity||a?.name?.ja||a?.name?.ko||a?.name?.en)', 'same-name-a', 'min1')
    s = apply(s, '(b?.nameIdentity||b?.name?.ja||b?.name?.en)', '(b?.nameIdentity||b?.name?.ja||b?.name?.ko||b?.name?.en)', 'same-name-b', 'min1')
    s = apply(s, 'identity=c=>c?.nameIdentity||c?.name?.ja||c?.name?.en||c?.name?.ko||c?.id', 'identity=c=>c?.nameIdentity||c?.name?.ja||c?.name?.ko||c?.name?.en||c?.id', 'identity', 'min1')
    return s

def main():
    zh_ui = load('zh_ui.json')
    zh_names = load('zh_names.json')
    zh_text = load('zh_text.json')
    zh_labels = load('zh_labels.json')
    zh_extra = load('zh_extra.json')
    with open(SRC, encoding='utf-8') as f:
        s = f.read()
    print('patching index.html ...')
    s = patch_csp(s)
    s = apply(s, '<meta name="viewport" content="width=device-width, initial-scale=1">',
              '<meta name="viewport" content="width=device-width, initial-scale=1"><base href="%s/">' % ORIGIN, 'base')
    s = _step('zoom', patch_zoom, s)
    s = _step('popover', patch_popover, s)
    s = _step('network', patch_network_settings, s)
    s = _step('orient', patch_orientation_setting, s)
    s = _step('export', patch_export_hook, s)
    s = _step('pinch', patch_pinch_zoom, s)
    s = _step('local-api', patch_local_api, s)
    s = apply(s, '<option value="ja">日本語</option></select>',
              '<option value="ja">日本語</option><option value="zh">简体中文</option></select>', 'menu')
    s = _step('i18n', patch_i18n_js, s)
    s = _step('ai-hook', patch_ai_hook, s)
    s = _step('decklog', patch_decklog_ui, s)
    s = _step('card-meta', lambda x: patch_card_metadata(x, zh_labels), s)
    s = _step('lobby', patch_lobby, s)
    s = _step('stale-room', patch_stale_room, s)
    s = _step('text-fallback', patch_card_text_fallback, s)
    s = _step('act-tag', patch_act_tag, s)
    s = _step('kw', patch_kw_labels, s)
    s = _step('deck-labels', patch_deck_labels, s)
    s = _step('misc-ui', patch_misc_ui, s)
    s = _step('zone-labels', patch_zone_labels, s)
    s = _step('board', patch_board, s)
    try:
        zh_names, zh_text, _moved = realign_dict(s, zh_names, zh_text)
    except Exception as e:
        print('  [SKIP] realign: %s' % e)
    s = patch_card_db(s, zh_names, zh_text, zh_labels)
    save_idja(s)
    s = _step('text-table', lambda x: patch_text_table(x, zh_ui, zh_extra), s)
    s = _step('heartbeat', patch_heartbeat, s)
    s = _step('tracker', patch_tracker, s)
    s = _step('name-sources', patch_name_sources, s)
    s = _step('ext', patch_ext, s)
    s = patch_script_hash(s)
    os.makedirs(DIST, exist_ok=True)
    out = os.path.join(DIST, 'index.html')
    with open(out, 'w', encoding='utf-8', newline='') as f:
        f.write(s)
    print('wrote %s %d chars' % (out, len(s)))


if __name__ == '__main__':
    main()
