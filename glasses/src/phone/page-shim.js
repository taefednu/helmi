/* global window, Response, Headers, FormData */
// Скрипт внутри iframe страницы /m, до её скриптов (shim.ts: SHIM_SCRIPT, через ?raw).
// Относительный fetch идёт через плагин (с токеном), клики по ссылкам и отправка форм — навигация
// плагина, window.helmi — для go/reload/open. Говорит с плагином только через parent.postMessage.
;(function (w) {
  var p = w.parent,
    seq = 0,
    wait = {},
    native = w.fetch.bind(w)
  var post = function (m) {
    p.postMessage(m, '*')
  }
  w.addEventListener('message', function (e) {
    var d = e.data,
      h = d && d.helmi === 'res' && wait[d.id]
    if (e.source !== p || !h) return
    wait[d.id] = undefined
    if (d.error) h.rej(new TypeError('Failed to fetch'))
    else
      h.res(
        new Response(d.body && d.body.byteLength ? d.body : null, {
          status: d.status,
          statusText: d.statusText,
          headers: d.headers,
        }),
      )
  })
  w.fetch = function (input, init) {
    if (typeof input !== 'string' || input.charAt(0) !== '/') return native(input, init)
    init = init || {}
    var b = init.body
    return new Promise(function (res, rej) {
      wait[++seq] = { res: res, rej: rej }
      post({
        helmi: 'fetch',
        id: seq,
        url: input,
        init: {
          method: init.method,
          headers: Array.from(new Headers(init.headers).entries()),
          body: b instanceof FormData ? { form: Array.from(b.entries()) } : b,
        },
      })
    })
  }
  w.helmi = {
    go: function (u) {
      post({ helmi: 'go', url: u })
    },
    reload: function () {
      post({ helmi: 'reload' })
    },
    open: function (u) {
      post({ helmi: 'open', url: u })
    },
  }
  w.document.addEventListener('click', function (e) {
    var a = e.target && e.target.closest && e.target.closest('a[href]')
    var h = a && a.getAttribute('href')
    if (!h || e.defaultPrevented) return
    // с <base> ссылка «#…» увела бы iframe на корень бэкенда; обработчики страницы сработают сами
    if (h.charAt(0) === '#') return e.preventDefault()
    if (!/^(https?:)?\/\/|^\//.test(h)) return
    e.preventDefault()
    post({ helmi: 'link', href: h })
  })
  w.document.addEventListener('submit', function (e) {
    e.preventDefault()
  })
})(window)
