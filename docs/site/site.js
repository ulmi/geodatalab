/* geodatalab docs: small plugins, no dependencies */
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

  // Latest version, stars and forks next to the GitHub logo. Asked from GitHub once per visit;
  // offline or over GitHub's limit, the box just keeps the repo's name.
  var ICON = {
    version: 'M1 7.775V2.75C1 1.784 1.784 1 2.75 1h5.025c.464 0 .91.184 1.238.513l6.25 6.25a1.75 1.75 0 0 1 0 2.474l-5.026 5.026a1.75 1.75 0 0 1-2.474 0l-6.25-6.25A1.752 1.752 0 0 1 1 7.775ZM6 5a1 1 0 1 0 0 2 1 1 0 0 0 0-2Z',
    stars: 'M8 .25a.75.75 0 0 1 .673.418l1.882 3.815 4.21.612a.75.75 0 0 1 .416 1.279l-3.046 2.97.719 4.192a.751.751 0 0 1-1.088.791L8 12.347l-3.766 1.98a.75.75 0 0 1-1.088-.79l.72-4.194L.818 6.374a.75.75 0 0 1 .416-1.28l4.21-.611L7.327.668A.75.75 0 0 1 8 .25Z',
    forks: 'M5 5.372v.878c0 .414.336.75.75.75h4.5a.75.75 0 0 0 .75-.75v-.878a2.25 2.25 0 1 1 1.5 0v.878a2.25 2.25 0 0 1-2.25 2.25h-1.5v2.128a2.251 2.251 0 1 1-1.5 0V8.5h-1.5A2.25 2.25 0 0 1 3.5 6.25v-.878a2.25 2.25 0 1 1 1.5 0Z'
  };
  function facts(f) {
    var box = document.querySelector('.gh-facts'); if (!box) return;
    ['version', 'stars', 'forks'].forEach(function (k) {
      if (f[k] === undefined) return;
      var s = document.createElement('span');
      s.title = k === 'version' ? 'Latest release' : k;
      s.innerHTML = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="' + ICON[k] + '"/></svg>';
      s.appendChild(document.createTextNode(f[k]));
      box.appendChild(s);
    });
  }
  function github() {
    var saved = null, api = 'https://api.github.com/repos/ulmi/geodatalab';
    try { saved = JSON.parse(sessionStorage.getItem('gh-facts')); } catch (e) { /* no storage: ask again */ }
    if (saved) return facts(saved);
    function get(url) { return fetch(url).then(function (r) { return r.ok ? r.json() : {}; }).catch(function () { return {}; }); }
    Promise.all([get(api), get(api + '/releases/latest')]).then(function (r) {
      var f = { version: r[1].tag_name, stars: r[0].stargazers_count, forks: r[0].forks_count };
      facts(f);
      if (f.version !== undefined && f.stars !== undefined) {
        try { sessionStorage.setItem('gh-facts', JSON.stringify(f)); } catch (e) { /* fine */ }
      }
    });
  }
  github();

  window.$docsify.plugins = [].concat(window.$docsify.plugins || [], function (hook) {
    hook.doneEach(function (vm) {
      var r = (window.location.hash || '#/').replace(/\?.*/, '');
      document.body.classList.toggle('home', r === '#/' || r === '#/README');
      films(); toc(); setTimeout(groups, 0);
    });
  });
})();
