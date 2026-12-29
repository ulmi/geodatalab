/* geodatalab docs: two small plugins, no dependencies */
(function () {
  // Right-hand "On this page", with the current section lit
  var spy;
  function toc() {
    var old = document.querySelector('.page-toc'); if (old) old.remove();
    if (spy) spy.disconnect();
    var hs = [].slice.call(document.querySelectorAll('.markdown-section h2, .markdown-section h3'))
      .filter(function (h) { return h.id && !h.closest('.docsify-tabs'); });
    document.body.classList.toggle('has-toc', hs.length > 1);
    if (hs.length < 2) return;
    var nav = document.createElement('nav'); nav.className = 'page-toc';
    nav.innerHTML = '<div class="t">On this page</div>';
    var links = {};
    hs.forEach(function (h) {
      var a = document.createElement('a'), src = h.querySelector('a');
      a.href = src ? src.getAttribute('href') : '#'; a.textContent = h.textContent;
      a.className = h.tagName.toLowerCase(); nav.appendChild(a); links[h.id] = a;
    });
    document.body.appendChild(nav);
    spy = new IntersectionObserver(function (es) {
      es.forEach(function (e) {
        if (e.isIntersecting) { nav.querySelectorAll('a.on').forEach(function (x) { x.classList.remove('on'); }); links[e.target.id].classList.add('on'); }
      });
    }, { rootMargin: '0px 0px -70% 0px' });
    hs.forEach(function (h) { spy.observe(h); });
  }

  // Release notes: show the film name in DotMatrix: ## v0.6 "Strange Brew" (date)
  function films() {
    document.querySelectorAll('.markdown-section h2').forEach(function (h) {
      var a = h.querySelector('a') || h;
      a.innerHTML = a.innerHTML.replace(/(&quot;|"|“)([^"”&]+)(&quot;|"|”)/, '<span class="film">“$2”</span>');
    });
  }

  // Sidebar as an accordion: one group open at a time. Changing page opens the page's group
  // (found from the URL: docsify marks the active link only after this runs); opening a group
  // by its title folds the others.
  function route(h) { return decodeURI((h || '').replace(/^#/, '').replace(/\?.*/, '').replace(/\.md$/, '').replace(/\/README$/, '/')) || '/'; }
  function only(open) {
    document.querySelectorAll('.sidebar-nav > ul > li').forEach(function (li) {
      var shut = li !== open;
      li.classList.toggle('collapse', shut);
      var t = li.querySelector(':scope > .group-toggle');
      if (t) t.setAttribute('aria-expanded', String(!shut));
    });
  }
  function groups() {
    var here = route(location.hash), mine = null;
    document.querySelectorAll('.sidebar-nav > ul > li').forEach(function (li) {
      li.querySelectorAll('a[href]').forEach(function (a) { if (route(a.getAttribute('href')) === here) mine = li; });
    });
    if (mine) only(mine);
  }
  document.addEventListener('click', function (e) {
    var t = e.target.closest && e.target.closest('.sidebar-nav .group-toggle');
    if (!t) return;
    setTimeout(function () {             // after docsify's own toggle
      var li = t.closest('li');
      if (li && !li.classList.contains('collapse')) only(li);
    }, 0);
  });

  window.$docsify.plugins = [].concat(window.$docsify.plugins || [], function (hook) {
    hook.doneEach(function (vm) {
      var r = (window.location.hash || '#/').replace(/\?.*/, '');
      document.body.classList.toggle('home', r === '#/' || r === '#/README');
      films(); toc(); setTimeout(groups, 0);
    });
  });
})();
