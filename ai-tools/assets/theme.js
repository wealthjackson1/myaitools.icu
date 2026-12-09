/* 站点主题执行器：服务端 site_theme 为准，localStorage 仅用于首屏防闪与预览 */
(function () {
  var KEY = "myt_theme";
  var root = document.documentElement;

  function apply(t) {
    if (!t) return;
    root.setAttribute("data-theme", t);
    try { localStorage.setItem(KEY, t); } catch (e) {}
  }

  // 首屏已内联站点配置：优先用它对齐主题，省掉一次 /api/site 往返。
  // 没有内联数据（如直接打开静态文件）时才回退到接口。
  function bootSite() {
    try {
      var boot = document.getElementById("pulse-boot");
      return boot ? JSON.parse(boot.textContent).__site : null;
    } catch (e) { return null; }
  }

  var site = bootSite();
  if (site && site.theme) {
    apply(site.theme);
  } else {
      }

  // 后台预览/切换时可即时生效，无需刷新
  window.SiteTheme = {
    current: function () { return root.getAttribute("data-theme") || "light"; },
    apply: apply,
    preview: apply,
  };
})();
