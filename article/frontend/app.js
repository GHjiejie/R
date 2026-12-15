const $ = (selector) => document.querySelector(selector)
const articleId = new URLSearchParams(location.search).get('id')
const reading = articleId !== null
const number = new Intl.NumberFormat('zh-CN')
const form = $('#simulate')
const target = $('#target')
const controls = $('#controls')
let articles = []
let refreshId = 0
let simulating = false

async function request(path, method = 'GET') {
  const response = await fetch('/api/articles' + path, { method, cache: 'no-store' }).catch(() => {
    throw new Error('服务连接失败，请检查后端是否已启动。')
  })
  if (!response.ok) {
    if (response.status === 404 || response.status === 422) throw new Error('文章不存在，请返回榜单。')
    throw new Error('暂时无法获取阅读量，请检查 Redis 连接后刷新。')
  }
  return response.json()
}

function showError(message) {
  $('#error').hidden = !message
  $('#error').textContent = message
}

function setCount(node, value) {
  const text = number.format(value)
  if (node.textContent === text) return
  if (node.textContent && node.textContent !== '—' && !matchMedia('(prefers-reduced-motion: reduce)').matches) {
    node.animate([{ color: '#aa3725', backgroundColor: '#ffedce' }, {}], { duration: 900 })
  }
  node.textContent = text
}

function renderList() {
  const query = $('#search').value.trim().toLowerCase()
  const list = $('#ranking')
  const previousFocus = document.activeElement
  const rows = []
  articles.forEach((item, index) => {
    if (![item.title, item.summary, item.category].join(' ').toLowerCase().includes(query)) return
    const row = document.getElementById('row-' + item.id)
      || $('#row').content.firstElementChild.cloneNode(true)
    row.id = 'row-' + item.id
    row.querySelector('a').href = '/?id=' + item.id
    row.querySelector('.rank').dataset.rank = index + 1
    row.querySelector('.rank').textContent = String(index + 1).padStart(2, '0')
    row.querySelector('.cover use').setAttribute('href', '/covers.svg#' + item.cover)
    row.querySelector('h2').textContent = item.title
    row.querySelector('.summary').textContent = item.summary
    row.querySelector('.category').textContent = item.category
    setCount(row.querySelector('.count'), item.views)
    rows.push(row)
  })
  list.replaceChildren(...rows)
  if (list.contains(previousFocus)) previousFocus.focus({ preventScroll: true })
  $('#empty').hidden = rows.length > 0
}

function renderStats() {
  const total = articles.reduce((sum, item) => sum + item.views, 0)
  $('.total').classList.toggle('large-number', total >= 10000)
  document.querySelectorAll('[data-total]').forEach(node => setCount(node, total))
  $('#article-count').textContent = articles.length
  if (!target.options.length) {
    for (const item of articles) target.add(new Option(item.title, item.id))
    if (reading) target.value = articleId
    $('#member').textContent = target.value
  }
  if (reading) {
    const current = articles.find(item => String(item.id) === articleId)
    if (current) setCount($('#views'), current.views)
  } else {
    renderList()
  }
}

// 定时同步、手动刷新和模拟结束后都只读榜单。
async function refresh() {
  const pending = ++refreshId
  $('#refresh').disabled = true
  try {
    const next = await request('')
    if (pending !== refreshId) return
    if (JSON.stringify(next) !== JSON.stringify(articles)) {
      articles = next
      renderStats()
    }
    controls.disabled = simulating || !articles.length
    $('#status').textContent = 'Redis 已连接'
    $('#status').className = 'online'
    $('#last-update').textContent = new Date().toLocaleTimeString('zh-CN') + ' 更新'
    showError('')
  } catch (error) {
    if (pending !== refreshId) return
    controls.disabled = true
    $('#status').textContent = '连接异常'
    $('#status').className = 'offline'
    showError(error.message)
  } finally {
    if (pending === refreshId) $('#refresh').disabled = false
  }
}

function countView(id) {
  return request('/' + id + '/views', 'POST')
}

// 只有正文成功加载才记录本次 PV。响应丢失时不重试写入。
async function recordOpening() {
  try {
    const result = await countView(articleId)
    $('#views').textContent = number.format(result.views)
    $('#added').textContent = '本次 +1'
  } catch {
    $('#added').textContent = '本次计数未确认'
  }
  $('#added').hidden = false
}

async function openPage() {
  if (reading) {
    $('#heading').hidden = $('#search-box').hidden = true
    $('#back').hidden = false
    $('#refresh').disabled = true
    const reader = $('#reader')
    try {
      if (!/^[1-9]\d*$/.test(articleId)) throw new Error('文章不存在，请返回榜单。')
      const item = await request('/' + articleId)
      document.title = item.title + ' · Redis 手记'
      reader.querySelector('h1').textContent = item.title
      reader.querySelector('.category').textContent = item.category
      reader.querySelector('.summary').textContent = item.summary
      // 服务端仅渲染仓库内选定的 Markdown，已禁用原始 HTML。
      reader.querySelector('.prose').innerHTML = item.content_html
      reader.hidden = false
    } catch (error) {
      showError(error.message)
      $('#status').hidden = $('#refresh').hidden = $('aside').hidden = $('.mobile-total').hidden = true
      return
    }

    await recordOpening()
  }
  await refresh()
  setInterval(() => {
    if (!document.hidden && !simulating) refresh()
  }, 5000)
}

form.addEventListener('change', () => {
  $('#member').textContent = target.value
  $('.primary span').textContent = '模拟 ' + form.elements.count.value + ' 次阅读'
  $('#outcome').textContent = '模拟请求会计入真实阅读量'
})

form.addEventListener('submit', async (event) => {
  event.preventDefault()
  if (simulating || controls.disabled) return
  const count = Number(form.elements.count.value)
  const id = target.value
  const before = articles.find(item => String(item.id) === id).views
  simulating = true
  controls.disabled = true
  $('#outcome').textContent = '正在发送请求…'
  // 发出独立的单次计数请求，实际并行度由浏览器调度。
  const results = await Promise.allSettled(Array.from({ length: count }, () => countView(id)))
  const confirmed = results.filter(result => result.status === 'fulfilled')
  if (confirmed.length === count) {
    // 返回顺序可能和 Redis 执行顺序不同，用最大读数展示这批请求的结果。
    const after = Math.max(...confirmed.map(result => result.value.views))
    $('#outcome').textContent = '已计入 ' + count + ' 次，文章阅读量 ' + number.format(before) + ' → ' + number.format(after)
  } else {
    $('#outcome').textContent = '已确认 ' + confirmed.length + ' 次，另有 ' + (count - confirmed.length) + ' 次未确认'
  }
  simulating = false
  await refresh()
})

$('#refresh').addEventListener('click', refresh)
$('#search').addEventListener('input', renderList)
document.addEventListener('keydown', event => {
  if (event.key === '/' && !reading && event.target === document.body) {
    event.preventDefault()
    $('#search').focus()
  }
})
window.addEventListener('pageshow', async event => {
  // 浏览器前进或后退恢复缓存页面时，模块不会重新执行。
  if (!event.persisted || $('#status').hidden) return
  if (reading) await recordOpening()
  await refresh()
})
openPage()
