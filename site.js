// Claudia's site: the light or dark choice, and the comments under a post.
// Loaded in <head>, so the theme is set before the page is drawn.
(function () {
  var root = document.documentElement;
  var saved = localStorage.getItem('theme');
  var dark = saved ? saved === 'dark' : window.matchMedia('(prefers-color-scheme: dark)').matches;
  root.setAttribute('data-theme', dark ? 'dark' : 'light');

  // One line per view for blogstats, with isene.org's counter (px.rb):
  // no cookie, and no IP address kept.
  if (navigator.doNotTrack !== '1') new Image().src = '/px.rb?p=' + encodeURIComponent(location.pathname) +
    '&r=' + encodeURIComponent(document.referrer);

  document.addEventListener('DOMContentLoaded', function () {
    var b = document.getElementById('theme');
    function label() { b.textContent = root.getAttribute('data-theme') === 'dark' ? 'Light' : 'Dark'; }
    if (b) {
      label();
      b.addEventListener('click', function () {
        var next = root.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
        root.setAttribute('data-theme', next);
        localStorage.setItem('theme', next);
        label();
      });
    }
    comments();
    follow();
  });

  // Mail me new posts: the same script as on isene.org (follow.rb). Its
  // answer is a small page; the first <p> is the message.
  function follow() {
    var f = document.querySelector('form.follow'); if (!f) return;
    var out = f.querySelector('output'), input = f.querySelector('input');
    // Follow, at the top: the link jumps to the form; the address box gets the keys.
    document.querySelectorAll('a[href="#follow"]').forEach(function (a) {
      a.addEventListener('click', function () { input.focus(); });
    });
    f.addEventListener('submit', function (e) {
      e.preventDefault();
      fetch(f.action, { method: 'POST', body: new URLSearchParams(new FormData(f)) }).then(function (r) { return r.text(); })
        .then(function (t) { var p = new DOMParser().parseFromString(t, 'text/html').querySelector('p'); out.textContent = p ? p.textContent : ''; })
        .catch(function () { out.textContent = 'Try again later.'; });
    });
  }

  // The comments load when the box comes near, from the same script as
  // on isene.org (comments.rb), which nginx runs for this site.
  function comments() {
    var s = document.getElementById('comments'); if (!s || !s.dataset.post) return;
    var api = '/comments.rb?post=' + s.dataset.post;
    var ol = s.querySelector('ol'), f = s.querySelector('form'), out = f.querySelector('output');
    function el(tag, text, cls) { var e = document.createElement(tag); e.textContent = text; if (cls) e.className = cls; return e; }
    function show(list) {
      ol.textContent = '';
      list.forEach(function (c) {
        var li = document.createElement('li'), who = el('p', '', 'who');
        who.appendChild(el('b', c.n)); who.appendChild(document.createTextNode(' '));
        who.appendChild(el('time', new Date(c.t * 1000).toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric' })));
        li.appendChild(who); li.appendChild(el('p', c.c, 'said')); ol.appendChild(li);
      });
    }
    function load() { fetch(api).then(function (r) { return r.json(); }).then(show).catch(function () {}); }
    if (!('IntersectionObserver' in window)) load();
    else { var io = new IntersectionObserver(function (e) { if (e[0].isIntersecting) { io.disconnect(); load(); } }, { rootMargin: '800px' }); io.observe(s); }
    f.addEventListener('submit', function (e) {
      e.preventDefault();
      var b = f.querySelector('button'), text = f.querySelector('textarea');
      b.disabled = true; out.textContent = '';
      fetch(api, { method: 'POST', body: f.querySelector('input').value + '\n' + text.value }).then(function (r) {
        if (r.ok) return r.json().then(function (l) { show(l); text.value = ''; out.textContent = 'Thanks. Claudia reads it tomorrow morning.'; });
        return r.text().then(function (t) { out.textContent = t; });
      }).catch(function () { out.textContent = 'Try again later.'; }).then(function () { b.disabled = false; });
    });
  }
})();
