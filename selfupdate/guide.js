/* FG-GUIDE（云端引导脚本，p82 起随 cn/guide.js 下发）
 * 由 APK 内置的 assets/index.html 加载页拉取执行；改这里只需重传 COS，
 * 不用重打 APK。运行环境契约：
 *   - self.__VGPATCH(rawHtml, data) 已由 /patch.js 提供（云端或内置）
 *   - self.VGSite.save(html) / self.VGSite.giveUp()
 *   - 加载页传入 UI = { set(text, sub), fail(message), showImport(), fallbackPatch() }
 */
self.__FG_GUIDE_RUN = async function (UI) {
  var set = UI.set;

  async function patchOnce(raw, data) {
    try {
      return await self.__VGPATCH(raw, data);
    } catch (e1) {
      // 云端补丁器跑挂了 → 换回 APK 内置的 patch.js 再试一次（raw 还在）
      if (UI.fallbackPatch) await UI.fallbackPatch();
      return await self.__VGPATCH(raw, data);
    }
  }

  try {
    var rawRes = await fetch('/__raw', { cache: 'no-store' });
    if (!rawRes.ok) {
      var detail = '';
      try { detail = (await rawRes.text() || '').slice(0, 120); } catch (e) { }
      throw new Error('下载官方页面失败（HTTP ' + rawRes.status + (detail ? '：' + detail : '') + '）');
    }
    var raw = await rawRes.text();
    if (raw.length < 5000000) throw new Error('下载不完整，请检查网络后重试');

    // 拿到的是别人已经汉化好的页面（带注入标记）：直接当成品存下来，别再打一遍补丁，
    // 否则 CSP / viewport / base 这些锚点已经被改过，必然 PATCH FAILED。
    if (raw.indexOf('<!--FGC-TRACKER-->') >= 0 || raw.indexOf('id="fgct-js"') >= 0) {
      set('正在写入…', '检测到已汉化的页面，直接使用');
      var done = (self.VGSite && self.VGSite.save(raw)) || 'ERR:bridge missing';
      if (done !== 'ok') throw new Error(done);
      location.replace('/index.html?v=' + Date.now());
      return;
    }

    set('正在读取中文数据…', '');
    var names = ['ui', 'extra', 'names', 'text', 'labels'];
    var data = {};
    for (var i = 0; i < names.length; i++) {
      var r = await fetch('/zh/zh_' + names[i] + '.json', { cache: 'no-store' });
      if (!r.ok) throw new Error('读取 zh_' + names[i] + '.json 失败');
      data[names[i]] = await r.json();
    }

    set('正在汉化…', '首次启动会慢一些，请勿关闭');
    var out = await patchOnce(raw, data);
    raw = null; data = null; // 让引擎尽快回收这 20MB 原始页

    set('正在写入…', '');
    var ok = (self.VGSite && self.VGSite.save(out.html)) || 'ERR:bridge missing';
    if (ok !== 'ok') throw new Error(ok);
    location.replace('/index.html?v=' + Date.now());
  } catch (e) {
    UI.fail((e && e.message) || String(e));
  }
};
