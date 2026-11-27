(function () {
  'use strict';

  var currencyMeta = document.querySelector('meta[name="fintrack-currency"]');
  var currencyCode = (document.documentElement.getAttribute('data-currency') || (currencyMeta && currencyMeta.getAttribute('content')) || 'USD').toUpperCase();
  var csrfMeta = document.querySelector('meta[name="csrf-token"]');
  var csrfToken = getCookie('csrftoken') || (csrfMeta && csrfMeta.getAttribute('content')) || '';
  var charts = {};
  var categoryCache = null;
  var orbitCleanup = null;
  var reduceMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  function getCookie(name) {
    var parts = document.cookie ? document.cookie.split(';') : [];
    for (var i = 0; i < parts.length; i += 1) {
      var item = parts[i].trim();
      if (item.indexOf(name + '=') === 0) {
        return decodeURIComponent(item.slice(name.length + 1));
      }
    }
    return '';
  }

  function qs(selector, root) {
    return (root || document).querySelector(selector);
  }

  function qsa(selector, root) {
    return Array.prototype.slice.call((root || document).querySelectorAll(selector));
  }

  function el(tag, options, children) {
    var node = document.createElement(tag);
    var opts = options || {};
    if (opts.className) {
      node.className = opts.className;
    }
    if (opts.text !== undefined && opts.text !== null) {
      node.textContent = String(opts.text);
    }
    if (opts.attrs) {
      Object.keys(opts.attrs).forEach(function (key) {
        var value = opts.attrs[key];
        if (value !== null && value !== undefined && value !== '') {
          node.setAttribute(key, String(value));
        }
      });
    }
    if (opts.data) {
      Object.keys(opts.data).forEach(function (key) {
        var value = opts.data[key];
        if (value !== null && value !== undefined) {
          node.setAttribute('data-' + key, String(value));
        }
      });
    }
    if (opts.on) {
      Object.keys(opts.on).forEach(function (key) {
        node.addEventListener(key, opts.on[key]);
      });
    }
    (children || []).forEach(function (child) {
      if (child === null || child === undefined || child === false) {
        return;
      }
      node.appendChild(typeof child === 'string' || typeof child === 'number' ? document.createTextNode(String(child)) : child);
    });
    return node;
  }

  function clear(node) {
    if (node) {
      node.textContent = '';
    }
  }

  function setText(node, value) {
    if (node) {
      node.textContent = value === null || value === undefined || value === '' ? '—' : String(value);
    }
  }

  function money(value) {
    if (value === null || value === undefined || value === '' || value === '—') {
      return '—';
    }
    var number = Number(value);
    if (!isFinite(number)) {
      return '—';
    }
    try {
      return new Intl.NumberFormat(undefined, {
        style: 'currency',
        currency: currencyCode,
        minimumFractionDigits: 2,
        maximumFractionDigits: 2
      }).format(number);
    } catch (error) {
      return new Intl.NumberFormat(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(number) + ' ' + currencyCode;
    }
  }

  function formatPercent(value) {
    if (value === null || value === undefined || value === '' || value === '—') {
      return '—';
    }
    var number = Number(value);
    if (!isFinite(number)) {
      return '—';
    }
    return new Intl.NumberFormat(undefined, { maximumFractionDigits: 1 }).format(number) + '%';
  }

  function toDate(value) {
    if (!value) {
      return null;
    }
    var dateString = /^\d{4}-\d{2}-\d{2}$/.test(String(value)) ? String(value) + 'T00:00:00' : String(value);
    var date = new Date(dateString);
    return isNaN(date.getTime()) ? null : date;
  }

  function formatDate(value) {
    var date = toDate(value);
    if (!date) {
      return '—';
    }
    return new Intl.DateTimeFormat(undefined, { year: 'numeric', month: 'short', day: '2-digit' }).format(date);
  }

  function formatDateTime(value) {
    var date = toDate(value);
    if (!date) {
      return '—';
    }
    return new Intl.DateTimeFormat(undefined, { year: 'numeric', month: 'short', day: '2-digit', hour: '2-digit', minute: '2-digit' }).format(date);
  }

  function formatMonth(value) {
    var date = toDate(value);
    if (!date) {
      return '—';
    }
    return new Intl.DateTimeFormat(undefined, { month: 'short', year: 'numeric' }).format(date);
  }

  function labelize(value) {
    if (!value) {
      return '—';
    }
    return String(value).replace(/_/g, ' ').replace(/\b\w/g, function (character) {
      return character.toUpperCase();
    });
  }

  function asArray(data) {
    if (Array.isArray(data)) {
      return data;
    }
    if (data && Array.isArray(data.results)) {
      return data.results;
    }
    return [];
  }

  function buildQuery(params) {
    var search = new URLSearchParams();
    Object.keys(params || {}).forEach(function (key) {
      var value = params[key];
      if (value !== null && value !== undefined && String(value) !== '') {
        search.append(key, String(value));
      }
    });
    var text = search.toString();
    return text ? '?' + text : '';
  }

  function safeUrl(url) {
    if (typeof url !== 'string') {
      return '';
    }
    return /^(https?:\/\/|\/)/i.test(url) ? url : '';
  }

  function toast(message, type) {
    var stack = qs('#toastStack');
    if (!stack) {
      stack = el('div', { className: 'toast-stack', attrs: { id: 'toastStack', 'aria-live': 'polite' } });
      document.body.appendChild(stack);
    }
    var kind = ['success', 'error', 'warning', 'info'].indexOf(type) === -1 ? 'info' : type;
    var node = el('div', { className: 'toast toast--' + kind, attrs: { role: kind === 'error' ? 'alert' : 'status' } }, [
      el('span', { className: 'toast__dot', attrs: { 'aria-hidden': 'true' } }),
      el('span', { text: message })
    ]);
    stack.appendChild(node);
    window.setTimeout(function () {
      node.classList.add('toast--out');
      window.setTimeout(function () {
        if (node.parentNode) {
          node.parentNode.removeChild(node);
        }
      }, 260);
    }, 4800);
  }

  function extractError(data) {
    if (!data) {
      return '';
    }
    if (typeof data === 'string') {
      return data;
    }
    if (data.detail) {
      return String(data.detail);
    }
    if (data.error) {
      return String(data.error);
    }
    if (Array.isArray(data.non_field_errors) && data.non_field_errors.length) {
      return String(data.non_field_errors[0]);
    }
    var keys = Object.keys(data);
    for (var i = 0; i < keys.length; i += 1) {
      var value = data[keys[i]];
      if (Array.isArray(value) && value.length) {
        return labelize(keys[i]) + ': ' + String(value[0]);
      }
      if (typeof value === 'string') {
        return labelize(keys[i]) + ': ' + value;
      }
    }
    return '';
  }

  async function api(path, config) {
    var options = config || {};
    var method = (options.method || 'GET').toUpperCase();
    var headers = { Accept: 'application/json' };
    var body = null;

    if (method !== 'GET' && method !== 'HEAD') {
      headers['X-CSRFToken'] = csrfToken;
      if (options.file) {
        body = options.file instanceof FormData ? options.file : new FormData();
      } else {
        headers['Content-Type'] = 'application/json';
        body = JSON.stringify(options.body || {});
      }
    }

    var response;
    try {
      response = await fetch(path, {
        method: method,
        headers: headers,
        body: body,
        credentials: 'same-origin'
      });
    } catch (networkError) {
      var offlineError = new Error('Network request failed.');
      offlineError.handled = false;
      toast('Network request failed.', 'error');
      offlineError.handled = true;
      throw offlineError;
    }

    var raw = await response.text();
    var data = null;
    if (raw) {
      try {
        data = JSON.parse(raw);
      } catch (parseError) {
        data = { detail: raw };
      }
    }

    if (!response.ok) {
      var message = extractError(data) || 'Request failed (' + response.status + ').';
      var error = new Error(message);
      error.handled = true;
      error.status = response.status;
      error.data = data;
      toast(message, 'error');
      throw error;
    }

    return data;
  }

  function fail(error, fallback) {
    if (error && error.handled) {
      return;
    }
    toast(fallback || 'Something went wrong.', 'error');
  }

  function debounce(callback, wait) {
    var timer = null;
    return function () {
      var context = this;
      var args = arguments;
      window.clearTimeout(timer);
      timer = window.setTimeout(function () {
        callback.apply(context, args);
      }, wait || 220);
    };
  }

  function fillSelect(select, items, options) {
    if (!select) {
      return;
    }
    var opts = options || {};
    var selected = opts.selected !== undefined ? opts.selected : select.value;
    clear(select);
    select.appendChild(el('option', { value: '', text: opts.placeholder || 'All' }));
    (items || []).forEach(function (item) {
      var value = opts.value ? opts.value(item) : item[opts.valueKey || 'id'];
      var label = opts.label ? opts.label(item) : item[opts.labelKey || 'name'];
      if (value === null || value === undefined) {
        return;
      }
      select.appendChild(el('option', {
        value: String(value),
        text: label === null || label === undefined ? '—' : String(label)
      }));
    });
    if (selected !== null && selected !== undefined && String(selected) !== '') {
      select.value = String(selected);
    }
  }

  function formObject(form) {
    var data = {};
    qsa('input, select, textarea', form).forEach(function (field) {
      if (!field.name || field.disabled) {
        return;
      }
      if (field.type === 'checkbox') {
        data[field.name] = field.checked;
      } else if (field.type === 'file') {
        if (field.files && field.files.length) {
          data[field.name] = field.files[0];
        }
      } else {
        data[field.name] = field.value;
      }
    });
    return data;
  }

  function renderSkeleton(tbody, columns, rows) {
    if (!tbody) {
      return;
    }
    clear(tbody);
    for (var i = 0; i < (rows || 3); i += 1) {
      var cells = [];
      for (var j = 0; j < columns; j += 1) {
        cells.push(el('td', { text: '—' }));
      }
      tbody.appendChild(el('tr', { className: 'skeleton-row' }, cells));
    }
  }

  function initShell() {
    var shell = qs('#appShell');
    if (!shell) {
      return;
    }
    var toggle = qs('#navToggle');
    var overlay = qs('#navOverlay');
    var closeButton = qs('#sidebarClose');

    function syncState(open) {
      if (overlay) {
        overlay.hidden = !open;
      }
      if (toggle) {
        toggle.setAttribute('aria-expanded', open ? 'true' : 'false');
      }
    }

    function closeNav() {
      shell.classList.remove('nav-open');
      syncState(false);
    }

    if (toggle) {
      toggle.addEventListener('click', function () {
        if (window.innerWidth <= 900) {
          var willOpen = !shell.classList.contains('nav-open');
          shell.classList.toggle('nav-open', willOpen);
          syncState(willOpen);
        } else {
          shell.classList.toggle('sidebar-collapsed');
          syncState(!shell.classList.contains('sidebar-collapsed'));
        }
      });
    }

    if (overlay) {
      overlay.addEventListener('click', closeNav);
    }
    if (closeButton) {
      closeButton.addEventListener('click', closeNav);
    }

    var routes = {
      dashboard: '/',
      income: '/income/',
      expenses: '/expenses/',
      budgets: '/budgets/',
      goals: '/goals/',
      recurring: '/recurring/',
      receipts: '/receipts/',
      health: '/financial-health/',
      digest: '/digest/',
      anomalies: '/spending-anomalies/',
      insights: '/insights/',
      reports: '/reports/',
      notifications: '/notifications/',
      audit: '/audit/',
      profile: '/accounts/profile/',
      account_settings: '/accounts/settings/',
      password_change: '/accounts/password/',
      api_tokens: '/api-tokens/'
    };
    var path = window.location.pathname;
    qsa('[data-nav]').forEach(function (link) {
      var name = link.getAttribute('data-nav');
      var route = routes[name];
      if (route && (path === route || (route !== '/' && path.indexOf(route) === 0))) {
        link.classList.add('is-active');
        link.setAttribute('aria-current', 'page');
      }
      link.addEventListener('click', function () {
        if (window.innerWidth <= 900) {
          closeNav();
        }
      });
    });
  }

  function initAnimations() {
    if (!window.gsap || reduceMotion) {
      return;
    }
    var targets = qsa('.page-head, .kpi-card, .chart-card, .panel, .form-card, .table-card, .auth-card, .insight-section');
    if (!targets.length) {
      return;
    }
    window.gsap.fromTo(targets,
      { autoAlpha: 0, y: 18 },
      { autoAlpha: 1, y: 0, duration: 0.65, stagger: 0.05, ease: 'power2.out', clearProps: 'all' }
    );
  }

  function showChartFallback(canvasId, fallbackId, message) {
    var canvas = qs('#' + canvasId);
    var fallback = qs('#' + fallbackId);
    if (canvas) {
      canvas.hidden = true;
    }
    if (fallback) {
      fallback.textContent = message;
      fallback.hidden = false;
    }
  }

  function renderCategoryLegend(rows) {
    var legend = qs('#categoryLegend');
    if (!legend) {
      return;
    }
    clear(legend);
    if (!rows.length) {
      return;
    }
    rows.slice(0, 6).forEach(function (row) {
      var swatch = el('span', { className: 'legend-list__swatch', attrs: { 'aria-hidden': 'true' } });
      if (row.color) {
        swatch.style.backgroundColor = row.color;
      }
      legend.appendChild(el('div', { className: 'legend-list__row', data: { category: row.category || '' } }, [
        swatch,
        el('span', { text: row.category || '—' }),
        el('span', { className: 'legend-list__value', text: money(row.amount) })
      ]));
    });
  }

  function renderBudgetPanel(budget) {
    var panel = qs('#budgetPanel');
    if (!panel) {
      return;
    }
    var spent = budget ? money(budget.spent) : '—';
    var limit = budget ? money(budget.limit) : '—';
    var remaining = budget ? money(budget.remaining) : '—';
    setText(qs('[data-budget-spent]', panel), spent);
    setText(qs('[data-budget-limit]', panel), limit);
    setText(qs('[data-budget-remaining]', panel), remaining);
    setText(qs('[data-budget-percent]', panel), budget ? formatPercent(budget.utilization) : '—');

    var utilization = budget && budget.utilization !== undefined ? Number(budget.utilization) : NaN;
    var value = isFinite(utilization) ? Math.max(0, Math.min(100, utilization)) : 0;
    var bar = qs('[data-budget-bar]', panel);
    if (bar) {
      bar.style.width = value + '%';
    }
    var progress = qs('[data-budget-progress]', panel);
    if (progress) {
      progress.setAttribute('aria-valuenow', String(Math.round(value)));
    }

    var state = qs('[data-budget-state]', panel);
    if (state) {
      state.className = 'badge badge--muted';
      if (!budget) {
        state.textContent = 'No budget';
      } else if (budget.is_over_budget) {
        state.className = 'badge badge--danger';
        state.textContent = 'Over limit';
      } else if (budget.is_over_threshold) {
        state.className = 'badge badge--warning';
        state.textContent = 'Near limit';
      } else {
        state.className = 'badge badge--success';
        state.textContent = 'On track';
      }
    }
  }

  function renderCharts(data) {
    var rows = asArray(data.category_breakdown);
    renderCategoryLegend(rows);

    if (!window.Chart) {
      showChartFallback('cashflowChart', 'cashflowFallback', 'Chart library unavailable.');
      showChartFallback('categoryChart', 'categoryFallback', 'Chart library unavailable.');
      return;
    }

    window.Chart.defaults.font.family = '"DM Sans", system-ui, sans-serif';
    window.Chart.defaults.color = '#a9b8cc';

    var trends = data.trends || {};
    var labels = Array.isArray(trends.labels) ? trends.labels : [];
    var cashCanvas = qs('#cashflowChart');
    var cashFallback = qs('#cashflowFallback');

    if (!labels.length || !cashCanvas) {
      showChartFallback('cashflowChart', 'cashflowFallback', 'No trend data yet.');
    } else {
      if (cashCanvas.hidden) {
        cashCanvas.hidden = false;
      }
      if (cashFallback) {
        cashFallback.hidden = true;
      }
      if (charts.cashflow) {
        charts.cashflow.destroy();
      }
      charts.cashflow = new window.Chart(cashCanvas.getContext('2d'), {
        type: 'line',
        data: {
          labels: labels,
          datasets: [
            {
              label: 'Income',
              data: Array.isArray(trends.income) ? trends.income : [],
              borderColor: '#d4af37',
              backgroundColor: 'rgba(212, 175, 55, 0.12)',
              pointBackgroundColor: '#efd985',
              pointBorderColor: '#0d1b2a',
              pointRadius: 3,
              pointHoverRadius: 5,
              tension: 0.36,
              fill: true,
              borderWidth: 2
            },
            {
              label: 'Expenses',
              data: Array.isArray(trends.expenses) ? trends.expenses : [],
              borderColor: '#9fb3ca',
              backgroundColor: 'rgba(159, 179, 202, 0.08)',
              pointBackgroundColor: '#cbd5e1',
              pointBorderColor: '#0d1b2a',
              pointRadius: 3,
              pointHoverRadius: 5,
              tension: 0.36,
              fill: true,
              borderWidth: 2
            }
          ]
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          interaction: { mode: 'index', intersect: false },
          plugins: {
            legend: { display: false },
            tooltip: {
              backgroundColor: '#0d1b2a',
              borderColor: 'rgba(212, 175, 55, 0.35)',
              borderWidth: 1,
              padding: 12,
              callbacks: {
                label: function (context) {
                  return context.dataset.label + ': ' + money(context.parsed.y);
                }
              }
            }
          },
          scales: {
            x: {
              grid: { color: 'rgba(203, 213, 225, 0.06)', drawBorder: false },
              ticks: { color: '#a9b8cc' }
            },
            y: {
              beginAtZero: true,
              grid: { color: 'rgba(203, 213, 225, 0.06)', drawBorder: false },
              ticks: {
                color: '#a9b8cc',
                callback: function (value) {
                  return new Intl.NumberFormat(undefined, { maximumFractionDigits: 0 }).format(Number(value) || 0);
                }
              }
            }
          }
        }
      });
    }

    var doughnutCanvas = qs('#categoryChart');
    var doughnutFallback = qs('#categoryFallback');
    if (!rows.length || !doughnutCanvas) {
      showChartFallback('categoryChart', 'categoryFallback', 'No category data yet.');
    } else {
      if (doughnutCanvas.hidden) {
        doughnutCanvas.hidden = false;
      }
      if (doughnutFallback) {
        doughnutFallback.hidden = true;
      }
      if (charts.category) {
        charts.category.destroy();
      }
      charts.category = new window.Chart(doughnutCanvas.getContext('2d'), {
        type: 'doughnut',
        data: {
          labels: rows.map(function (row) { return row.category || '—'; }),
          datasets: [{
            data: rows.map(function (row) { return Number(row.amount) || 0; }),
            backgroundColor: rows.map(function (row) { return row.color || '#8fa6c0'; }),
            borderColor: 'rgba(7, 11, 18, 0.9)',
            borderWidth: 3,
            hoverOffset: 8
          }]
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          cutout: '72%',
          plugins: {
            legend: { display: false },
            tooltip: {
              backgroundColor: '#0d1b2a',
              borderColor: 'rgba(212, 175, 55, 0.35)',
              borderWidth: 1,
              padding: 12,
              callbacks: {
                label: function (context) {
                  return context.label + ': ' + money(context.parsed);
                }
              }
            }
          }
        }
      });
    }
  }

  function renderUpcoming(items) {
    var list = qs('#upcomingList');
    if (!list) {
      return;
    }
    clear(list);
    if (!items.length) {
      list.appendChild(el('p', { className: 'muted', text: 'No upcoming recurring payments.' }));
      return;
    }
    items.slice(0, 5).forEach(function (item) {
      var days = Number(item.days_away);
      var due = isFinite(days) ? (days === 0 ? 'Due today' : days < 0 ? 'Overdue' : 'Due in ' + days + (days === 1 ? ' day' : ' days')) : 'Schedule pending';
      list.appendChild(el('div', { className: 'list-item', data: { id: item.id } }, [
        el('div', {}, [
          el('span', { className: 'list-item__title', text: item.name || '—' }),
          el('span', { className: 'list-item__meta', text: (item.category || '—') + ' - ' + formatDate(item.next_due_date) + ' - ' + due })
        ]),
        el('span', { className: 'list-item__value', text: money(item.amount) })
      ]));
    });
  }

  function renderGoalSnapshot(items) {
    var list = qs('#goalSnapshot');
    if (!list) {
      return;
    }
    clear(list);
    if (!items.length) {
      list.appendChild(el('p', { className: 'muted', text: 'No active goals yet.' }));
      return;
    }
    items.slice(0, 4).forEach(function (item) {
      var bar = el('span', { className: 'progress__bar' });
      var value = Number(item.progress);
      bar.style.width = isFinite(value) ? Math.max(0, Math.min(100, value)) + '%' : '0%';
      list.appendChild(el('div', { className: 'sub-stack', data: { id: item.id } }, [
        el('div', { className: 'sub-row' }, [
          el('span', { text: item.name || '—' }),
          el('span', { className: 'legend-list__value', text: formatPercent(item.progress) })
        ]),
        el('div', { className: 'progress' }, [bar]),
        el('div', { className: 'sub-row' }, [
          el('span', { className: 'muted', text: money(item.saved) + ' of ' + money(item.target) }),
          el('span', { className: 'muted', text: 'Target ' + formatDate(item.target_date) })
        ])
      ]));
    });
  }

  function buildInsightElement(item) {
    var h = window.React.createElement;
    var confidence = Number(item.confidence);
    var confidenceText = isFinite(confidence) ? Math.round(confidence * 100) + '% match' : '—';
    var children = [
      h('div', { className: 'insight-card__head', key: 'head' }, [
        h('span', { className: 'badge badge--gold', key: 'type' }, labelize(item.insight_type)),
        h('span', { className: 'insight-card__confidence', key: 'confidence' }, confidenceText)
      ]),
      h('h4', { key: 'title' }, item.title || 'Insight'),
      h('p', { className: 'muted', key: 'description' }, item.description || '—')
    ];
    if (item.recommendation) {
      children.push(h('div', { className: 'insight-card__rec', key: 'recommendation' }, [
        h('strong', { key: 'label' }, 'Recommendation'),
        h('p', { key: 'text' }, item.recommendation)
      ]));
    }
    children.push(h('div', { className: 'insight-card__meta', key: 'meta' }, [
      h('span', { key: 'date' }, formatDateTime(item.generated_at)),
      h('span', { className: item.is_read ? 'badge badge--muted' : 'badge badge--success', key: 'state' }, item.is_read ? 'Read' : 'New')
    ]));
    return h('article', { className: 'insight-card', key: item.id || confidenceText }, children);
  }

  function renderInsights(container, items) {
    if (!container) {
      return;
    }
    if (!window.React || !window.ReactDOM) {
      clear(container);
      container.appendChild(el('p', { className: 'muted', text: 'Interactive insights are unavailable because the CDN libraries could not be loaded.' }));
      return;
    }
    var h = window.React.createElement;
    var children = items.length ? items.map(buildInsightElement) : [h('p', { className: 'muted' }, 'No insights yet. Generate insights to see recommendations.')];
    var element = h('div', { className: 'insight-grid' }, children);
    if (window.ReactDOM.createRoot) {
      if (!container.__fintrackReactRoot) {
        container.__fintrackReactRoot = window.ReactDOM.createRoot(container);
      }
      container.__fintrackReactRoot.render(element);
    } else {
      window.ReactDOM.render(element, container);
    }
  }

  function initDashboard() {
    if (!window.React || !window.ReactDOM) {
      renderInsights(qs('#reactInsights'), []);
    }
    var summaryNode = qs('#dashboard-summary');
    var initial = null;
    if (summaryNode) {
      try {
        initial = JSON.parse(summaryNode.textContent);
      } catch (error) {
        initial = null;
      }
    }
    if (initial) {
      renderDashboard(initial);
    }

    api('/api/dashboard/').then(function (data) {
      renderDashboard(data);
    }).catch(function (error) {
      fail(error, 'Overview data could not be refreshed.');
    });

    api('/api/insights/').then(function (data) {
      renderInsights(qs('#reactInsights'), asArray(data));
    }).catch(function (error) {
      var container = qs('#reactInsights');
      if (container && !(error && error.handled)) {
        clear(container);
        container.appendChild(el('p', { className: 'muted', text: 'Insights are temporarily unavailable.' }));
      }
    });
  }

  function renderDashboard(data) {
    if (!data || typeof data !== 'object') {
      return;
    }
    qsa('[data-kpi]').forEach(function (node) {
      var key = node.getAttribute('data-kpi');
      var value = data[key];
      node.textContent = node.getAttribute('data-format') === 'percent' ? formatPercent(value) : money(value);
    });
    var rateBar = qs('[data-rate-bar]');
    if (rateBar) {
      var rate = Number(data.savings_rate);
      rateBar.style.width = isFinite(rate) ? Math.max(0, Math.min(100, rate)) + '%' : '0%';
    }
    var period = qs('[data-period]');
    if (period && (data.period_start || data.period_end)) {
      period.textContent = formatDate(data.period_start) + ' - ' + formatDate(data.period_end);
    }
    renderBudgetPanel(data.budget || null);
    renderCharts(data);
    renderUpcoming(asArray(data.upcoming_recurring));
    renderGoalSnapshot(asArray(data.savings_goals));
  }

  function loadCategories(force) {
    if (categoryCache && !force) {
      return Promise.resolve(categoryCache);
    }
    return api('/api/categories/').then(function (data) {
      categoryCache = asArray(data);
      return categoryCache;
    });
  }

  function exportCsv(button) {
    var now = new Date();
    var payload = {
      report_type: button.getAttribute('data-report-type') || 'annual',
      file_format: 'csv',
      start_date: new Date(Date.UTC(now.getFullYear(), 0, 1)).toISOString().slice(0, 10),
      end_date: now.toISOString().slice(0, 10)
    };
    api('/api/reports/create/', { method: 'POST', body: payload }).then(function (report) {
      var url = safeUrl(report && report.download_url);
      if (!url) {
        toast('Report created, but the download link is unavailable.', 'error');
        return;
      }
      var tab = window.open(url, '_blank', 'noopener,noreferrer');
      if (tab) {
        tab.opener = null;
      }
      toast('CSV report is ready.', 'success');
    }).catch(function (error) {
      fail(error, 'CSV export could not be created.');
    });
  }

  function renderLedgerRows(kind, items, tbody) {
    if (!tbody) {
      return;
    }
    clear(tbody);
    if (!items.length) {
      var emptyCell = el('td', { className: 'muted', attrs: { colspan: '6' }, text: 'No records yet.' });
      tbody.appendChild(el('tr', {}, [emptyCell]));
      return;
    }
    var isIncome = kind === 'income';
    var paymentLabels = { card: 'Card', cash: 'Cash', bank: 'Bank transfer', upi: 'UPI', other: 'Other' };
    items.forEach(function (item) {
      var description = item.description ? String(item.description) : '—';
      var cells;
      if (isIncome) {
        cells = [
          el('td', {}, [el('span', { className: 'cell-title', text: formatDate(item.date) })]),
          el('td', {}, [
            el('span', { className: 'cell-title', text: item.source || '—' }),
            el('span', { className: 'cell-sub', text: description })
          ]),
          el('td', { text: labelize(item.category) }),
          el('td', { className: 'num', text: money(item.amount) }),
          el('td', {}, [
            el('span', { className: item.is_recurring ? 'badge badge--gold' : 'badge badge--muted', text: item.is_recurring ? 'Recurring' : 'One-time' })
          ])
        ];
      } else {
        cells = [
          el('td', {}, [el('span', { className: 'cell-title', text: formatDate(item.date) })]),
          el('td', {}, [
            el('span', { className: 'cell-title', text: item.merchant || '—' }),
            el('span', { className: 'cell-sub', text: description })
          ]),
          el('td', { text: item.category_name || '—' }),
          el('td', { className: 'num', text: money(item.amount) }),
          el('td', { text: paymentLabels[item.payment_method] || labelize(item.payment_method) })
        ];
      }
      cells.push(el('td', { className: 'actions-col' }, [
        el('div', { className: 'row-actions' }, [
          el('button', { className: 'btn btn--ghost btn--small', attrs: { type: 'button' }, data: { action: 'edit', id: item.id }, text: 'Edit' }),
          el('button', { className: 'btn btn--danger btn--small', attrs: { type: 'button' }, data: { action: 'delete', id: item.id }, text: 'Delete' })
        ])
      ]));
      tbody.appendChild(el('tr', { data: { id: item.id } }, cells));
    });
  }

  function initLedger(kind) {
    var isIncome = kind === 'income';
    var form = qs('#' + kind + 'Form');
    if (!form) {
      return;
    }
    var base = isIncome ? '/api/incomes/' : '/api/expenses/';
    var importPath = isIncome ? '/api/incomes/import/' : '/api/expenses/import/';
    var tbody = qs('#' + kind + 'TableBody');
    var submit = qs('#' + kind + 'Submit');
    var cancel = qs('#' + kind + 'Cancel');
    var currentRecords = [];
    var editingId = null;
    var dateInput = qs('#' + kind + 'Date');
    var today = new Date().toISOString().slice(0, 10);

    if (dateInput && !dateInput.value) {
      dateInput.value = today;
    }
    renderSkeleton(tbody, 6, 3);

    function params() {
      if (isIncome) {
        return {
          search: (qs('#incomeSearch') && qs('#incomeSearch').value || '').trim(),
          category: qs('#incomeCategoryFilter') && qs('#incomeCategoryFilter').value,
          date_from: qs('#incomeDateFrom') && qs('#incomeDateFrom').value,
          date_to: qs('#incomeDateTo') && qs('#incomeDateTo').value
        };
      }
      return {
        search: (qs('#expenseSearch') && qs('#expenseSearch').value || '').trim(),
        category: qs('#filterCategory') && qs('#filterCategory').value,
        date_from: qs('#dateFrom') && qs('#dateFrom').value,
        date_to: qs('#dateTo') && qs('#dateTo').value
      };
    }

    function resetForm() {
      form.reset();
      editingId = null;
      if (dateInput) {
        dateInput.value = today;
      }
      if (submit) {
        submit.textContent = isIncome ? 'Add income' : 'Add expense';
      }
      if (cancel) {
        cancel.hidden = true;
      }
    }

    function startEdit(record) {
      if (!record) {
        return;
      }
      editingId = record.id;
      if (isIncome) {
        setText(qs('#incomeSource', form), record.source);
        qs('#incomeCategory', form).value = record.category || 'other';
        setText(qs('#incomeAmount', form), record.amount);
        setText(qs('#incomeDate', form), record.date);
        setText(qs('#incomeDescription', form), record.description);
        qs('#incomeRecurring', form).checked = Boolean(record.is_recurring);
      } else {
        qs('#expenseCategory', form).value = record.category ? String(record.category) : '';
        setText(qs('#expenseMerchant', form), record.merchant);
        setText(qs('#expenseAmount', form), record.amount);
        setText(qs('#expenseDate', form), record.date);
        setText(qs('#expenseDescription', form), record.description);
        qs('#expensePaymentMethod', form).value = record.payment_method || 'card';
      }
      if (submit) {
        submit.textContent = 'Save changes';
      }
      if (cancel) {
        cancel.hidden = false;
      }
      if (form.scrollIntoView) {
        form.scrollIntoView({ behavior: reduceMotion ? 'auto' : 'smooth', block: 'center' });
      }
    }

    function loadRecords() {
      return api(base + buildQuery(params())).then(function (data) {
        currentRecords = asArray(data);
        renderLedgerRows(kind, currentRecords, tbody);
      }).catch(function (error) {
        fail(error, 'Records could not be loaded.');
        if (tbody) {
          clear(tbody);
          tbody.appendChild(el('tr', {}, [el('td', { className: 'muted', attrs: { colspan: '6' }, text: '—' })]));
        }
      });
    }

    var categoryPromise = loadCategories().then(function (categories) {
      if (isIncome) {
        var guide = qs('#incomeCategoryReference');
        if (guide) {
          fillSelect(guide, categories, { placeholder: 'Category guide' });
        }
      } else {
        fillSelect(qs('#expenseCategory', form), categories, { placeholder: 'Choose category' });
        fillSelect(qs('#filterCategory'), categories, { placeholder: 'All categories' });
      }
    }).catch(function (error) {
      fail(error, 'Categories could not be loaded.');
    });
    categoryPromise.then(loadRecords, loadRecords);

    form.addEventListener('submit', async function (event) {
      event.preventDefault();
      var data = formObject(form);
      data.amount = Number(data.amount);
      if (!data.amount || data.amount <= 0) {
        toast('Enter an amount greater than zero.', 'error');
        return;
      }
      if (!data.date) {
        data.date = today;
      }
      if (isIncome) {
        if (!String(data.source || '').trim()) {
          toast('Enter a source.', 'error');
          return;
        }
        data.is_recurring = Boolean(data.is_recurring);
      } else {
        data.category = Number(data.category);
        if (!data.category) {
          toast('Choose a category.', 'error');
          return;
        }
      }
      var path = editingId ? base + editingId + '/' : base;
      try {
        await api(path, { method: editingId ? 'PATCH' : 'POST', body: data });
        toast(editingId ? 'Record updated.' : 'Record added.', 'success');
        resetForm();
        await loadRecords();
      } catch (error) {
        fail(error, 'Record could not be saved.');
      }
    });

    if (cancel) {
      cancel.addEventListener('click', resetForm);
    }

    if (tbody) {
      tbody.addEventListener('click', function (event) {
        var button = event.target.closest && event.target.closest('button[data-action]');
        if (!button) {
          return;
        }
        var id = button.getAttribute('data-id');
        var action = button.getAttribute('data-action');
        if (action === 'delete') {
          if (!window.confirm('Delete this record?')) {
            return;
          }
          api(base + id + '/', { method: 'DELETE' }).then(function () {
            toast('Record deleted.', 'success');
            if (String(editingId) === String(id)) {
              resetForm();
            }
            return loadRecords();
          }).catch(function (error) {
            fail(error, 'Record could not be deleted.');
          });
        } else if (action === 'edit') {
          var record = currentRecords.filter(function (item) { return String(item.id) === String(id); })[0];
          if (record) {
            startEdit(record);
          } else {
            api(base + id + '/').then(startEdit).catch(function (error) {
              fail(error, 'Record could not be loaded.');
            });
          }
        }
      });
    }

    var filterIds = isIncome
      ? ['#incomeSearch', '#incomeCategoryFilter', '#incomeDateFrom', '#incomeDateTo']
      : ['#expenseSearch', '#filterCategory', '#dateFrom', '#dateTo'];
    var debouncedLoad = debounce(loadRecords, 240);
    filterIds.forEach(function (selector) {
      var field = qs(selector);
      if (field) {
        field.addEventListener('input', debouncedLoad);
        field.addEventListener('change', debouncedLoad);
      }
    });
    var resetButton = qs('#' + kind + 'FilterReset');
    if (resetButton) {
      resetButton.addEventListener('click', function () {
        filterIds.forEach(function (selector) {
          var field = qs(selector);
          if (field) {
            field.value = '';
          }
        });
        loadRecords();
      });
    }

    var importForm = qs('#' + kind + 'ImportForm');
    if (importForm) {
      importForm.addEventListener('submit', async function (event) {
        event.preventDefault();
        var fileInput = qs('input[type="file"]', importForm);
        if (!fileInput || !fileInput.files || !fileInput.files.length) {
          toast('Choose a CSV file first.', 'error');
          return;
        }
        var formData = new FormData();
        formData.append('file', fileInput.files[0]);
        try {
          var result = await api(importPath, { method: 'POST', file: formData });
          var count = result && result.imported !== undefined ? result.imported : '—';
          toast('Imported ' + count + (count === 1 ? ' record.' : ' records.'), 'success');
          importForm.reset();
          await loadRecords();
        } catch (error) {
          fail(error, 'Import failed.');
        }
      });

      ['dragenter', 'dragover'].forEach(function (name) {
        importForm.addEventListener(name, function (event) {
          event.preventDefault();
          importForm.classList.add('is-dragging');
        });
      });
      ['dragleave', 'drop'].forEach(function (name) {
        importForm.addEventListener(name, function (event) {
          event.preventDefault();
          importForm.classList.remove('is-dragging');
        });
      });
      importForm.addEventListener('drop', function (event) {
        var fileInput = qs('input[type="file"]', importForm);
        if (fileInput && event.dataTransfer && event.dataTransfer.files && event.dataTransfer.files.length) {
          fileInput.files = event.dataTransfer.files;
        }
      });
    }

    var exportButton = qs('#' + kind + 'ExportBtn');
    if (exportButton) {
      exportButton.addEventListener('click', function () {
        exportCsv(exportButton);
      });
    }

    if (!isIncome) {
      var suggestButton = qs('#suggestCategoryBtn');
      if (suggestButton) {
        suggestButton.addEventListener('click', async function () {
          var payload = {
            merchant: qs('#expenseMerchant', form).value,
            description: qs('#expenseDescription', form).value
          };
          try {
            var result = await api('/api/categorize/suggest/', { method: 'POST', body: payload });
            if (result && result.notice) {
              toast(result.notice, 'info');
            }
            var suggestion = result && result.suggestion;
            var categorySelect = qs('#expenseCategory', form);
            if (suggestion && categorySelect) {
              var options = qsa('option', categorySelect);
              var match = options.filter(function (option) {
                return option.textContent.trim().toLowerCase() === String(suggestion).trim().toLowerCase() || option.value === String(suggestion);
              })[0];
              if (match) {
                categorySelect.value = match.value;
              } else {
                toast('Suggested category: ' + suggestion, 'info');
              }
            }
          } catch (error) {
            fail(error, 'Category suggestion failed.');
          }
        });
      }
    }
  }

  function showOrbitFallback(message) {
    var canvas = qs('#budgetOrbitCanvas');
    var fallback = qs('#budgetOrbitFallback');
    if (canvas) {
      canvas.hidden = true;
    }
    if (fallback) {
      fallback.textContent = message;
      fallback.hidden = false;
    }
  }

  function initBudgetOrbit(utilization) {
    var canvas = qs('#budgetOrbitCanvas');
    if (!canvas) {
      return;
    }
    if (orbitCleanup) {
      orbitCleanup();
      orbitCleanup = null;
    }
    canvas.hidden = false;
    var fallback = qs('#budgetOrbitFallback');
    if (fallback) {
      fallback.hidden = true;
    }
    if (!window.THREE) {
      showOrbitFallback('Three.js unavailable; the orbit could not be loaded.');
      return;
    }
    var utilValue = utilization && utilization.utilization !== undefined ? Number(utilization.utilization) : NaN;
    if (!isFinite(utilValue)) {
      showOrbitFallback('Add a budget to see the utilization orbit.');
      return;
    }

    try {
      var THREE = window.THREE;
      var renderer = new THREE.WebGLRenderer({ canvas: canvas, antialias: true, alpha: true });
      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
      if (THREE.sRGBEncoding) {
        renderer.outputEncoding = THREE.sRGBEncoding;
      }

      var scene = new THREE.Scene();
      var camera = new THREE.PerspectiveCamera(42, 1, 0.1, 100);
      camera.position.set(0, 2.4, 7.2);
      camera.lookAt(0, 0, 0);

      var group = new THREE.Group();
      group.rotation.x = -0.42;
      scene.add(group);

      var radius = 2.1;
      var trackGeometry = new THREE.TorusGeometry(radius, 0.13, 16, 120);
      var trackMaterial = new THREE.MeshStandardMaterial({ color: 0x2b4058, roughness: 0.45, metalness: 0.55 });
      var track = new THREE.Mesh(trackGeometry, trackMaterial);
      group.add(track);

      var ratio = Math.max(0, Math.min(1, utilValue / 100));
      var arc = Math.max(0.06, Math.PI * 2 * ratio);
      var fillGeometry = new THREE.TorusGeometry(radius, 0.18, 18, 120, arc);
      var fillMaterial = new THREE.MeshStandardMaterial({ color: 0xd4af37, emissive: 0x5f460b, roughness: 0.28, metalness: 0.85 });
      var fill = new THREE.Mesh(fillGeometry, fillMaterial);
      group.add(fill);

      var markerGeometry = new THREE.SphereGeometry(0.25, 24, 24);
      var markerMaterial = new THREE.MeshStandardMaterial({ color: 0xefd985, emissive: 0x8c6d16, roughness: 0.24, metalness: 0.72 });
      var marker = new THREE.Mesh(markerGeometry, markerMaterial);
      var angle = arc - Math.PI / 2;
      marker.position.set(Math.cos(angle) * radius, Math.sin(angle) * radius, 0);
      group.add(marker);

      scene.add(new THREE.AmbientLight(0xffffff, 0.48));
      var keyLight = new THREE.PointLight(0xd4af37, 1.25, 30);
      keyLight.position.set(4, 4, 6);
      scene.add(keyLight);
      var rimLight = new THREE.PointLight(0x7fb2ff, 0.6, 30);
      rimLight.position.set(-5, -3, 4);
      scene.add(rimLight);

      function resize() {
        var width = Math.max(canvas.clientWidth || (canvas.parentElement && canvas.parentElement.clientWidth) || 1, 1);
        var height = Math.max(canvas.clientHeight || (canvas.parentElement && canvas.parentElement.clientHeight) || 1, 1);
        renderer.setSize(width, height, false);
        camera.aspect = width / height;
        camera.updateProjectionMatrix();
      }

      var frame = null;
      function animate() {
        frame = window.requestAnimationFrame(animate);
        if (!reduceMotion) {
          group.rotation.z += 0.0024;
        }
        renderer.render(scene, camera);
      }

      window.addEventListener('resize', resize);
      resize();
      animate();

      orbitCleanup = function () {
        window.cancelAnimationFrame(frame);
        window.removeEventListener('resize', resize);
        trackGeometry.dispose();
        trackMaterial.dispose();
        fillGeometry.dispose();
        fillMaterial.dispose();
        markerGeometry.dispose();
        markerMaterial.dispose();
        renderer.dispose();
        orbitCleanup = null;
      };
    } catch (error) {
      showOrbitFallback('Orbit visualization unavailable on this device.');
    }
  }

  function renderBudgetCards(budgets, utilizations) {
    var list = qs('#budgetList');
    if (!list) {
      return;
    }
    clear(list);
    if (!budgets.length) {
      list.appendChild(el('p', { className: 'muted', text: 'No budgets yet.' }));
      return;
    }
    budgets.forEach(function (budget) {
      var util = (utilizations && (utilizations[budget.id] || utilizations[String(budget.id)])) || budget.utilization || {};
      var value = Number(util.utilization);
      var percentValue = isFinite(value) ? Math.max(0, Math.min(100, value)) : 0;
      var bar = el('span', { className: 'progress__bar' });
      bar.style.width = percentValue + '%';
      var progressClass = 'progress';
      if (util.is_over_budget) {
        progressClass += ' progress--danger';
      } else if (util.is_over_threshold) {
        progressClass += ' progress--warning';
      }

      var allocations = Array.isArray(util.categories) ? util.categories : [];
      var subStack = el('div', { className: 'sub-stack' });
      allocations.slice(0, 6).forEach(function (allocation) {
        var allocationBar = el('span', { className: 'progress__bar' });
        var allocationValue = Number(allocation.utilization);
        allocationBar.style.width = isFinite(allocationValue) ? Math.max(0, Math.min(100, allocationValue)) + '%' : '0%';
        var swatch = el('span', { className: 'legend-list__swatch', attrs: { 'aria-hidden': 'true' } });
        if (allocation.color) {
          swatch.style.backgroundColor = allocation.color;
        }
        subStack.appendChild(el('div', { className: 'sub-row', data: { category: allocation.category || '' } }, [
          el('span', {}, [swatch, ' ', allocation.category || '—']),
          el('span', { text: formatPercent(allocation.utilization) })
        ]));
        subStack.appendChild(el('div', { className: 'progress' }, [allocationBar]));
      });

      var stateClass = util.is_over_budget ? 'badge badge--danger' : util.is_over_threshold ? 'badge badge--warning' : 'badge badge--success';
      var stateText = util.is_over_budget ? 'Over limit' : util.is_over_threshold ? 'Near limit' : 'On track';

      list.appendChild(el('div', { className: 'budget-card', data: { id: budget.id } }, [
        el('div', { className: 'card-title-row' }, [
          el('div', {}, [
            el('h4', { text: budget.name || formatMonth(budget.month) }),
            el('span', { className: 'muted', text: formatMonth(budget.month) })
          ]),
          el('span', { className: stateClass, text: stateText })
        ]),
        el('div', { className: 'card-stat' }, [
          el('strong', { text: money(util.spent !== undefined ? util.spent : budget.spent) }),
          el('span', { text: 'of ' + money(util.limit !== undefined ? util.limit : budget.total_limit) })
        ]),
        el('div', { className: 'progress' + (progressClass === 'progress' ? '' : progressClass.slice('progress'.length)) }, [bar]),
        el('div', { className: 'sub-row' }, [
          el('span', { className: 'muted', text: 'Remaining ' + money(util.remaining) }),
          el('span', { className: 'legend-list__value', text: formatPercent(util.utilization) })
        ]),
        budget.notes ? el('p', { className: 'card-note', text: budget.notes }) : null,
        subStack
      ]));
    });
  }

  function renderBudgetBreakdown(allocations) {
    var container = qs('#budgetBreakdown');
    if (!container) {
      return;
    }
    clear(container);
    if (!allocations.length) {
      container.appendChild(el('p', { className: 'muted', text: 'No category allocations yet.' }));
      return;
    }
    allocations.forEach(function (allocation) {
      var bar = el('span', { className: 'progress__bar' });
      var spent = Number(allocation.spent);
      var limit = Number(allocation.limit);
      var ratio = limit > 0 ? (spent / limit) * 100 : 0;
      bar.style.width = isFinite(ratio) ? Math.max(0, Math.min(100, ratio)) + '%' : '0%';
      var swatch = el('span', { className: 'legend-list__swatch', attrs: { 'aria-hidden': 'true' } });
      if (allocation.color) {
        swatch.style.backgroundColor = allocation.color;
      }
      container.appendChild(el('div', { className: 'sub-stack', data: { id: allocation.id } }, [
        el('div', { className: 'sub-row' }, [
          el('span', {}, [swatch, ' ', allocation.category_name || '—']),
          el('span', { className: 'legend-list__value', text: money(allocation.spent) + ' / ' + money(allocation.limit) })
        ]),
        el('div', { className: 'progress' }, [bar])
      ]));
    });
  }

  function initBudgets() {
    var form = qs('#budgetForm');
    if (!form) {
      return;
    }
    var allocationForm = qs('#budgetCategoryForm');

    function refresh() {
      var categoriesPromise = loadCategories().then(function (categories) {
        fillSelect(qs('#budgetCategorySelect'), categories, { placeholder: 'Choose category' });
      }).catch(function (error) {
        fail(error, 'Categories could not be loaded.');
      });

      var budgetsPromise = api('/api/budgets/').then(function (data) {
        var budgets = asArray(data);
        var selected = qs('#budgetSelect').value;
        fillSelect(qs('#budgetSelect'), budgets, {
          placeholder: 'Choose budget',
          label: function (budget) {
            return formatMonth(budget.month) + (budget.name ? ' - ' + budget.name : '');
          }
        });
        if (selected) {
          qs('#budgetSelect').value = selected;
        }
        return Promise.all(budgets.map(function (budget) {
          return api('/api/budgets/' + budget.id + '/utilization/').catch(function () {
            return budget.utilization || null;
          });
        })).then(function (utilizations) {
          var map = {};
          budgets.forEach(function (budget, index) {
            map[budget.id] = utilizations[index];
          });
          renderBudgetCards(budgets, map);
          var firstUtilization = utilizations.filter(Boolean)[0] || (budgets[0] && budgets[0].utilization) || null;
          initBudgetOrbit(firstUtilization);
        });
      }).catch(function (error) {
        fail(error, 'Budgets could not be loaded.');
      });

      Promise.all([categoriesPromise, budgetsPromise]).then(function () {
        return api('/api/budget-categories/').then(function (data) {
          renderBudgetBreakdown(asArray(data));
        }).catch(function (error) {
          fail(error, 'Allocations could not be loaded.');
        });
      });
    }

    form.addEventListener('submit', async function (event) {
      event.preventDefault();
      var data = formObject(form);
      data.total_limit = Number(data.total_limit);
      if (!data.month || !data.total_limit || data.total_limit <= 0) {
        toast('Choose a month and enter a total limit.', 'error');
        return;
      }
      data.month = data.month + '-01';
      if (data.alert_threshold) {
        data.alert_threshold = Number(data.alert_threshold);
      } else {
        delete data.alert_threshold;
      }
      try {
        await api('/api/budgets/', { method: 'POST', body: data });
        toast('Budget saved.', 'success');
        form.reset();
        refresh();
      } catch (error) {
        fail(error, 'Budget could not be saved.');
      }
    });

    if (allocationForm) {
      allocationForm.addEventListener('submit', async function (event) {
        event.preventDefault();
        var data = formObject(allocationForm);
        data.budget = Number(data.budget);
        data.category = Number(data.category);
        data.limit = Number(data.limit);
        if (!data.budget || !data.category || !data.limit || data.limit <= 0) {
          toast('Choose a budget, category, and limit.', 'error');
          return;
        }
        try {
          await api('/api/budget-categories/', { method: 'POST', body: data });
          toast('Allocation added.', 'success');
          allocationForm.reset();
          refresh();
        } catch (error) {
          fail(error, 'Allocation could not be saved.');
        }
      });
    }

    refresh();
  }

  function renderGoalCards(goals, projections) {
    var list = qs('#goalList');
    if (!list) {
      return;
    }
    clear(list);
    if (!goals.length) {
      list.appendChild(el('p', { className: 'muted', text: 'No savings goals yet.' }));
      return;
    }
    goals.forEach(function (goal) {
      var projection = (projections && (projections[goal.id] || projections[String(goal.id)])) || {};
      var value = Number(goal.progress_percentage);
      var targetDate = goal.target_date ? formatDate(goal.target_date) : '—';
      var estimate = projection.estimated_completion_date ? formatDate(projection.estimated_completion_date) : '—';
      var onTrack = projection.on_track;
      var trackBadge = onTrack === true ? 'badge badge--success' : onTrack === false ? 'badge badge--danger' : 'badge badge--muted';
      var trackText = onTrack === true ? 'On track' : onTrack === false ? 'Behind target' : 'Estimate pending';
      var bar = el('span', { className: 'progress__bar' });
      bar.style.width = isFinite(value) ? Math.max(0, Math.min(100, value)) + '%' : '0%';
      if (goal.color) {
        bar.style.background = goal.color;
      }

      list.appendChild(el('div', { className: 'goal-card', data: { id: goal.id } }, [
        el('div', { className: 'card-title-row' }, [
          el('div', {}, [
            el('h4', { text: goal.name || '—' }),
            el('span', { className: 'muted', text: 'Target ' + targetDate })
          ]),
          el('span', { className: labelize(goal.status || 'active') === 'Active' ? 'badge badge--gold' : 'badge badge--muted', text: labelize(goal.status || 'active') })
        ]),
        el('div', { className: 'card-stat' }, [
          el('strong', { text: money(goal.saved_amount) }),
          el('span', { text: 'of ' + money(goal.target_amount) })
        ]),
        el('div', { className: 'progress' }, [bar]),
        el('div', { className: 'sub-row' }, [
          el('span', { className: 'muted', text: formatPercent(goal.progress_percentage) + ' complete' }),
          el('span', { className: 'muted', text: 'Estimate ' + estimate })
        ]),
        goal.notes ? el('p', { className: 'card-note', text: goal.notes }) : null,
        el('div', { className: 'card-actions' }, [
          el('button', { className: 'btn btn--ghost btn--small', attrs: { type: 'button' }, data: { action: 'history', id: goal.id }, text: 'View contributions' })
        ]),
        el('div', {}, [el('span', { className: trackBadge, text: trackText })])
      ]));
    });
  }

  function loadGoalHistory(goalId) {
    var history = qs('#goalHistory');
    if (!history || !goalId) {
      return;
    }
    clear(history);
    history.appendChild(el('p', { className: 'muted', text: 'Loading contributions...' }));
    api('/api/goals/' + goalId + '/contributions/').then(function (data) {
      clear(history);
      var items = asArray(data);
      if (!items.length) {
        history.appendChild(el('p', { className: 'muted', text: 'No contributions yet.' }));
        return;
      }
      items.forEach(function (item) {
        history.appendChild(el('div', { className: 'list-item', data: { id: item.id } }, [
          el('div', {}, [
            el('span', { className: 'list-item__title', text: formatDate(item.date) }),
            el('span', { className: 'list-item__meta', text: item.note || '—' })
          ]),
          el('span', { className: 'list-item__value', text: money(item.amount) })
        ]));
      });
    }).catch(function (error) {
      fail(error, 'Contributions could not be loaded.');
      clear(history);
      history.appendChild(el('p', { className: 'muted', text: '—' }));
    });
  }

  function initGoals() {
    var form = qs('#goalForm');
    if (!form) {
      return;
    }
    var contributionForm = qs('#contributionForm');
    var goalList = qs('#goalList');
    var goalSelect = qs('#contributionGoal');
    var contributionDate = qs('#contributionDate');
    var today = new Date().toISOString().slice(0, 10);

    if (contributionDate && !contributionDate.value) {
      contributionDate.value = today;
    }

    function refresh() {
      api('/api/goals/').then(function (data) {
        var goals = asArray(data);
        var selected = goalSelect && goalSelect.value;
        fillSelect(goalSelect, goals, { placeholder: 'Choose goal' });
        if (selected) {
          goalSelect.value = selected;
        }
        return Promise.all(goals.map(function (goal) {
          return api('/api/goals/' + goal.id + '/projection/').catch(function () {
            return null;
          });
        })).then(function (projections) {
          var map = {};
          goals.forEach(function (goal, index) {
            map[goal.id] = projections[index];
          });
          renderGoalCards(goals, map);
        });
      }).catch(function (error) {
        fail(error, 'Goals could not be loaded.');
      });
    }

    form.addEventListener('submit', async function (event) {
      event.preventDefault();
      var data = formObject(form);
      data.target_amount = Number(data.target_amount);
      data.starting_amount = data.starting_amount ? Number(data.starting_amount) : 0;
      data.target_date = data.target_date || null;
      if (!data.name || !data.target_amount || data.target_amount <= 0) {
        toast('Enter a name and target amount.', 'error');
        return;
      }
      try {
        await api('/api/goals/', { method: 'POST', body: data });
        toast('Goal created.', 'success');
        form.reset();
        refresh();
      } catch (error) {
        fail(error, 'Goal could not be saved.');
      }
    });

    if (contributionForm) {
      contributionForm.addEventListener('submit', async function (event) {
        event.preventDefault();
        var data = formObject(contributionForm);
        data.goal = Number(data.goal);
        data.amount = Number(data.amount);
        data.date = data.date || today;
        if (!data.goal || !data.amount || data.amount <= 0) {
          toast('Choose a goal and enter an amount.', 'error');
          return;
        }
        try {
          await api('/api/contributions/', { method: 'POST', body: data });
          toast('Contribution added.', 'success');
          contributionForm.reset();
          if (contributionDate) {
            contributionDate.value = today;
          }
          refresh();
          loadGoalHistory(data.goal);
        } catch (error) {
          fail(error, 'Contribution could not be saved.');
        }
      });
    }

    if (goalList) {
      goalList.addEventListener('click', function (event) {
        var button = event.target.closest && event.target.closest('button[data-action="history"]');
        if (!button) {
          return;
        }
        var id = button.getAttribute('data-id');
        if (goalSelect) {
          goalSelect.value = id;
        }
        loadGoalHistory(id);
      });
    }

    refresh();
  }

  function renderRecurring(items) {
    var list = qs('#recurringList');
    if (!list) {
      return;
    }
    clear(list);
    if (!items.length) {
      list.appendChild(el('p', { className: 'muted', text: 'No recurring payments yet.' }));
      return;
    }
    items.forEach(function (item) {
      var days = Number(item.days_until_due);
      var due = isFinite(days) ? (days < 0 ? 'Overdue' : days === 0 ? 'Due today' : 'Due in ' + days + (days === 1 ? ' day' : ' days')) : 'Schedule pending';
      var statusClass = item.status === 'active' ? 'badge badge--success' : item.status === 'paused' ? 'badge badge--warning' : 'badge badge--muted';
      list.appendChild(el('div', { className: 'recurring-card', data: { id: item.id } }, [
        el('div', { className: 'card-title-row' }, [
          el('div', {}, [
            el('h4', { text: item.name || '—' }),
            el('span', { className: 'muted', text: labelize(item.frequency) + ' - ' + formatDate(item.next_due_date) })
          ]),
          el('span', { className: statusClass, text: labelize(item.status || 'active') })
        ]),
        el('div', { className: 'card-stat' }, [
          el('strong', { text: money(item.amount) }),
          el('span', { text: due })
        ]),
        item.category_name ? el('p', { className: 'card-note', text: item.category_name }) : null,
        item.notes ? el('p', { className: 'card-note', text: item.notes }) : null,
        el('div', { className: 'card-actions' }, [
          item.status === 'active' ? el('button', { className: 'btn btn--secondary btn--small', attrs: { type: 'button' }, data: { action: 'paid', id: item.id }, text: 'Mark paid' }) : null,
          el('button', { className: 'btn btn--danger btn--small', attrs: { type: 'button' }, data: { action: 'delete', id: item.id }, text: 'Delete' })
        ])
      ]));
    });
  }

  function initRecurring() {
    var form = qs('#recurringForm');
    if (!form) {
      return;
    }
    var list = qs('#recurringList');
    var nextDue = qs('#recurringNextDue');
    var today = new Date().toISOString().slice(0, 10);
    if (nextDue && !nextDue.value) {
      nextDue.value = today;
    }

    function refresh() {
      api('/api/recurring/').then(function (data) {
        renderRecurring(asArray(data));
      }).catch(function (error) {
        fail(error, 'Recurring payments could not be loaded.');
      });
    }

    loadCategories().then(function (categories) {
      fillSelect(qs('#recurringCategory', form), categories, { placeholder: 'No category' });
    }).catch(function (error) {
      fail(error, 'Categories could not be loaded.');
    });

    form.addEventListener('submit', async function (event) {
      event.preventDefault();
      var data = formObject(form);
      data.amount = Number(data.amount);
      data.category = data.category ? Number(data.category) : null;
      data.reminder_days = data.reminder_days ? Number(data.reminder_days) : null;
      if (!data.name || !data.amount || data.amount <= 0 || !data.next_due_date) {
        toast('Enter a name, amount, and next due date.', 'error');
        return;
      }
      try {
        await api('/api/recurring/', { method: 'POST', body: data });
        toast('Recurring payment added.', 'success');
        form.reset();
        if (nextDue) {
          nextDue.value = today;
        }
        refresh();
      } catch (error) {
        fail(error, 'Recurring payment could not be saved.');
      }
    });

    if (list) {
      list.addEventListener('click', function (event) {
        var button = event.target.closest && event.target.closest('button[data-action]');
        if (!button) {
          return;
        }
        var id = button.getAttribute('data-id');
        var action = button.getAttribute('data-action');
        if (action === 'paid') {
          api('/api/recurring/' + id + '/mark-paid/', { method: 'POST', body: { paid_date: today } }).then(function () {
            toast('Payment marked as paid.', 'success');
            refresh();
          }).catch(function (error) {
            fail(error, 'Payment could not be marked as paid.');
          });
        } else if (action === 'delete') {
          if (!window.confirm('Delete this recurring payment?')) {
            return;
          }
          api('/api/recurring/' + id + '/', { method: 'DELETE' }).then(function () {
            toast('Recurring payment deleted.', 'success');
            refresh();
          }).catch(function (error) {
            fail(error, 'Recurring payment could not be deleted.');
          });
        }
      });
    }

    refresh();
  }

  function initInsightsPage() {
    var button = qs('#generateInsights');
    var grid = qs('#insightGrid');
    if (!button || !grid) {
      return;
    }
    if (!window.React || !window.ReactDOM) {
      renderInsights(grid, []);
    }

    function load() {
      api('/api/insights/').then(function (data) {
        renderInsights(grid, asArray(data));
      }).catch(function (error) {
        fail(error, 'Insights could not be loaded.');
      });
    }

    button.addEventListener('click', async function () {
      button.disabled = true;
      button.textContent = 'Generating...';
      try {
        var result = await api('/api/insights/generate/', { method: 'POST', body: {} });
        if (result && result.notice) {
          toast(result.notice, 'info');
        } else {
          toast('Insights generated.', 'success');
        }
        load();
      } catch (error) {
        fail(error, 'Insights could not be generated.');
      } finally {
        button.disabled = false;
        button.textContent = 'Generate insights';
      }
    });

    load();
  }

  function renderReports(items) {
    var tbody = qs('#reportTableBody');
    if (!tbody) {
      return;
    }
    clear(tbody);
    if (!items.length) {
      tbody.appendChild(el('tr', {}, [el('td', { className: 'muted', attrs: { colspan: '5' }, text: 'No reports yet.' })]));
      return;
    }
    items.forEach(function (report) {
      var url = safeUrl(report.download_url);
      var fileCell = url
        ? el('a', { className: 'text-link', attrs: { href: url, target: '_blank', rel: 'noopener noreferrer' }, text: 'Download' })
        : el('span', { text: '—' });
      tbody.appendChild(el('tr', { data: { id: report.id } }, [
        el('td', { text: formatDateTime(report.generated_at) }),
        el('td', { text: labelize(report.report_type) }),
        el('td', { text: String(report.file_format || '—').toUpperCase() }),
        el('td', { text: formatDate(report.period_start) + ' - ' + formatDate(report.period_end) }),
        el('td', { className: 'actions-col' }, [fileCell])
      ]));
    });
  }

  function initReports() {
    var form = qs('#reportForm');
    if (!form) {
      return;
    }

    function refresh() {
      api('/api/reports/').then(function (data) {
        renderReports(asArray(data));
      }).catch(function (error) {
        fail(error, 'Reports could not be loaded.');
      });
    }

    loadCategories().then(function (categories) {
      fillSelect(qs('#reportCategory'), categories, { placeholder: 'All categories' });
    }).catch(function (error) {
      fail(error, 'Categories could not be loaded.');
    });

    form.addEventListener('submit', async function (event) {
      event.preventDefault();
      var data = formObject(form);
      data.category_id = data.category_id ? Number(data.category_id) : null;
      if (!data.start_date || !data.end_date) {
        toast('Choose a start date and end date.', 'error');
        return;
      }
      try {
        await api('/api/reports/create/', { method: 'POST', body: data });
        toast('Report created.', 'success');
        refresh();
      } catch (error) {
        fail(error, 'Report could not be created.');
      }
    });

    refresh();
  }

  function renderNotifications(items) {
    var list = qs('#notificationList');
    if (!list) {
      return;
    }
    clear(list);
    if (!items.length) {
      list.appendChild(el('p', { className: 'muted', text: 'No notifications yet.' }));
      return;
    }
    items.forEach(function (item) {
      list.appendChild(el('div', { className: 'list-item', data: { id: item.id } }, [
        el('div', {}, [
          el('span', { className: 'list-item__title', text: item.title || '—' }),
          el('span', { className: 'list-item__meta', text: labelize(item.notification_type) + ' - ' + formatDateTime(item.created_at) + (item.due_date ? ' - Due ' + formatDate(item.due_date) : '') }),
          el('span', { className: 'card-note', text: item.message || '—' })
        ]),
        item.is_read
          ? el('span', { className: 'badge badge--muted', text: 'Read' })
          : el('button', { className: 'btn btn--ghost btn--small', attrs: { type: 'button' }, data: { action: 'read', id: item.id }, text: 'Mark read' })
      ]));
    });
  }

  function initNotifications() {
    var list = qs('#notificationList');
    if (!list) {
      return;
    }

    function refresh() {
      api('/api/notifications/').then(function (data) {
        renderNotifications(asArray(data));
      }).catch(function (error) {
        fail(error, 'Notifications could not be loaded.');
      });
    }

    list.addEventListener('click', function (event) {
      var button = event.target.closest && event.target.closest('button[data-action="read"]');
      if (!button) {
        return;
      }
      var id = button.getAttribute('data-id');
      api('/api/notifications/' + id + '/read/', { method: 'POST', body: {} }).then(function () {
        toast('Notification marked as read.', 'success');
        refresh();
      }).catch(function (error) {
        fail(error, 'Notification could not be updated.');
      });
    });

    var markAll = qs('#markAllRead');
    if (markAll) {
      markAll.addEventListener('click', function () {
        api('/api/notifications/read-all/', { method: 'POST', body: {} }).then(function (result) {
          toast((result && result.updated !== undefined ? result.updated : 0) + ' notifications updated.', 'success');
          qsa('.nav-count, .pill-link__count').forEach(function (badge) {
            badge.hidden = true;
          });
          refresh();
        }).catch(function (error) {
          fail(error, 'Notifications could not be updated.');
        });
      });
    }

    refresh();
  }

  function initAudit() {
    var tbody = qs('#auditTableBody');
    if (!tbody) {
      return;
    }
    renderSkeleton(tbody, 6, 3);
    api('/api/audit-logs/').then(function (data) {
      var items = asArray(data);
      clear(tbody);
      if (!items.length) {
        tbody.appendChild(el('tr', {}, [el('td', { className: 'muted', attrs: { colspan: '6' }, text: 'No activity yet.' })]));
        return;
      }
      items.forEach(function (item) {
        var details = '';
        try {
          details = JSON.stringify(item.details || {});
        } catch (error) {
          details = '—';
        }
        tbody.appendChild(el('tr', { data: { id: item.id } }, [
          el('td', { text: formatDateTime(item.created_at) }),
          el('td', {}, [el('span', { className: 'badge badge--muted', text: labelize(item.action) })]),
          el('td', { text: labelize(item.model_name) }),
          el('td', { text: item.object_id || '—' }),
          el('td', { text: details || '—' }),
          el('td', { text: item.ip_address || '—' })
        ]));
      });
    }).catch(function (error) {
      fail(error, 'Audit log could not be loaded.');
    });
  }

  function init() {
    initShell();
    initAnimations();

    if (qs('#dashboard-summary') || qs('#cashflowChart') || qs('#reactInsights')) {
      initDashboard();
    }
    if (qs('#incomeForm')) {
      initLedger('income');
    }
    if (qs('#expenseForm')) {
      initLedger('expense');
    }
    if (qs('#budgetForm')) {
      initBudgets();
    }
    if (qs('#goalForm')) {
      initGoals();
    }
    if (qs('#recurringForm')) {
      initRecurring();
    }
    if (qs('#generateInsights') && qs('#insightGrid')) {
      initInsightsPage();
    }
    if (qs('#reportForm')) {
      initReports();
    }
    if (qs('#notificationList')) {
      initNotifications();
    }
    if (qs('#auditTable')) {
      initAudit();
    }
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
